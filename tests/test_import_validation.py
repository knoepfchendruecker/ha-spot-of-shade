"""Import validation, metadata units, store payloads and raw statistics."""

from __future__ import annotations

from pathlib import Path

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
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    ATTR_ENTRY_ID,
    CONF_CROP,
    CONF_LOCATION,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_a_second_import_is_refused_while_the_unit_is_checked(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The slot has to be taken before the first await, not after it.

    A history import validates the sensor unit first, which awaits the statistics
    metadata. Without the flag, a second call finds no task during that await and
    starts a second import next to the first.
    """
    import asyncio

    from custom_components.spot_of_shade import backfill, recorder
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    gate = asyncio.Event()

    async def slow_unit(hass_, entity_id):
        await gate.wait()
        return 1.0

    async def no_import(*args, **kwargs):
        return {}

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(recorder, "async_unit_factor", slow_unit)
    monkeypatch.setattr(backfill, "async_import_history", no_import)

    first = asyncio.create_task(
        runtime.start_import_history(dt_util.utcnow() - timedelta(days=1))
    )
    await asyncio.sleep(0)
    assert runtime.import_running is True

    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_history(dt_util.utcnow() - timedelta(days=1))
    assert caught.value.translation_key == "already_running"

    source = Path(hass.config.path("spot_of_shade", "imports", "while-starting.csv"))
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("180,30,100\n", encoding="utf-8")
    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_csv(source)
    assert caught.value.translation_key == "already_running"

    gate.set()
    await first
    task = runtime.imports.task
    assert task is not None
    await task
    assert runtime.import_running is False


async def test_the_statistics_metadata_unit_is_validated(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The fallback unit comes from the statistics and is checked like any other."""
    from homeassistant.components import recorder as recorder_module

    from custom_components.spot_of_shade import recorder
    from custom_components.spot_of_shade.errors import BackfillError

    await _setup_entry(hass)
    hass.states.async_remove("sensor.pv")

    class FakeInstance:
        async def async_add_executor_job(self, func, *args):
            return "MW"

    monkeypatch.setattr(recorder_module, "get_instance", lambda hass_: FakeInstance())

    with pytest.raises(BackfillError) as caught:
        await recorder.async_unit_factor(hass, "sensor.pv")
    assert caught.value.translation_key == "unit_unknown"


async def test_statistics_import_uses_the_metadata_unit_after_a_unit_change(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Old long-term statistics stay in their metadata unit, not the live unit."""
    from homeassistant.components import recorder as recorder_module

    from custom_components.spot_of_shade import backfill, recorder

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set(
        "sensor.pv", "1.2", {"unit_of_measurement": "kW", "state_class": "measurement"}
    )
    runtime.data.reset()
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def no_raw(hass_, entity_id, start, end):
        return []

    async def two_hours(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=10),
                "end": day.replace(hour=11),
                "max": 500,
            }
        ]

    class FakeInstance:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    monkeypatch.setattr(recorder_module, "get_instance", lambda hass_: FakeInstance())
    monkeypatch.setattr(recorder, "_query_statistic_unit", lambda hass_, entity_id: "W")
    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", no_raw)
    monkeypatch.setattr(backfill, "async_statistics", two_hours)

    await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )
    assert runtime.data.heatmap.reference == 500


@pytest.mark.parametrize(
    "payload",
    [
        [],
        5,
        {"codec": "u32u16-zlib-b64", "grid": [], "payload": "AAAA"},
        {"codec": "u32u16-zlib-b64", "grid": None, "payload": "AAAA"},
    ],
)
async def test_a_malformed_store_payload_starts_empty(
    hass: HomeAssistant, hass_storage, payload
) -> None:
    """A shape the codec does not expect must not abort the whole setup."""
    import json

    store_key = "spot_of_shade.testentry"
    stored = {
        "version": 1,
        "minor_version": 1,
        "key": store_key,
        "data": {"data": payload, "stats": {"samples": 1}},
    }
    hass_storage[store_key] = stored
    store_file = Path(hass.config.path(".storage", store_key))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    original = json.dumps(stored).encode()
    store_file.write_bytes(original)

    try:
        entry = await _setup_entry(hass)
        assert entry.state is ConfigEntryState.LOADED
        assert entry.runtime_data.data.heatmap.filled_cells == 0
        assert entry.runtime_data.data.stats.samples == 0
        backups = sorted(
            store_file.parent.glob(f"{store_key}.unreadable.*")
        )
        assert len(backups) == 1
        assert backups[0].read_bytes() == original
    finally:
        for backup in store_file.parent.glob(f"{store_key}.unreadable.*"):
            backup.unlink(missing_ok=True)
        store_file.unlink(missing_ok=True)


async def test_a_token_reads_the_file_it_was_issued_for(
    hass: HomeAssistant,
) -> None:
    """Validating and reading must use the same ticket.

    A second export between the two steps would otherwise make the old url serve
    the newer file.
    """
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    first_name, first_url = await runtime.async_export_csv()
    token = first_url.split("token=")[1]
    ticket = runtime.export_ticket(token)
    assert ticket is not None

    await runtime.async_export_csv()  # replaces the outstanding ticket
    assert runtime.export_ticket(token) is None  # the url is retired

    download = ticket.read()
    payload, name = download
    # the ticket still serves the bytes it was issued for, not the newer export
    assert name == ticket.filename == first_name
    assert payload.decode("utf-8").startswith("azimuth,elevation,watt,count")


async def test_a_csv_reset_does_not_reread_the_standing_value(
    hass: HomeAssistant, freezer
) -> None:
    """reset_first empties the data layer; the standing value must stay out."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    # refused by the minimum spacing, so the sampler still marks the 500 W value;
    # after the reset the standing 600 W must not slip into the fresh map
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set("sensor.pv", "600", _power(600))
    await hass.async_block_till_done()

    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "reset.csv"
    source.write_text(f"{start.isoformat()},420\n", encoding="utf-8")

    await runtime.start_import_csv(source, reset_first=True)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    index = runtime.grid.cell(*runtime.sun.at(start))
    assert index is not None
    assert runtime.data.heatmap.maxima[index] == 420

    # past the spacing, the heartbeat would take the standing 600 W if the import
    # reset had not marked it
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert runtime.data.heatmap.maxima[index] == 420


async def test_an_expired_ticket_releases_its_payload(
    hass: HomeAssistant, freezer
) -> None:
    """The bytes go away when the link can no longer be used."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    _, url = await runtime.async_export_csv()
    token = url.split("token=")[1]
    assert runtime.export_ticket(token) is not None

    freezer.tick(timedelta(minutes=11))
    assert runtime.export_ticket(token) is None
    assert runtime.exporter.ticket is None


async def test_a_failed_upload_copy_leaves_no_half_file(
    monkeypatch, tmp_path
) -> None:
    """A copy that dies after creating the target must not leave it behind."""
    from custom_components.spot_of_shade import backfill

    source = tmp_path / "in.csv"
    source.write_text("a,b\n", encoding="utf-8")
    attempted: list[Path] = []

    def broken(_source, target):
        attempted.append(Path(target))
        Path(target).write_text("half", encoding="utf-8")
        raise OSError("disk full")

    monkeypatch.setattr("shutil.copyfile", broken)
    with pytest.raises(OSError):
        backfill._copy_upload(source)
    assert attempted and all(not target.exists() for target in attempted)


async def test_raw_data_keeps_the_statistics_out_of_its_hour(
    hass: HomeAssistant, monkeypatch
) -> None:
    """An hour with raw data stays raw even when that value is out of bounds.

    Otherwise the hourly statistics fill the same hour a second time, and a 0 W
    value can be painted into the twilight the raw data never reached.
    """
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def night_raw(hass_, entity_id, start, end):
        # 00:30 UTC in June: the sun is far below the lower bound of the grid
        return [{"state": "0", "last_changed": day.replace(hour=0, minute=30)}]

    async def night_statistic(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=0),
                "end": day.replace(hour=1),
                "max": 60,
            }
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", night_raw)
    monkeypatch.setattr(backfill, "async_statistics", night_statistic)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )

    # the raw value was seen and rejected, but its hour stays raw
    assert result["counts"]["raw"]["outside"] == 1
    assert result["counts"]["lts"]["hours_written"] == 0
    assert result["counts"]["lts"]["cells_written"] == 0


async def test_an_ancient_start_is_clamped(hass: HomeAssistant, monkeypatch) -> None:
    """A typo like 1900 would queue tens of thousands of recorder queries."""
    from custom_components.spot_of_shade import recorder

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    start, _end = recorder.validate_import_window(
        hass, datetime(1900, 1, 1, tzinfo=dt_util.UTC)
    )
    assert start > dt_util.utcnow() - timedelta(days=recorder.MAX_HISTORY_DAYS + 1)


async def test_a_measurement_outside_the_window_widens_the_crop(
    hass: HomeAssistant, freezer
) -> None:
    """crop: auto derives its window from the data, so it must follow the data."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    # a picture cropped to the cells around north, where no sun ever stands
    runtime.window_state.window = bounds.Window(columns=(0, 5), rows=None)
    assert runtime.window.columns == (0, 5)

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()

    assert runtime.window.columns != (0, 5)
    position = runtime.sampler.last_position
    assert position is not None
    index = runtime.grid.cell(*position)
    assert index is not None
    _row, column = divmod(index, runtime.grid.columns)
    assert runtime.window.columns is None or (
        runtime.window.columns[0] <= column <= runtime.window.columns[1]
    )

    assert runtime.window_info is not None and runtime.window_info["cropped"] is True
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert sensor_id is not None
    status = hass.states.get(sensor_id)
    assert status is not None
    assert "window" not in status.attributes


async def test_a_dim_sample_outside_the_window_is_not_refreshed(
    hass: HomeAssistant, freezer
) -> None:
    """measure() ignores dim cells, so a refresh would repeat the same no-op."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    runtime.window_state.window = bounds.Window(columns=(0, 5), rows=None)
    runtime.add_measurement(180, 60, 5000, at=dt_util.utcnow())  # the reference

    calls: list[int] = []
    runtime.async_refresh_suggestion = lambda: calls.append(1)

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "1", _power(1))
    await hass.async_block_till_done()
    # the sample reached the sampler, so the missing refresh is the USED_SHARE gate
    assert runtime.data.heatmap.filled_cells == 2
    assert calls == []  # 1 W is below 2 % of 5000, so it cannot move the extent


async def test_auto_crop_follows_a_fresh_live_entry(
    hass: HomeAssistant, freezer
) -> None:
    """A new entry starts on the full grid; the first real sample crops it."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    assert runtime.window == bounds.Window()  # empty map, no extent yet

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "800", _power(800))
    await hass.async_block_till_done()

    assert runtime.window != bounds.Window()
    assert runtime.window.rows is not None


async def test_a_sample_inside_the_extent_does_not_refresh_a_full_window(
    hass: HomeAssistant, freezer
) -> None:
    """While the window is full, only a sample outside the extent can move it."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    assert runtime.add_measurement(90, 10, 800, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()
    runtime.window_state.window = bounds.Window()  # a full circle keeps the full window

    assert (
        runtime.window_state.should_follow(runtime.data.heatmap, 90, 10) is False
    )  # inside the extent

    # the sample is already in the map, as in the live path, but outside the extent
    assert runtime.add_measurement(200, 30, 700, at=dt_util.utcnow())
    assert runtime.window_state.should_follow(runtime.data.heatmap, 200, 30) is True


async def test_zero_watt_samples_do_not_refresh_the_crop(
    hass: HomeAssistant, freezer
) -> None:
    """0 W is a measurement, but it gives measure() no extent to crop to."""
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    calls: list[int] = []
    runtime.async_refresh_suggestion = lambda: calls.append(1)

    # 0 -> 0 is a report, not a state change; go through unavailable so the first
    # accepted value is a real 0 W measurement
    hass.states.async_set("sensor.pv", "unavailable")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "0", _power(0))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 1
    assert calls == []


async def test_unloading_while_the_unit_is_resolved_starts_nothing(
    hass: HomeAssistant, monkeypatch
) -> None:
    """No reset, no task and no store write may follow an unload."""
    import asyncio

    from custom_components.spot_of_shade import recorder
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    gate = asyncio.Event()

    async def slow_unit(hass_, entity_id):
        await gate.wait()
        return 1.0

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(recorder, "async_unit_factor", slow_unit)

    started = asyncio.create_task(
        runtime.start_import_history(dt_util.utcnow() - timedelta(days=1))
    )
    await asyncio.sleep(0)
    assert runtime.import_running is True

    assert await hass.config_entries.async_unload(entry.entry_id)
    gate.set()
    with pytest.raises(BackfillError) as caught:
        await started
    assert caught.value.translation_key == "entry_not_loaded"
    assert runtime.imports.task is None


async def test_an_unsupported_unit_is_reported_as_a_repair_issue(
    hass: HomeAssistant, freezer
) -> None:
    """A sensor stuck on MW looks alive but records nothing; say so."""
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    registry = ir.async_get(hass)
    issue_id = f"unsupported_unit_{entry.entry_id}"

    hass.states.async_set("sensor.pv", "1.2", _power(1.2, "MW"))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is not None

    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_a_closed_importer_reports_the_entry_id(hass: HomeAssistant) -> None:
    """The service error's translation needs the entry, not a bare key."""
    from custom_components.spot_of_shade.const import (
        SERVICE_IMPORT_HISTORY,
    )

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.imports._closed = True

    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_IMPORT_HISTORY,
            {
                ATTR_ENTRY_ID: entry.entry_id,
                "start": (dt_util.utcnow() - timedelta(days=1)).date().isoformat(),
            },
            blocking=True,
        )
    assert caught.value.translation_key == "entry_not_loaded"
    assert caught.value.translation_placeholders["entry_id"] == entry.entry_id


async def test_an_import_step_aborts_when_the_entry_disappears(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A form error cannot be shown for an entry that is no longer loaded."""
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    async def gone(*args, **kwargs):
        raise BackfillError("entry_not_loaded", entry_id=entry.entry_id)

    monkeypatch.setattr(runtime, "start_import_history", gone)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    started = await hass.config_entries.options.async_configure(
        form["flow_id"], {"next_step_id": "import_history"}
    )
    result = await hass.config_entries.options.async_configure(
        started["flow_id"], {"start": "2026-01-01"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "entry_not_loaded"


async def test_an_unsupported_unit_issue_follows_the_unit(
    hass: HomeAssistant, freezer
) -> None:
    """A second unusable unit must replace the first on the repair card."""
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    registry = ir.async_get(hass)
    issue_id = f"unsupported_unit_{entry.entry_id}"

    hass.states.async_set("sensor.pv", "1", _power(1, "MW"))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_placeholders["unit"] == "MW"

    hass.states.async_set("sensor.pv", "1", _power(1, "BTU"))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_placeholders["unit"] == "BTU"

    # a missing sensor is reported by the missing issue, not by this one
    hass.states.async_set("sensor.pv", "unavailable", _power(0))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_a_rounded_sample_at_the_threshold_is_shown(
    hass: HomeAssistant, freezer
) -> None:
    """The crop gate has to use the rounded maximum measure() sees."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    runtime.window_state.window = bounds.Window(columns=(0, 5), rows=None)
    runtime.add_measurement(180, 60, 5000, at=dt_util.utcnow())  # threshold 100

    calls: list[int] = []
    runtime.async_refresh_suggestion = lambda: calls.append(1)

    # 99.6 is stored as 100, which reaches the 2 % threshold of 5000
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "99.6", _power(99.6))
    await hass.async_block_till_done()
    assert calls


async def test_only_the_import_query_asks_for_attributes(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The attribute join is needed per row for the unit, not for the cadence."""
    from homeassistant.components import recorder as recorder_module
    from homeassistant.components.recorder import history as history_module

    from custom_components.spot_of_shade import recorder

    seen: list[bool] = []

    def fake_states(
        hass_, start, end, entity_id, *, no_attributes, include_start_time_state
    ):
        seen.append(no_attributes)
        return {}

    class FakeInstance:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    monkeypatch.setattr(recorder_module, "get_instance", lambda hass_: FakeInstance())
    monkeypatch.setattr(history_module, "state_changes_during_period", fake_states)
    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)

    now = dt_util.utcnow()
    await recorder.async_collect_timestamps(
        hass, "sensor.pv", days=1, max_rows=100
    )
    assert seen == [True]  # cadence analysis: timestamps only

    await recorder.async_raw_states(hass, "sensor.pv", now - timedelta(days=1), now)
    assert seen[-1] is False  # import: attributes for the per-row unit


async def test_the_export_service_returns_an_absolute_url(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A script that uses the response should not have to know the base url."""
    from custom_components.spot_of_shade import http as http_module
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    monkeypatch.setattr(http_module, "get_url", lambda hass_: "https://haus.example/")
    entry = await _setup_entry(hass)

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["url"].startswith("https://haus.example/api/spot_of_shade/export/")
    assert "?token=" in result["url"]
    assert result == {
        "filename": "ost-heatmap.csv",
        "url": result["url"],
    }
