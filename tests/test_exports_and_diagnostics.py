"""CSV/horizon exports, tickets and diagnostics."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)


from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from support import (
    ENTRY_DATA,
    _entity_id,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    ATTR_ENTRY_ID,
    CONF_LABELS,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_status_reports_the_window_it_renders(hass: HomeAssistant) -> None:
    """The crop must be checkable from the outside, not only by looking at the PNG."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    await hass.async_block_till_done()

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    payload = await async_get_config_entry_diagnostics(hass, entry)
    window = payload["window"]
    assert window["cropped"] is False  # no data yet, nothing to crop
    assert window["columns"] == runtime.data.grid.columns
    assert window["rows"] == runtime.data.grid.rows

    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()
    runtime.async_notify()  # the attributes are written on notify, not on refresh
    await hass.async_block_till_done()

    payload = await async_get_config_entry_diagnostics(hass, entry)
    window = payload["window"]
    assert window["cropped"] is True
    assert window["columns"] < runtime.data.grid.columns
    assert window["azimuth_min"] > 0
    status = hass.states.get(_entity_id(hass, "sensor", "testentry_status"))
    assert status is not None
    assert "window" not in status.attributes


async def test_export_horizon_returns_a_download(
    hass: HomeAssistant,
) -> None:
    """The service turns the measurements into a download and reports the shape."""
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    for elevation in range(15, 60, 5):
        runtime.add_measurement(180, elevation, 500, at=dt_util.utcnow())

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert set(result) == {
        "url",
        "filename",
        "measured_sections",
        "empty_sections",
        "thin_sections",
    }
    assert "/api/spot_of_shade/export/" in result["url"]
    assert result["filename"] == "ost-horizon.txt"
    assert result["measured_sections"] == 1
    assert result["empty_sections"] == 71
    assert result["thin_sections"] == 72

    ticket = runtime.export_ticket(result["url"].split("token=", 1)[1])
    assert ticket is not None
    payload, name = ticket.read()
    assert name == "ost-horizon.txt"
    lines = payload.decode("utf-8").splitlines()
    assert len(lines) == 73  # 0..355 plus 360
    azimuth, elevation = lines[0].split("\t")
    assert azimuth == "0.0" and float(elevation) == 90.0
    assert not Path(hass.config.path("spot_of_shade", "exports")).exists()


async def test_export_horizon_default_share_is_the_band_share(
    hass: HomeAssistant,
) -> None:
    """The schema injects the default before the handler, so it must be right.

    200 W against 900 W in the same elevation band is diffuse at 25 % and
    production at 3 %. If both calls returned the same curve, the handler's
    fallback would be decoration and every caller without `band_share` would
    silently get the onset curve - the one whose onset sits 10-20 degrees below
    the geometric horizon.
    """
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    now = dt_util.utcnow()
    runtime.add_measurement(120, 30, 900, at=now)
    runtime.add_measurement(180, 30, 200, at=now)

    def elevation_at(url: str, azimuth: int) -> float:
        ticket = runtime.export_ticket(url.split("token=", 1)[1])
        assert ticket is not None
        payload, _name = ticket.read()
        lines = payload.decode("utf-8").splitlines()
        return float(lines[azimuth // 5].split("\t")[1])

    default = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert elevation_at(default["url"], 180) == 90.0  # never: shade at 25 %

    loose = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id, "band_share": 3},
        blocking=True,
        return_response=True,
    )
    assert elevation_at(loose["url"], 180) == 30.0  # production at 3 %


async def test_a_percent_share_is_rejected_before_it_delivers_an_empty_curve(
    hass: HomeAssistant,
) -> None:
    """share=3 would not raise on its own: it would write "never" everywhere.

    The service schema bounds the value, but a direct caller reaches the runtime
    without it, and an all-90 horizon is the worst thing to hand a forecast.
    """
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    with pytest.raises(ValueError):
        await runtime.async_export_horizon(share=3)


async def test_a_percent_peak_is_rejected_before_it_blanks_the_curve(
    hass: HomeAssistant,
) -> None:
    """peak=100 is a fraction of 100, not 100 %: the same trap as `share`."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    with pytest.raises(ValueError):
        await runtime.async_export_horizon(peak=100)


async def test_diagnostics_carry_the_crop_and_no_pixels(
    hass: HomeAssistant, hass_client
) -> None:
    """One file has to answer "why does the picture look like that".

    It must also stay serialisable - HA turns a value it cannot encode into a 500
    instead of a download - and it must not ship the pixel matrix.
    """
    import json

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    # diagnostics first, the way a real instance loads it (default_config at
    # boot); either order registers, but this mirrors production
    assert await async_setup_component(hass, "diagnostics", {})
    entry = await _setup_entry(hass, {**ENTRY_DATA, CONF_LABELS: "bearings"})
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert set(payload) >= {
        "integration_version",
        "config",
        "grid",
        "stats",
        "suggestion",
        "window",
        "data_version",
        "domain",
    }
    assert payload["labels"] == "bearings"
    assert payload["suggestion"] is not None
    # the suggestion's inputs: "why mixed", "why this floor", "why cropped"
    assert payload["extent"]["is_pv"] is True
    assert payload["extent"]["used_cells"] == 1
    # a dict is not enough: with one PV measurement the window has to *crop*
    assert payload["window"]["cropped"] is True
    assert payload["crop"]["mode"] == "auto"
    assert payload["location"] == {
        "latitude": 52.46,
        "longitude": 13.32,
    }
    assert payload["grid"]["samples"] == 1

    text = json.dumps(payload)
    assert '"maxima"' not in text and '"counts"' not in text
    # and the structural guard: a leaked matrix is hundreds of kilobytes, the
    # real file one or two
    assert len(text) < 50_000

    # the real path: the download the button triggers, through the view that
    # serialises the payload (an unencodable value becomes a 500 here)
    client = await hass_client()
    response = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert response.status == 200
    body = await response.json()
    assert body["data"]["domain"] == "spot_of_shade"  # the entry payload, wrapped by HA
    assert body["data"]["window"]["cropped"] is True

    # and no device handler: per device it would serve the same file again
    platform = hass.data["diagnostics"].platforms["spot_of_shade"]
    assert platform.device_diagnostics is None


async def test_diagnostics_report_the_stored_location_without_a_source(
    hass: HomeAssistant,
) -> None:
    """Diagnostics use the service's copy, not whatever HA's home is now."""
    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    assert await async_setup_component(hass, "diagnostics", {})
    entry = await _setup_entry(hass)
    hass.config.latitude = 10.0
    hass.config.longitude = 20.0
    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["location"] == {"latitude": 52.46, "longitude": 13.32}
    assert "source" not in payload["location"]
    assert entry.runtime_data.sun.observer.latitude == 52.46
    assert entry.runtime_data.sun.observer.longitude == 13.32
    assert payload["suggestion"] is not None
    # the label matches the stored latitude, not the changed home location
    from custom_components.spot_of_shade import bounds

    arc = bounds.sun_arc(52.46)
    assert arc is not None
    assert payload["suggestion"]["azimuth_min"] == arc.azimuth_min
    assert payload["suggestion"]["azimuth_max"] == arc.azimuth_max


async def test_export_horizon_needs_measurements(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_HORIZON,
            {ATTR_ENTRY_ID: entry.entry_id},
            blocking=True,
            return_response=True,
        )


async def test_export_horizon_on_an_all_zero_map_offers_a_valid_curve(
    hass: HomeAssistant,
) -> None:
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 0, at=dt_util.utcnow())
    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["measured_sections"] == 0
    assert result["empty_sections"] == 72
    assert result["thin_sections"] == 71
    ticket = runtime.export_ticket(result["url"].split("token=", 1)[1])
    assert ticket is not None
    payload, _name = ticket.read()
    lines = payload.decode("utf-8").splitlines()
    assert len(lines) == 73
    assert all(line.split("\t")[1] == "90.0" for line in lines)


async def test_export_horizon_is_admin_only(hass: HomeAssistant) -> None:
    """Exports expose the heatmap, so they get the same gate as the imports."""
    from homeassistant.exceptions import Unauthorized

    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    await _setup_entry(hass)
    user = await hass.auth.async_create_user("guest", group_ids=[])
    user.is_owner = False
    user.is_active = True
    assert user.is_admin is False

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_HORIZON,
            {ATTR_ENTRY_ID: "testentry"},
            blocking=True,
            context=Context(user_id=user.id),
        )


async def test_export_racing_a_reload_is_refused(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    """An old runtime must not issue a ticket once the entry reloaded."""
    import asyncio

    from support import NOON, BlockingGate

    from custom_components.spot_of_shade import export
    from custom_components.spot_of_shade.const import CONF_NAME
    from custom_components.spot_of_shade.errors import BackfillError

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 100, at=dt_util.utcnow())
    gate = BlockingGate()
    real_render = export.csv_bytes
    monkeypatch.setattr(export, "csv_bytes", gate.wrap(real_render))
    task = asyncio.create_task(runtime.async_export_csv())
    try:
        await gate.wait_started(hass)
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_NAME: "Neu"}
        )
        await hass.async_block_till_done()
        await hass.async_block_till_done()
        assert entry.state.value == "loaded"
        assert entry.runtime_data is not runtime
    finally:
        gate.release()
    with pytest.raises(BackfillError) as caught:
        await task
    assert caught.value.translation_key == "entry_not_loaded"
    assert entry.runtime_data.exporter.ticket is None

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_diagnostics_work_for_an_entry_without_a_runtime(
    hass: HomeAssistant,
) -> None:
    """A setup error before runtime creation must not turn into a 500."""
    import json

    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"name": "Broken"},
        title="Broken",
        entry_id="broken",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is False

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["error"] == "runtime_unavailable"
    assert payload["domain"] == DOMAIN
    assert json.loads(json.dumps(payload)) == payload

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
