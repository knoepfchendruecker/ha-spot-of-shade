"""Recorder history, long-term statistics, upload cleanup and standing values."""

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
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)
from support import (
    ENTRY_DATA,
    NOON,
    _entity_id,
    _fake_unit,
    _power,
    _preselected_cell_size,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_CELL_SIZE,
    CONF_CONFIRM,
    CONF_CROP,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    DOMAIN,
)
from custom_components.spot_of_shade.stats import ImportRecord

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_backfilled_measurement_keeps_its_timestamp(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    old = dt_util.utcnow() - timedelta(days=400)
    runtime.add_measurement(180, 30, 300, at=old)
    assert runtime.data.stats.last_sample.at == dt_util.as_utc(old)
    assert runtime.data.stats.last_sample.to_dict()["at"] == (
        dt_util.as_utc(old).isoformat()
    )

    # a CSV import carries no timestamp and must not fake a fresh measurement
    runtime.add_measurement(181, 31, 310)
    assert runtime.data.stats.last_sample.at == dt_util.as_utc(old)

    runtime.add_measurement(182, 32, 320, at=dt_util.utcnow())
    assert runtime.data.last_sample_at > old

    # the same stamp twice: the value that arrived last is what the sensor shows
    # (>= on purpose, unchanged since the first release), the cell keeps its max
    stamp = runtime.data.last_sample_at + timedelta(seconds=1)
    runtime.add_measurement(183, 33, 330, at=stamp)
    runtime.add_measurement(183, 33, 340, at=stamp)
    assert runtime.data.stats.last_sample.watt == 340
    assert runtime.data.heatmap.reference == 340


async def test_backfill_fills_only_the_hours_without_raw_data(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def fake_raw(hass_, entity_id, start, end):
        return [
            {
                "state": "400",
                "last_changed": day.replace(hour=10, minute=5),
            },
            {
                "state": "500",
                "last_changed": day.replace(hour=11, minute=5),
            },
        ]

    async def fake_statistics(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=hour),
                "end": day.replace(hour=hour + 1),
                "max": 100 + hour,
            }
            for hour in (9, 10, 11, 12, 13)
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", fake_raw)
    monkeypatch.setattr(backfill, "async_statistics", fake_statistics)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )

    assert result["counts"]["raw"]["merged"] == 2
    # hours 9, 12, 13 - not 10 and 11
    assert result["counts"]["lts"]["cells_written"] == 3
    assert result["counts"]["lts"]["hours_written"] == 3
    assert runtime.data.heatmap.filled_cells == 5


async def test_csv_import_reads_windows_1252(hass: HomeAssistant, caplog) -> None:
    """A German Excel CSV with umlaut bytes must not fail as unreadable."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    path = Path(hass.config.path("spot_of_shade", "imports", "windows-1252.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"S\xfcd;Elevation;Watt\n180;30;420\n")

    with caplog.at_level("WARNING", logger="custom_components.spot_of_shade.backfill"):
        await runtime.start_import_csv(path)
        for _ in range(100):
            await hass.async_block_till_done()
            if not runtime.import_running:
                break

    assert "Windows-1252" in caplog.text
    index = runtime.data.heatmap.grid.cell(180, 30)
    assert index is not None
    assert runtime.data.heatmap.maxima[index] == 420


async def test_failed_csv_import_persists_what_was_merged(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    path = Path(hass.config.path("spot_of_shade", "imports", "partial.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("180,30,100\n190,20,200\n200,10,300\n", encoding="utf-8")

    original = runtime.add_measurement
    seen = {"count": 0}

    def flaky(*args, **kwargs):
        seen["count"] += 1
        if seen["count"] > 1:
            raise RuntimeError("sensor exploded")
        return original(*args, **kwargs)

    runtime.add_measurement = flaky  # type: ignore[method-assign]
    await runtime.start_import_csv(path)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert runtime.data.heatmap.filled_cells == 1

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.data.heatmap.filled_cells == 1


async def test_corrupt_storage_starts_with_an_empty_heatmap(
    hass: HomeAssistant,
) -> None:
    import json

    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(
        json.dumps(
            {
                "version": 1,
                "minor_version": 1,
                "key": "spot_of_shade.testentry",
                "data": {
                    "data": {
                        "codec": "u32u16-zlib-b64",
                        "grid": {
                            "azimuth_min": 0,
                            "azimuth_span": 360,
                            "elevation_min": -5,
                            "elevation_max": 90,
                            "cell_size": 1,
                        },
                        "payload": "definitely not zlib",
                    },
                    "stats": {},
                },
            }
        ),
        encoding="utf-8",
    )

    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data.heatmap.filled_cells == 0


async def test_progress_does_not_rotate_the_image_token(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None
    before = hass.states.get(image_id).attributes["entity_picture"]

    runtime.imports.progress = {"phase": "history", "processed": 3, "total": 10}
    runtime.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] == before

    runtime.add_measurement(120, 40, 500, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] != before


def test_backfill_hour_helpers() -> None:
    from custom_components.spot_of_shade.backfill import (
        _hour_bucket,
        _intersecting_hours,
    )

    moment = dt_util.utc_from_timestamp(1_782_000_000).replace(minute=37, second=5)
    assert _hour_bucket(moment).minute == 0
    assert _hour_bucket(moment).second == 0
    assert len(_intersecting_hours(moment, moment + timedelta(days=1))) == 25
    three_hours = moment + timedelta(hours=3)
    five_minutes = moment + timedelta(minutes=5)
    assert len(_intersecting_hours(_hour_bucket(moment), three_hours)) == 4
    assert len(_intersecting_hours(_hour_bucket(moment), five_minutes)) == 1


async def test_options_csv_import_with_bad_upload_reports_an_error(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    assert entry.runtime_data.import_running is False

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    assert form["type"] == "form"

    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"file": "00000000-0000-0000-0000-000000000000"}
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": "csv_failed"}
    assert result["step_id"] == "import_csv"


async def test_the_standing_value_is_not_a_measurement(
    hass: HomeAssistant, freezer
) -> None:
    """A restored value must not enter the map at the current sun."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    # a sensor whose last value is three hours old when the entry is set up
    hass.states.async_set("sensor.pv", "300", _power(300))
    recorded_at = dt_util.utcnow()
    freezer.tick(timedelta(hours=3))

    entry = MockConfigEntry(domain=DOMAIN, data=dict(ENTRY_DATA), title="Ost")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    runtime = entry.runtime_data
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.last_sample_at is None
    assert runtime.sampler.last_stamp == recorded_at

    # the next real change is recorded at its own timestamp, not at "now"
    freezer.tick(timedelta(seconds=1))
    changed_at = dt_util.utcnow()
    hass.states.async_set("sensor.pv", "450", _power(450))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.last_sample_at is not None
    sample = runtime.data.stats.last_sample
    assert sample is not None
    assert sample.at == changed_at


async def test_an_attribute_update_is_not_a_new_measurement(
    hass: HomeAssistant, freezer
) -> None:
    """last_updated moves for attributes too; only last_changed is a new value."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "300", _power(300))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.sample_count == 1

    freezer.tick(timedelta(seconds=61))
    # same 300 W, but the attributes change (a poll, a forecast, a unit note)
    hass.states.async_set("sensor.pv", "300", {**_power(300), "forecast": 1})
    await hass.async_block_till_done()

    assert runtime.data.heatmap.sample_count == 1


async def test_a_reset_does_not_reread_the_standing_value(
    hass: HomeAssistant, freezer
) -> None:
    """The map starts empty; a value skipped before the reset stays skipped."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    # a change inside the minimum spacing is not accepted; its timestamp must not
    # leak into the fresh map through the reset
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set("sensor.pv", "600", _power(600))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 0

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "650", _power(650))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1


async def test_image_throttle_publishes_the_final_state(
    hass: HomeAssistant, freezer
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.spot_of_shade.const import IMAGE_THROTTLE

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None
    start = hass.states.get(image_id).attributes["entity_picture"]

    runtime.add_measurement(120, 40, 100, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    first = hass.states.get(image_id).attributes["entity_picture"]
    assert first != start

    freezer.tick(timedelta(seconds=5))
    runtime.add_measurement(130, 41, 120, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] == first

    freezer.tick(timedelta(seconds=IMAGE_THROTTLE + 1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] != first


async def test_an_import_shows_its_result_without_waiting_for_the_throttle(
    hass: HomeAssistant,
) -> None:
    """The 30 second throttle is for a running import, not for its result."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None

    runtime.add_measurement(120, 40, 100, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    first = hass.states.get(image_id).attributes["entity_picture"]

    # the import runs inside the throttle window the first sample opened
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "bkw-20261124-220000.csv"
    path.write_text("130,45,150\n", encoding="utf-8")
    await runtime.start_import_csv(path, cleanup=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is None
    assert hass.states.get(image_id).attributes["entity_picture"] != first


async def test_a_spread_import_leaves_measured_cells_alone(
    hass: HomeAssistant,
) -> None:
    """fill_only is on by default: a coarse arc may not raise a fine measurement."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    end = start + timedelta(hours=1)
    measured = runtime.sun.at(start + timedelta(minutes=20))
    index = runtime.grid.cell(*measured)
    assert index is not None
    runtime.add_measurement(*measured, 100, at=start + timedelta(minutes=20))

    source = Path(hass.config.path("spot_of_shade", "imports", "arc.csv"))
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        f"{start.isoformat()},500\n{end.isoformat()},500\n", encoding="utf-8"
    )
    await runtime.start_import_csv(source, spread_gaps=True)
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    assert heatmap.maxima[index] == 100
    assert heatmap.counts[index] == 1
    record = runtime.data.stats.last_import
    assert record is not None and record.fill_only is True


async def test_download_token_expiry_and_rotation(
    hass: HomeAssistant, hass_client, freezer
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "250", _power(250))
    await hass.async_block_till_done()

    client = await hass_client()
    _, url = await runtime.async_export_csv()
    assert (await client.get(url)).status == 200

    freezer.tick(timedelta(minutes=11))
    assert (await client.get(url)).status == 401

    _, fresh = await runtime.async_export_csv()
    assert (await client.get(fresh)).status == 200
    assert (await client.get(url)).status == 401  # the old token is gone

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await client.get(fresh)).status == 404


async def test_history_import_plans_sun_positions_off_the_event_loop(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Raw rows and hourly spread arcs are planned in the executor."""
    import threading

    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    loop_thread = threading.get_ident()
    seen: list[int] = []
    original = runtime.sun.at

    def recording(when):
        seen.append(threading.get_ident())
        return original(when)

    monkeypatch.setattr(runtime.sun, "at", recording)
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def fake_raw(hass_, entity_id, start, end):
        return [
            {"state": "400", "last_changed": day.replace(hour=10, minute=5)},
            {"state": "500", "last_changed": day.replace(hour=11, minute=5)},
        ]

    async def fake_statistics(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=hour),
                "end": day.replace(hour=hour + 1),
                "max": 100 + hour,
            }
            for hour in (9, 10, 11, 12, 13)
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", fake_raw)
    monkeypatch.setattr(backfill, "async_statistics", fake_statistics)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
    )

    assert result["counts"]["raw"]["merged"] == 2
    assert result["counts"]["lts"]["hours_written"] == 3
    assert seen
    assert loop_thread not in seen


async def test_lts_spread_uses_the_hour_midpoint(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def no_raw(hass_, entity_id, start, end):
        return []

    async def two_hours(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=hour),
                "end": day.replace(hour=hour + 1),
                "max": 300 + hour,
            }
            for hour in (10, 11)
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", no_raw)
    monkeypatch.setattr(backfill, "async_statistics", two_hours)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
    )

    assert result["counts"]["lts"]["hours_written"] == 2
    # cells, not hours
    assert (
        result["counts"]["lts"]["cells_written"]
        > result["counts"]["lts"]["hours_written"]
    )
    # cells, not hours; the later higher hour rewrote an overlapping cell
    assert (
        runtime.data.heatmap.filled_cells
        < result["counts"]["lts"]["cells_written"]
    )
    # Spread cells are estimates: they must not become last_sample or keep the
    # liveness clock fresh.
    assert runtime.data.last_sample_at is None

    again = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
    )
    # the second run finds every cell filled: an estimate does not write again
    assert again["counts"]["lts"]["hours_written"] == 0
    assert again["counts"]["lts"]["cells_written"] == 0
    assert again["counts"]["lts"]["filled_skipped"] > 0
    assert runtime.data.last_sample_at is None

    # with the guard off it writes the arc again (maxima win, the counters grow)
    blind = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
        fill_only=False,
    )
    assert blind["counts"]["lts"]["hours_written"] == 2
    assert blind["counts"]["lts"]["cells_written"] > 0
    assert blind["counts"]["lts"]["filled_skipped"] == 0


async def test_options_flow_aborts_when_the_entry_is_unloaded(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "abort"
    assert result["reason"] == "entry_not_loaded"
    assert result["description_placeholders"] == {"name": "Ost"}


async def test_upload_copy_is_removed_after_a_successful_import(
    hass: HomeAssistant, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    ours = tmp_path / "bkw-20261122-210000.csv"
    ours.write_text("180,30,100\n", encoding="utf-8")

    await runtime.start_import_csv(ours, cleanup=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is None
    assert not ours.exists()

    # a file the caller placed itself survives
    theirs = tmp_path / "merged_data.csv"
    theirs.write_text("190,20,200\n", encoding="utf-8")
    await runtime.start_import_csv(theirs)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert theirs.exists()


async def test_failed_import_removes_the_upload_copy(
    hass: HomeAssistant, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    ours = tmp_path / "bkw-20261122-211500-abcd1234.csv"
    ours.write_text("180,30,100\n190,20,200\n", encoding="utf-8")

    original = runtime.add_measurement
    seen = {"count": 0}

    def flaky(*args, **kwargs):
        seen["count"] += 1
        if seen["count"] > 1:
            raise RuntimeError("boom")
        return original(*args, **kwargs)

    runtime.add_measurement = flaky  # type: ignore[method-assign]
    await runtime.start_import_csv(ours, cleanup=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert not ours.exists()


async def test_cancelled_import_removes_the_upload_copy(
    hass: HomeAssistant, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    ours = tmp_path / "bkw-20261122-211600-abcd5678.csv"
    rows = "\n".join(f"{170 + i % 30},30,100" for i in range(20_000))
    ours.write_text(rows + "\n", encoding="utf-8")

    await runtime.start_import_csv(ours, cleanup=True)
    runtime.imports.task.cancel()
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert not ours.exists()


async def test_options_upload_is_cleaned_up(
    hass: HomeAssistant, monkeypatch, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    from custom_components.spot_of_shade import config_flow

    copy = tmp_path / "bkw-20261122-211700-abcd9999.csv"
    copy.write_text("180,30,100\n", encoding="utf-8")

    monkeypatch.setattr(
        config_flow, "store_uploaded_file", lambda hass_, upload: copy
    )

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"file": "00000000-0000-0000-0000-000000000001"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "csv_import_started"

    runtime = entry.runtime_data
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert not copy.exists()


async def test_refused_import_keeps_the_data(hass: HomeAssistant) -> None:
    """A refused start must not clear anything, not even with reset_first."""
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    # the harness has no recorder, so validation refuses before any reset
    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_history(
            dt_util.utcnow() - timedelta(days=1), reset_first=True
        )
    assert caught.value.translation_key == "recorder_unavailable"
    assert runtime.data.heatmap.filled_cells == 1


async def test_reset_first_clears_when_the_import_really_starts(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    async def no_rows(hass_, entity_id, start, end):
        return []

    async def stats(hass_, statistic_id, start, end):
        return []

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", no_rows)
    monkeypatch.setattr(backfill, "async_statistics", stats)
    monkeypatch.setattr(recorder, "async_unit_factor", _fake_unit)

    await runtime.start_import_history(
        dt_util.utcnow() - timedelta(days=1), include_lts=False, reset_first=True
    )
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.progress is None


async def test_reconfigure_reports_the_measured_recommendation(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The stored grid must not be presented as the measured recommendation."""
    from custom_components.spot_of_shade import config_flow
    from custom_components.spot_of_shade.sampling import SamplingAnalysis

    data = dict(ENTRY_DATA)
    data[CONF_CELL_SIZE] = 3
    entry = await _setup_entry(hass, data)

    async def fake_analysis(hass_, config, days=None):
        return SamplingAnalysis(
            sample_count=100,
            total_rows=100,
            enough_data=True,
            median_interval=600,
            azimuth_jump_p95=0.6,
            azimuth_jump_max=1.0,
            coverage={1: 0.9},
            recommendation=1,
        )

    monkeypatch.setattr(config_flow, "async_analyze", fake_analysis)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["step_id"] == "reconfigure_resolution"
    placeholders = result["description_placeholders"]
    assert placeholders["recommendation"] == "1°"  # measured
    assert placeholders["stored_cell_size"] == "3"  # still what the data is stored in
    # the selector starts with the grid in use, not with the recommendation: a
    # submit that changes nothing must not regrid a running installation
    assert _preselected_cell_size(result) == "3"


async def test_reset_is_refused_while_an_import_runs(hass: HomeAssistant) -> None:
    import asyncio

    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    # a task that is still running stands in for a real import
    pending = hass.async_create_task(asyncio.sleep(30), "pretend import")
    runtime.imports.task = pending
    try:
        with pytest.raises(BackfillError) as caught:
            runtime.reset()
    finally:
        pending.cancel()
        await hass.async_block_till_done()

    assert caught.value.translation_key == "already_running"
    assert runtime.data.heatmap.filled_cells == 1


async def test_options_reset_reports_a_running_import(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    def refuse() -> bool:
        raise BackfillError("already_running")

    monkeypatch.setattr(runtime, "reset", refuse)

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "reset"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONFIRM: True}
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": "already_running"}


async def test_reset_clears_the_statistics_too(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    from custom_components.spot_of_shade.stats import CsvCounts

    runtime.data.record_import(
        ImportRecord(
            kind="csv",
            duration=1.0,
            finished="",
            csv=CsvCounts(rows_parsed=10),
        )
    )

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.stats.samples == 0
    assert runtime.data.stats.last_sample is None
    assert runtime.data.stats.last_import is None


async def test_analysis_window_follows_the_recorder(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import analysis, config_flow, recorder

    monkeypatch.setattr(config_flow, "analysis_days", lambda _hass: 3)
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    # location -> picture
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "image"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "degrees", CONF_CROP: "auto"}
    )
    assert result["step_id"] == "resolution"
    assert result["description_placeholders"]["days"] == "3"

    # and the helper itself clamps to the retention
    monkeypatch.setattr(recorder, "purge_keep_days", lambda _hass: 4)
    assert analysis.analysis_days(hass) == 4
