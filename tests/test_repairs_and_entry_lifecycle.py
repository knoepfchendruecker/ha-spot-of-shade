"""Repair issues, stale sensor handling and entry lifecycle."""

from __future__ import annotations

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from support import (
    ENTRY_DATA,
    NOON,
    _entity_id,
    _power,
    _selector_default,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_CONFIRM,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_STALE_AFTER,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_repair_issue_when_sensor_disappears(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass)
    hass.states.async_remove("sensor.pv")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}")
    assert issue is not None
    # a vanished entity needs action; only the silence check is a warning
    assert issue.severity is ir.IssueSeverity.ERROR

    hass.states.async_set("sensor.pv", "100", _power(100))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}") is None


async def test_repair_issue_when_sensor_is_silent(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "200", _power(200))
    await hass.async_block_till_done()

    runtime.sampler.seed(
        hass.states.get("sensor.pv"), dt_util.utcnow() - timedelta(hours=48)
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")
    assert issue is not None
    # a quiet source is often normal; the repair is a warning, not an error
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_placeholders["hours"] == "24"


async def test_the_stale_threshold_belongs_to_the_entry(
    hass: HomeAssistant,
) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 336})
    runtime = entry.runtime_data
    state = hass.states.get("sensor.pv")
    registry = ir.async_get(hass)

    runtime.sampler.seed(state, dt_util.utcnow() - timedelta(hours=30))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None

    runtime.sampler.seed(state, dt_util.utcnow() - timedelta(hours=400))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    issue = registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders["hours"] == "336"


async def test_never_warns_about_a_silent_sensor(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 0})
    runtime = entry.runtime_data
    runtime.sampler.seed(
        hass.states.get("sensor.pv"), dt_util.utcnow() - timedelta(days=30)
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None


async def test_the_stale_issue_clears_when_the_sensor_reports(
    hass: HomeAssistant,
) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    runtime = entry.runtime_data
    state = hass.states.get("sensor.pv")
    registry = ir.async_get(hass)

    runtime.sampler.seed(state, dt_util.utcnow() - timedelta(hours=48))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")

    runtime.sampler.seed(state, dt_util.utcnow())
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None


async def test_never_removes_an_existing_stale_issue(
    hass: HomeAssistant, freezer
) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    hass.states.async_set("sensor.pv", "200", _power(200))
    await hass.async_block_till_done()
    # no further write: the state keeps NOON as last_updated, so a reload seeds
    # the same old silence again - only the threshold can keep the issue away
    freezer.tick(timedelta(hours=48))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")

    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_STALE_AFTER: 0}
    )
    await hass.async_block_till_done()
    # the reload seeded the same old silence; only the threshold keeps it quiet -
    # under any positive value the next heartbeat would raise the issue again
    assert entry.runtime_data.sampler.last_seen == datetime.fromisoformat(NOON)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()

    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None


async def test_reconfigure_preselects_the_stored_silence(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 336})

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "user"
    assert _selector_default(result, CONF_STALE_AFTER) == "336"

    # a form submit that does not touch the field keeps the stored value
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_AZIMUTH_MIN: 0,
            CONF_AZIMUTH_MAX: 360,
            CONF_ELEVATION_MIN: -5,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    # the flow asks the update listener to reload; let it finish before teardown
    await hass.async_block_till_done()
    assert entry.data[CONF_STALE_AFTER] == 336


async def test_the_export_message_links_the_file_by_name(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    """A relative /api link is caught by the frontend router: the click has to go
    to an absolute url, and the link text says which file it is."""
    from custom_components.spot_of_shade import http as http_module

    monkeypatch.setattr(http_module, "get_url", lambda hass_: "https://haus.example")
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)

    export = await hass.config_entries.options.async_init(entry.entry_id)
    exported = await hass.config_entries.options.async_configure(
        export["flow_id"], {"next_step_id": "export_csv"}
    )
    assert exported["reason"] == "csv_exported"
    assert exported["description_placeholders"]["name"] == "Ost"
    download = exported["description_placeholders"]["download"]
    name = entry.runtime_data.exporter.ticket.filename
    assert download.startswith('<a href="https://haus.example/api/spot_of_shade/export/')
    assert 'target="_blank"' in download
    assert f">{name}</a>" in download
    assert "?token=" in download
    assert "path" not in exported["description_placeholders"]


async def test_options_reset_and_export(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "650", _power(650))
    await hass.async_block_till_done()

    export = await hass.config_entries.options.async_init(entry.entry_id)
    assert export["type"] == "menu"
    exported = await hass.config_entries.options.async_configure(
        export["flow_id"], {"next_step_id": "export_csv"}
    )
    assert exported["type"] == "abort"
    assert exported["reason"] == "csv_exported"
    assert exported["description_placeholders"]["name"] == "Ost"

    reset = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        reset["flow_id"], {"next_step_id": "reset"}
    )
    assert form["type"] == "form"
    assert form["description_placeholders"] == {
        "name": "Ost",
        "filled": "1",
    }
    done = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONFIRM: True}  # type: ignore[dict-item]
    )
    assert done["type"] == "abort"
    assert done["reason"] == "data_reset"
    assert done["description_placeholders"] == {"name": "Ost"}
    assert runtime.data.heatmap.filled_cells == 0


async def test_service_rejects_unknown_entry(hass: HomeAssistant) -> None:

    await _setup_entry(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "import_history",
            {"entry_id": "does-not-exist", "start": "2026-11-01"},
            blocking=True,
        )


async def test_initial_import_marker_is_consumed(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data["initial_import"] = {"start": "2026-11-01", "include_lts": True}
    entry = await _setup_entry(hass, data)
    await hass.async_block_till_done()

    assert "initial_import" not in entry.data
    assert entry.state is ConfigEntryState.LOADED


async def test_image_proxy_serves_the_heatmap(hass: HomeAssistant, hass_client) -> None:
    import asyncio
    import struct

    # Put the entry where it is local solar noon now: the wall clock is not
    # frozen (the proxy needs a live auth token), so the sun must be up
    # regardless of when the suite runs.
    data = dict(ENTRY_DATA)
    now = dt_util.utcnow()
    utc_hours = now.hour + now.minute / 60 + now.second / 3600
    longitude = ((13.0 - utc_hours) * 15.0 + 180.0) % 360.0 - 180.0
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": longitude}
    await _setup_entry(hass, data)
    # a real pause keeps the auth token valid and gives the state a new
    # last_changed, so the change is a measurement (not the seeded standing value)
    await asyncio.sleep(0.01)
    hass.states.async_set("sensor.pv", "820", _power(820))
    await hass.async_block_till_done()

    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None

    client = await hass_client()
    response = await client.get(f"/api/image_proxy/{image_id}")
    assert response.status == 200
    assert response.content_type == "image/png"

    payload = await response.read()
    assert payload[:8] == b"\x89PNG\r\n\x1a\n"
    (width, height) = struct.unpack(">II", payload[16:24])
    # the first live sample makes auto crop follow it: the sun arc, frame band and
    # label line, not the full 360 degree grid
    assert (width, height) == (276, 82)


async def test_reconfigure_writes_data_and_lets_the_listener_reload(
    hass: HomeAssistant, monkeypatch
) -> None:
    entry = await _setup_entry(hass)
    flow_reloads: list[str] = []

    def _spy_schedule(entry_id: str) -> None:
        flow_reloads.append(entry_id)

    monkeypatch.setattr(
        hass.config_entries, "async_schedule_reload", _spy_schedule
    )

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    assert result["description_placeholders"]["name"] == "Ost"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    assert result["description_placeholders"]["name"] == "Ost"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_AZIMUTH_MIN: 0,
            CONF_AZIMUTH_MAX: 360,
            CONF_ELEVATION_MIN: -5,
        },
    )
    assert result["step_id"] == "reconfigure_resolution"
    assert result["description_placeholders"]["name"] == "Ost"
    assert result["description_placeholders"]["stored_cell_size"] == "1"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "3"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    # the flow must not schedule a reload of its own (HA 2026.12 breaks that)
    assert flow_reloads == []

    for _ in range(50):
        runtime = entry.runtime_data
        if runtime is not None and runtime.data.heatmap.grid.cell_size == 3:
            break
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data[CONF_CELL_SIZE] == 3
    # the factor is derived: 120 columns at 3 degrees need 6x
    assert entry.runtime_data.config.image_scale == 6
    assert entry.runtime_data.data.heatmap.grid.cell_size == 3
