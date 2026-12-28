"""Services, sensor health, analysis, errors and limit warnings."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)
from support import (
    ENTRY_DATA,
    NOON,
    _power,
    _preselected_cell_size,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    ATTR_ENTRY_ID,
    CONF_BAND_SHARE,
    CONF_CELL_SIZE,
    CONF_CROP,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_PEAK_FLOOR,
    CONF_POWER_SENSOR,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_the_entry_is_registered_as_a_service(hass: HomeAssistant) -> None:
    """The dialog calls it a service; the registry should not say "device"."""
    from homeassistant.helpers import device_registry as dr

    entry = await _setup_entry(hass)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None
    assert device.entry_type is dr.DeviceEntryType.SERVICE


async def test_services_exist_before_any_entry_is_loaded(hass: HomeAssistant) -> None:
    """An automation may call a service while no entry is loaded.

    Registering them per entry made them disappear with the entry; the handlers
    validate the entry they are given instead.
    """
    from custom_components.spot_of_shade.const import (
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
        SERVICE_IMPORT_HISTORY,
    )

    assert await async_setup_component(hass, DOMAIN, {})
    assert set(hass.services.async_services()[DOMAIN]) == {
        SERVICE_IMPORT_HISTORY,
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
    }


async def test_invalid_stored_config_raises_a_setup_error(
    hass: HomeAssistant,
) -> None:
    """A broken entry must be reported as a setup error, not as a quiet False."""
    from homeassistant.exceptions import ConfigEntryError

    from custom_components.spot_of_shade import async_setup_entry

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: "Ost", CONF_LOCATION: ENTRY_DATA[CONF_LOCATION]},
        title="Ost",
        entry_id="broken",
    )
    entry.add_to_hass(hass)
    with pytest.raises(ConfigEntryError) as caught:
        await async_setup_entry(hass, entry)
    assert caught.value.translation_key == "invalid_config"

    # and through HA's machinery the entry ends in SETUP_ERROR, not in a retry
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_log_says_when_the_sensor_is_lost_and_comes_back(
    hass: HomeAssistant, caplog
) -> None:
    """One info line per transition, not one per heartbeat."""
    import logging

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass)
    logger = "custom_components.spot_of_shade.health"

    def lines() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.name == logger]

    with caplog.at_level(logging.INFO, logger=logger):
        hass.states.async_set("sensor.pv", "unavailable")
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done()
        assert lines() == ["Power sensor sensor.pv is unavailable"]

        # a heartbeat without a change must not repeat the line
        caplog.clear()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
        await hass.async_block_till_done()
        assert lines() == []

        hass.states.async_remove("sensor.pv")
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=183))
        await hass.async_block_till_done()
        assert lines() == ["Power sensor sensor.pv is missing"]

        caplog.clear()
        hass.states.async_set("sensor.pv", "0", _power(0))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=244))
        await hass.async_block_till_done()
        assert lines() == ["Power sensor sensor.pv is available again"]

    assert entry.runtime_data.sensor_health().value == "ok"


async def test_diagnostics_round_the_location(hass: HomeAssistant) -> None:
    """Both copies of the coordinates are rounded: the address is diagnostic only."""
    import json

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    assert await async_setup_component(hass, "diagnostics", {})
    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46371, "longitude": 13.32149}
    entry = await _setup_entry(hass, data)

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["location"] == {
        "latitude": 52.46,
        "longitude": 13.32,
    }
    assert payload["config"][CONF_LOCATION] == {
        "latitude": 52.46,
        "longitude": 13.32,
    }
    text = json.dumps(payload)
    assert "52.46371" not in text
    assert "13.32149" not in text


async def test_non_finite_cell_size_is_a_setup_error(hass: HomeAssistant) -> None:
    """JSON can carry Infinity; the conversion must not escape as OverflowError."""
    from homeassistant.exceptions import ConfigEntryError

    from custom_components.spot_of_shade import async_setup_entry

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**ENTRY_DATA, CONF_CELL_SIZE: float("inf")},
        title="Ost",
        entry_id="inf",
    )
    entry.add_to_hass(hass)
    with pytest.raises(ConfigEntryError):
        await async_setup_entry(hass, entry)


async def test_a_service_is_refused_while_the_entry_failed_to_set_up(
    hass: HomeAssistant,
) -> None:
    """runtime_data survives a failed setup; the service must not use it."""
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="broken-setup"
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.spot_of_shade.runtime.SpotOfShadeRuntime.async_setup",
        side_effect=RuntimeError("boom"),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert hasattr(entry, "runtime_data")
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_CSV,
            {ATTR_ENTRY_ID: entry.entry_id},
            blocking=True,
        )
    assert caught.value.translation_key == "entry_not_loaded"


async def test_a_second_entry_may_share_the_power_sensor(hass: HomeAssistant) -> None:
    """An entry is a view: another grid, crop or scale on the same sensor is fine.

    This instance uses two forecast entries on one sensor on purpose.
    """
    await _setup_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Zweit", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "location"


async def test_options_export_horizon_offers_the_form_and_a_download(
    hass: HomeAssistant, hass_client
) -> None:
    """The menu entry shows the sliders and delivers a text download, no file."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    for elevation in range(15, 60, 5):
        runtime.add_measurement(180, elevation, 500, at=dt_util.utcnow())

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] == "menu"
    assert "export_horizon" in flow["menu_options"]
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "export_horizon"}
    )
    assert form["type"] == "form"
    assert "path" not in (form.get("description_placeholders") or {})
    schema = form["data_schema"].schema
    keys = {str(getattr(key, "schema", key)) for key in schema}
    assert {CONF_BAND_SHARE, CONF_PEAK_FLOOR} <= keys

    done = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {CONF_BAND_SHARE: 25.0, CONF_PEAK_FLOOR: 10.0},
    )
    assert done["type"] == "abort"
    assert done["reason"] == "horizon_exported"
    assert set(done["description_placeholders"]) == {
        "name",
        "measured",
        "empty",
        "thin",
        "download",
    }
    assert done["description_placeholders"]["name"] == "Ost"
    assert done["description_placeholders"]["measured"] == "1"
    assert done["description_placeholders"]["empty"] == "71"
    assert done["description_placeholders"]["thin"] == "72"
    ticket = runtime.exporter.ticket
    assert ticket is not None
    payload, filename = ticket.read()
    assert filename == "ost-horizon.txt"

    # the abort carries a download link, and the view serves the text file
    import re
    from urllib.parse import urlparse

    download = done["description_placeholders"]["download"]
    match = re.search(r'href="([^"]+)"', download)
    assert match is not None and 'target="_blank"' in download
    parsed = urlparse(match.group(1))
    client = await hass_client()
    response = await client.get(f"{parsed.path}?{parsed.query}")
    assert response.status == 200
    assert response.content_type == "text/plain"
    assert await response.read() == payload
    assert not Path(hass.config.path("spot_of_shade", "exports")).exists()


async def test_export_horizon_returns_an_absolute_url(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The action promises a link a notification can carry, like the CSV export."""
    from custom_components.spot_of_shade import http as http_module
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    monkeypatch.setattr(http_module, "get_url", lambda hass_: "https://haus.example/")
    entry = await _setup_entry(hass)
    for elevation in range(15, 60, 5):
        entry.runtime_data.add_measurement(180, elevation, 500, at=dt_util.utcnow())

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["url"].startswith("https://haus.example/api/spot_of_shade/export/")
    assert "?token=" in result["url"]
    assert result["filename"] == "ost-horizon.txt"


async def test_options_export_horizon_reports_an_empty_map(
    hass: HomeAssistant,
) -> None:
    """The form stays open with the translated error, no link and no file."""
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "export_horizon"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {CONF_BAND_SHARE: 3.0, CONF_PEAK_FLOOR: 5.0},
    )
    assert result["type"] == "form"
    assert result["step_id"] == "export_horizon"
    assert result["errors"] == {"base": "horizon_empty"}
    assert entry.runtime_data.exporter.ticket is None


async def test_options_export_horizon_rejects_out_of_range_thresholds(
    hass: HomeAssistant,
) -> None:
    """A submission outside the slider ranges is refused before the handler."""
    from homeassistant.data_entry_flow import InvalidData

    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "export_horizon"}
    )
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            form["flow_id"],
            {CONF_BAND_SHARE: 100.0, CONF_PEAK_FLOOR: 10.0},
        )
    assert entry.runtime_data.exporter.ticket is None


async def test_export_csv_is_admin_only(hass: HomeAssistant) -> None:
    """Exports expose the heatmap, so they get the same gate as the imports."""
    from homeassistant.exceptions import Unauthorized

    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    await _setup_entry(hass)
    user = await hass.auth.async_create_user("guest", group_ids=[])
    user.is_owner = False
    user.is_active = True
    assert user.is_admin is False

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_CSV,
            {ATTR_ENTRY_ID: "testentry"},
            blocking=True,
            context=Context(user_id=user.id),
        )


async def test_a_new_export_retires_the_previous_link(
    hass: HomeAssistant, hass_client
) -> None:
    """One ticket per service: a newer export makes the old URL stop working."""
    from urllib.parse import urlparse

    from custom_components.spot_of_shade.const import (
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
    )

    entry = await _setup_entry(hass)
    entry.runtime_data.add_measurement(180, 30, 500, at=dt_util.utcnow())
    csv = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    horizon = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )

    client = await hass_client()
    old = urlparse(csv["url"])
    assert (await client.get(f"{old.path}?{old.query}")).status == 401
    new = urlparse(horizon["url"])
    response = await client.get(f"{new.path}?{new.query}")
    assert response.status == 200
    assert response.content_type == "text/plain"


async def test_a_generated_download_name_is_safe_for_the_header(
    hass: HomeAssistant, hass_client
) -> None:
    """A service name with quotes or a newline must not break the header."""
    from urllib.parse import urlparse

    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    data = {**ENTRY_DATA, CONF_NAME: 'a"b\nc'}
    entry = await _setup_entry(hass, data)
    entry.runtime_data.add_measurement(180, 30, 500, at=dt_util.utcnow())
    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    filename = entry.runtime_data.exporter.ticket.filename
    assert '"' not in filename and '\n' not in filename
    parsed = urlparse(result["url"])
    client = await hass_client()
    response = await client.get(f"{parsed.path}?{parsed.query}")
    assert response.status == 200
    assert 'filename="' in response.headers["Content-Disposition"]
    assert '\n' not in response.headers["Content-Disposition"]


async def test_a_missing_sensor_is_only_reported_after_home_assistant_started(
    hass: HomeAssistant, caplog
) -> None:
    """The bootstrap still loads other integrations; that is not a missing sensor."""
    import logging

    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState
    from homeassistant.helpers import issue_registry as ir

    # `starting` is the state while the bootstrap loads the other integrations;
    # `is_running` is already true there, which is why the gate asks for running
    hass.set_state(CoreState.starting)
    assert hass.is_running is True
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="boot"
    )
    entry.add_to_hass(hass)

    logger = "custom_components.spot_of_shade.health"
    with caplog.at_level(logging.INFO, logger=logger):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        registry = ir.async_get(hass)
        issue_id = f"sensor_missing_{entry.entry_id}"
        assert registry.async_get_issue(DOMAIN, issue_id) is None
        assert "is missing" not in caplog.text

        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()

        assert registry.async_get_issue(DOMAIN, issue_id) is not None
        assert "is missing" in caplog.text


async def test_the_version_lookup_failure_is_ignored(
    hass: HomeAssistant, monkeypatch
) -> None:
    async def boom(hass_, domain):
        raise RuntimeError("registry down")

    monkeypatch.setattr("custom_components.spot_of_shade.async_get_integration", boom)
    entry = await _setup_entry(hass)
    assert entry.runtime_data.version == "unknown"


async def test_an_invalid_initial_import_is_dropped(
    hass: HomeAssistant, caplog
) -> None:
    from custom_components.spot_of_shade.const import CONF_INITIAL_IMPORT

    data = dict(ENTRY_DATA)
    data[CONF_INITIAL_IMPORT] = {"start": "not a date"}
    with caplog.at_level("WARNING", logger="custom_components.spot_of_shade"):
        entry = await _setup_entry(hass, data)
    assert CONF_INITIAL_IMPORT not in entry.data
    assert "Ignoring invalid initial import" in caplog.text
    assert entry.runtime_data.import_running is False


async def test_removing_an_entry_removes_its_store(
    hass: HomeAssistant, freezer, hass_storage
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.spot_of_shade import async_remove_entry

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    key = f"spot_of_shade.{entry.entry_id}"
    await runtime.data.async_save()
    assert key in hass_storage
    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text("{}", encoding="utf-8")
    assert store_file.exists()
    await async_remove_entry(hass, entry)
    assert runtime.removing is True
    assert not store_file.exists()
    assert key not in hass_storage

    # the direct remove path also stopped the state listener and its save
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 0
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert key not in hass_storage


async def test_removing_a_failed_setup_entry_through_ha_stops_listeners(
    hass: HomeAssistant, freezer, hass_storage, monkeypatch
) -> None:
    freezer.move_to(NOON)

    async def fail_forward(*args, **kwargs):
        raise RuntimeError("platform setup failed")

    monkeypatch.setattr(hass.config_entries, "async_forward_entry_setups", fail_forward)
    hass.states.async_set("sensor.pv", "0", _power(0))
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="bootfail"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is False
    assert entry.state is ConfigEntryState.SETUP_ERROR
    runtime = entry.runtime_data
    assert runtime is not None

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 0
    assert f"spot_of_shade.{entry.entry_id}" not in hass_storage


async def test_a_second_unload_is_a_no_op(
    hass: HomeAssistant, monkeypatch
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    saves: list[int] = []

    async def save() -> None:
        saves.append(1)

    monkeypatch.setattr(runtime.data, "async_save", save)
    await runtime.async_unload()
    await runtime.async_unload()
    assert saves == [1]


async def test_direct_remove_closes_the_limit_warning(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade import async_remove_entry
    from custom_components.spot_of_shade.const import CONF_MAX_POWER

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    await async_remove_entry(hass, entry)
    runtime.limit_warning.exceeded(300)
    assert runtime.limit_warning.task is None


async def test_a_broken_update_reloads_the_entry(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    hass.config_entries.async_update_entry(entry, data={})
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_the_max_power_limit_is_applied(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    assert entry.runtime_data.add_measurement(180, 30, 200) is False
    assert entry.runtime_data.add_measurement(180, 30, 50) is True


async def test_live_max_power_warning_is_one_episode_notification(
    hass: HomeAssistant, freezer
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.spot_of_shade.const import CONF_MAX_POWER

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    note_id = f"spot_of_shade_{entry.entry_id}_limit"

    def notes():
        return hass.data.get("persistent_notification", {})

    # The source already sent 0 W at setup; a new over-limit report starts one
    # warning episode with the limit and value.
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "200", _power(200))
    # The warning is created by a background task; wait for it before reading.
    await hass.async_block_till_done(wait_background_tasks=True)
    note = notes().get(note_id)
    assert note is not None
    assert "200" in note["message"]
    assert "100" in note["message"]

    # A dismissed warning stays gone while the episode is still active, and
    # further over-limit reports refresh the quiet timer without re-creating it.
    from homeassistant.components import persistent_notification

    persistent_notification.async_dismiss(hass, note_id)
    freezer.tick(timedelta(hours=1))
    hass.states.async_set("sensor.pv", "250", _power(250))
    await hass.async_block_till_done()
    assert note_id not in notes()

    # 24 hours without another violation end the episode; a new one warns again.
    freezer.tick(timedelta(hours=25))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "300", _power(300))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert note_id in notes()


async def test_limit_warning_retries_after_a_notification_error(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A failed notification must not leave the episode active without one."""
    from custom_components.spot_of_shade import messages

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    note_id = f"spot_of_shade_{entry.entry_id}_limit"
    real_title = messages.title
    calls = {"count": 0}

    async def flaky_title(hass_, key, **placeholders):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("notification backend unavailable")
        return await real_title(hass_, key, **placeholders)

    monkeypatch.setattr(messages, "title", flaky_title)
    runtime.limit_warning.exceeded(300)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert note_id not in hass.data.get("persistent_notification", {})

    runtime.limit_warning.exceeded(300)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert note_id in hass.data.get("persistent_notification", {})
    assert calls["count"] == 2


async def test_a_value_above_the_storage_limit_is_discarded(
    hass: HomeAssistant,
) -> None:
    from custom_components.spot_of_shade.heatmap import MAX_VALUE

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.add_measurement(180, 30, MAX_VALUE + 100) is False
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.stats.samples == 0
    assert runtime.data.stats.last_sample is None
    assert runtime.add_measurement(180, 30, 2.5, at=dt_util.utcnow()) is True
    assert runtime.data.heatmap.reference == 3
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 3


async def test_the_auto_window_does_not_follow_when_cropping_is_off(
    hass: HomeAssistant,
) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = "off"
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    assert runtime.window_state.should_follow(runtime.data.heatmap, 180, 30) is False


async def test_the_analysis_republishes_a_changed_window(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A crop that only the analysis changes must rotate the image token."""
    from custom_components.spot_of_shade import analysis
    from custom_components.spot_of_shade.sampling import SamplingAnalysis

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.add_measurement(180, 30, 800, at=dt_util.utcnow())
    before_window = runtime.window
    before_version = runtime.data.pixel_version

    async def fake(hass_, config):
        return SamplingAnalysis(sample_count=30, total_rows=30, enough_data=True)

    monkeypatch.setattr(analysis, "async_analyze", fake)
    await runtime.async_refresh_analysis()

    assert runtime.window != before_window
    assert runtime.data.pixel_version == before_version + 1


async def test_a_failing_analysis_is_only_logged(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import analysis

    async def boom(hass_, config):
        raise RuntimeError("recorder down")

    monkeypatch.setattr(analysis, "async_analyze", boom)
    entry = await _setup_entry(hass)
    await entry.runtime_data.async_refresh_analysis()


async def test_services_reject_a_bad_start(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import (
        CONF_START,
        SERVICE_IMPORT_HISTORY,
    )

    entry = await _setup_entry(hass)
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_IMPORT_HISTORY,
            {ATTR_ENTRY_ID: entry.entry_id, CONF_START: "not a date"},
            blocking=True,
        )
    assert caught.value.translation_key == "invalid_start"


def test_registering_the_services_twice_is_a_no_op(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import SERVICE_IMPORT_HISTORY
    from custom_components.spot_of_shade.services import async_register_services

    async_register_services(hass)
    handler = hass.services.async_services()[DOMAIN][SERVICE_IMPORT_HISTORY]
    async_register_services(hass)
    assert (
        hass.services.async_services()[DOMAIN][SERVICE_IMPORT_HISTORY] is handler
    )


async def test_a_closed_importer_refuses_to_start(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    entry.runtime_data.imports._closed = True
    with pytest.raises(BackfillError) as caught:
        await entry.runtime_data.start_import_history(
            dt_util.utcnow() - timedelta(days=1)
        )
    assert caught.value.translation_key == "entry_not_loaded"


async def test_cancelling_an_import_waits_for_the_task(
    hass: HomeAssistant, caplog
) -> None:
    import asyncio

    entry = await _setup_entry(hass)
    imports = entry.runtime_data.imports

    # no task at all
    await imports.async_cancel()

    imports.task = asyncio.get_running_loop().create_task(asyncio.sleep(10))
    await imports.async_cancel()
    assert imports.task.cancelled()

    # a finished task is not awaited again
    done = asyncio.get_running_loop().create_task(asyncio.sleep(0))
    await done
    imports.task = done
    await imports.async_cancel()

    # a task that turns a cancellation into a normal error is only logged
    async def stubborn():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            raise ValueError("cleanup failed") from None

    imports.task = asyncio.get_running_loop().create_task(stubborn())
    await asyncio.sleep(0)
    with caplog.at_level("DEBUG", logger="custom_components.spot_of_shade.importer"):
        await imports.async_cancel()
    assert "Import task failed during unload" in caplog.text


async def test_a_failing_cleanup_does_not_fail_the_import(
    hass: HomeAssistant, monkeypatch
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    source = Path(hass.config.path("spot_of_shade", "imports")) / "cleanup.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("180,30,500", encoding="utf-8")

    async def boom(path):
        raise OSError("cannot remove")

    monkeypatch.setattr(runtime.imports, "_async_remove_file", boom)
    await runtime.start_import_csv(source, cleanup=True)
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1


async def test_removing_a_directory_as_a_file_is_logged(
    hass: HomeAssistant, caplog
) -> None:
    entry = await _setup_entry(hass)
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    with caplog.at_level("DEBUG", logger="custom_components.spot_of_shade.importer"):
        await entry.runtime_data.imports._async_remove_file(directory)
    assert "Could not remove" in caplog.text


async def test_a_failing_partial_save_is_logged(
    hass: HomeAssistant, monkeypatch, caplog
) -> None:
    entry = await _setup_entry(hass)

    async def boom():
        raise OSError("disk full")

    monkeypatch.setattr(entry.runtime_data.data, "async_save", boom)
    with caplog.at_level("ERROR", logger="custom_components.spot_of_shade.importer"):
        await entry.runtime_data.imports._async_flush_partial()
    assert "Could not save the Spot of Shade data" in caplog.text


def test_view_for_ignores_an_inverted_window() -> None:
    from types import SimpleNamespace

    from custom_components.spot_of_shade.heatmap import Grid
    from custom_components.spot_of_shade.image import view_for

    view = view_for(Grid(), SimpleNamespace(columns=(5, 1), rows=(3, 2)))
    assert view.column0 == 0
    assert view.row0 == 0


async def test_the_image_is_cached(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.image import SpotOfShadeHeatmapImage

    entry = await _setup_entry(hass)
    entity = SpotOfShadeHeatmapImage(entry.runtime_data)
    entity.hass = hass
    first = await entity.async_image()
    second = await entity.async_image()
    assert first is not None
    assert second == first


def test_a_crop_without_a_tick_gets_an_axis_mark() -> None:
    from custom_components.spot_of_shade.bounds import Window
    from custom_components.spot_of_shade.const import LABELS_DEGREES
    from custom_components.spot_of_shade.heatmap import Grid, Heatmap
    from custom_components.spot_of_shade.image import _render

    grid = Grid()
    payload = _render(
        Heatmap.empty(grid), 3, LABELS_DEGREES, "en", Window(columns=(1, 20))
    )
    assert payload.startswith(b"\x89PNG")


def test_narrow_labels_are_skipped() -> None:
    from custom_components.spot_of_shade.bounds import Window
    from custom_components.spot_of_shade.const import LABELS_DEGREES
    from custom_components.spot_of_shade.heatmap import Grid, Heatmap
    from custom_components.spot_of_shade.image import _render

    payload = _render(
        Heatmap.empty(Grid()),
        1,
        LABELS_DEGREES,
        "en",
        Window(columns=(0, 1)),
    )
    assert payload.startswith(b"\x89PNG")


def test_config_helpers_cover_their_fallbacks(hass: HomeAssistant) -> None:
    from datetime import date

    from custom_components.spot_of_shade import config_flow

    assert config_flow._as_int("x", 7) == 7
    assert config_flow._iso_date(None) is None
    assert config_flow._iso_date(date(2026, 11, 29)) == "2026-11-29"
    assert config_flow._iso_date(datetime(2026, 11, 29, 8, 0)) == "2026-11-29"
    assert config_flow._iso_date("  ") is None
    assert config_flow._iso_date("2026-11-29") == "2026-11-29"

    flow = config_flow.SpotOfShadeConfigFlow()
    flow.hass = hass
    hass.states.async_set(
        "sensor.pv", "1", {"friendly_name": "Balkon PV", "unit_of_measurement": "W"}
    )
    assert flow._default_name("sensor.pv") == "Balkon PV"
    hass.states.async_set("sensor.pv", "1", {"unit_of_measurement": "W"})
    assert flow._default_name("sensor.pv") == "Pv"
    assert flow._default_name("sensor.unknown") == "Unknown"


async def test_the_analysis_failure_falls_back_to_one_degree(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import config_flow

    async def boom(hass_, config, days=None):
        raise RuntimeError("recorder down")

    monkeypatch.setattr(config_flow, "async_analyze", boom)
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "none", CONF_CROP: "auto"}
    )
    assert result["step_id"] == "resolution"
    assert result["description_placeholders"]["recommendation"] == "1°"


async def test_the_history_step_can_request_an_import(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import CONF_INITIAL_IMPORT, CONF_START

    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "none", CONF_CROP: "auto"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["step_id"] == "history"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": True, CONF_START: "2026-01-01"}
    )
    assert result["type"] == "create_entry"
    assert result["data"][CONF_INITIAL_IMPORT][CONF_START] == "2026-01-01"


async def test_invalid_stored_labels_and_crop_fall_back(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import CONF_LABELS

    data = dict(ENTRY_DATA)
    data[CONF_LABELS] = "weird"
    data[CONF_CROP] = "weird"
    entry = await _setup_entry(hass, data)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    # the garbage labels/crop must not disturb the reconfigure flow
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_resolution"


async def test_reconfigure_survives_an_out_of_range_stored_cell_size(
    hass: HomeAssistant,
) -> None:
    """A hand-edited cell width must not crash the repair flow."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**ENTRY_DATA, CONF_CELL_SIZE: 9},
        title="Ost",
        entry_id="bad-cell-size",
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure_bounds"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure_resolution"
    assert _preselected_cell_size(result) == "5"


async def test_failed_setup_stops_the_runtime_and_leaves_no_timer(
    hass: HomeAssistant, freezer, hass_storage, monkeypatch
) -> None:
    """A platform setup error must not leave the started runtime alive."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)

    async def fail_forward(*args, **kwargs):
        raise RuntimeError("platform setup failed")

    monkeypatch.setattr(hass.config_entries, "async_forward_entry_setups", fail_forward)
    hass.states.async_set("sensor.pv", "0", _power(0))
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="bootfail"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is False
    assert entry.state is ConfigEntryState.SETUP_ERROR
    runtime = entry.runtime_data
    assert runtime is not None

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 0
    assert f"spot_of_shade.{entry.entry_id}" not in hass_storage


async def test_reload_after_failed_setup_stops_the_old_runtime(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    """A repaired reload must not run the previous failed runtime next to it."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.spot_of_shade.const import DOMAIN

    freezer.move_to(NOON)
    original = hass.config_entries.async_forward_entry_setups
    calls = {"count": 0}

    async def fail_once(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("platform setup failed")
        return await original(*args, **kwargs)

    monkeypatch.setattr(
        hass.config_entries, "async_forward_entry_setups", fail_once
    )
    hass.states.async_set("sensor.pv", "0", _power(0))
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="bootreload"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is False
    old = entry.runtime_data
    assert old is not None

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    new = entry.runtime_data
    assert entry.state is ConfigEntryState.LOADED
    assert new is not old
    assert old._stopped is True

    freezer.tick(timedelta(seconds=61))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert old.data.heatmap.filled_cells == 0
    assert new.data.heatmap.filled_cells == 1

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_reconfigure_after_failed_setup_reloads_the_repaired_entry(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    """A repaired entry has no update listener yet, so its flow reloads it."""
    from custom_components.spot_of_shade.const import (
        CONF_AZIMUTH_MAX,
        CONF_AZIMUTH_MIN,
        CONF_ELEVATION_MIN,
    )

    freezer.move_to(NOON)
    original = hass.config_entries.async_forward_entry_setups
    calls = {"count": 0}

    async def fail_once(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("platform setup failed")
        return await original(*args, **kwargs)

    monkeypatch.setattr(
        hass.config_entries, "async_forward_entry_setups", fail_once
    )
    hass.states.async_set("sensor.pv", "0", _power(0))
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="repair"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id) is False
    assert entry.state is ConfigEntryState.SETUP_ERROR

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Neu", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_AZIMUTH_MIN: 0,
            CONF_AZIMUTH_MAX: 360,
            CONF_ELEVATION_MIN: -5,
        },
    )
    assert result["step_id"] == "reconfigure_resolution"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.title == "Neu"

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
