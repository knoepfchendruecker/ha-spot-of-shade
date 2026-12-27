"""Import counters, version transitions and concurrency."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from support import (
    ENTRY_DATA,
    NOON,
    _entity_id,
    _power,
    _setup_duo_entries,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_LOCATION,
    CONF_MAX_POWER,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_history_import_counts_unusable_and_limited_rows(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Raw and hourly rows that are skipped end up in the right counters."""
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def mixed_raw(hass_, entity_id, start, end):
        return [
            {"state": "unavailable", "last_changed": day + timedelta(hours=10)},
            {"state": "400", "last_changed": start - timedelta(minutes=5)},
            {
                "state": "400",
                "last_changed": day + timedelta(hours=10),
                "attributes": {"unit_of_measurement": "MW"},
            },
            {"state": "50", "last_changed": day + timedelta(hours=10)},
            {"state": "500", "last_changed": day + timedelta(hours=11)},
            {"state": "0", "last_changed": day + timedelta(minutes=30)},
        ]

    async def mixed_statistics(hass_, statistic_id, start, end):
        return [
            {"start": "not-a-date", "max": 10},
            {
                "start": day.replace(hour=14),
                "end": day.replace(hour=15),
                "max": 500,
            },
            {"start": day.replace(hour=1), "end": day.replace(hour=2), "max": 100},
            {
                "start": day.replace(hour=15),
                "end": day.replace(hour=16),
                "max": 80,
            },
        ]

    async def unit(hass_, entity_id):
        return 1.0

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", mixed_raw)
    monkeypatch.setattr(backfill, "async_statistics", mixed_statistics)
    monkeypatch.setattr(backfill, "async_unit_factor", unit)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )

    assert result["counts"]["raw"] == {
        "usable": 3,
        "merged": 1,
        "outside": 1,
        "limit": 1,
        "unusable": 3,
    }
    assert result["counts"]["lts"] == {
        "values": 3,
        "hours_written": 1,
        "cells_written": 1,
        "filled_skipped": 0,
        "outside": 1,
        "limit": 1,
        "unusable": 1,
    }


async def test_csv_import_counts_limits_and_unusable_rows(
    hass: HomeAssistant,
) -> None:
    """Limit and outside verdicts reach both the positional and derived counters."""
    entry = await _setup_entry(hass, {**ENTRY_DATA, CONF_MAX_POWER: 100})
    runtime = entry.runtime_data
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "limits.csv"
    source.write_text(
        "180,30,500\n180,-89,50\n2026-06-21T10:00:00Z,500\n", encoding="utf-8"
    )

    await runtime.start_import_csv(source)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    record = runtime.data.stats.last_import
    assert record is not None
    assert record.to_dict()["counts"]["csv"] == {
        "rows_parsed": 3,
        "rows_derived": 1,
        "cells_written": 0,
        "spread_cells": 0,
        "outside": 1,
        "limit": 2,
        "unusable": 0,
    }


async def test_csv_import_counts_storage_overflow_as_unusable(
    hass: HomeAssistant,
) -> None:
    """Rows rejected by the storage limit are unusable without a max_power limit."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "overflow.csv"
    source.write_text(
        "180,30,5000000000\n2026-06-21T10:00:00Z,5000000000\n", encoding="utf-8"
    )

    await runtime.start_import_csv(source)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    record = runtime.data.stats.last_import
    assert record is not None
    assert record.to_dict()["counts"]["csv"] == {
        "rows_parsed": 2,
        "rows_derived": 1,
        "cells_written": 0,
        "spread_cells": 0,
        "outside": 0,
        "limit": 0,
        "unusable": 2,
    }


async def test_reset_clears_the_sampler_spacing_clock(
    hass: HomeAssistant, freezer
) -> None:
    """A real change right after a reset must not be consumed by the old spacing."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    freezer.tick(timedelta(seconds=9))
    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0

    # only 19 s after the pre-reset sample, but the fresh map must take it
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set("sensor.pv", "600", _power(600))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 600


async def test_csv_reset_first_refreshes_the_window_before_merging(
    hass: HomeAssistant, monkeypatch, tmp_path
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import backfill
    from custom_components.spot_of_shade.backfill import CsvBatch, CsvOp
    from custom_components.spot_of_shade.csvimport import Row

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()
    assert runtime.window.crops is True

    started = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def next_batch(planner):
        calls["n"] += 1
        if calls["n"] == 1:
            return CsvBatch(
                ops=[
                    CsvOp(
                        row=Row(watt=500, azimuth=180, elevation=30),
                        until=None,
                        plan=None,
                    )
                ],
                exhausted=False,
            )
        started.set()
        release.wait(5)
        return CsvBatch(ops=[], exhausted=True)

    monkeypatch.setattr(backfill.CsvPlanner, "next_batch", next_batch)
    source = tmp_path / "reset-window.csv"
    source.write_text("180,30,500\n", encoding="utf-8")
    await runtime.start_import_csv(source, reset_first=True)
    try:
        await hass.async_add_executor_job(started.wait, 2)
        assert runtime.import_running
        assert runtime.window.crops is False
        assert runtime.window.columns is None
        assert runtime.window.rows is None
        assert runtime.suggestion is not None
        assert runtime.suggestion["kind"] == "unknown"
    finally:
        release.set()
        for _ in range(100):
            if not runtime.import_running:
                break
            await asyncio.sleep(0.01)
        await hass.async_block_till_done()


async def test_csv_spread_estimates_never_become_last_sample(
    hass: HomeAssistant, tmp_path
) -> None:
    from datetime import UTC

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    start = datetime(2026, 6, 21, 11, 0, tzinfo=UTC)
    source = tmp_path / "spread-last-sample.csv"
    source.write_text(
        f'"{start.isoformat()}","50"\n'
        f'"{start.replace(minute=10).isoformat()}","200"\n',
        encoding="utf-8",
    )

    await runtime.start_import_csv(
        source, spread_gaps=True, fill_only=True
    )
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    # the second row is over the limit; the spread arc must not replace the
    # first real sample as last_sample
    assert runtime.data.heatmap.filled_cells > 1
    sample = runtime.data.stats.last_sample
    assert sample is not None
    assert sample.at == start
    assert sample.watt == 50


async def test_negative_measurement_is_zero_in_cell_and_last_sample(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "-100", _power(-100))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 0
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 0

    assert runtime.reset() is True
    assert runtime.add_measurement(170, 20, -75, at=dt_util.utcnow()) is True
    assert runtime.data.heatmap.reference == 0
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 0


async def test_sensor_health_changes_update_status_and_issues_immediately(
    hass: HomeAssistant, freezer
) -> None:
    from homeassistant.helpers import issue_registry as ir

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    status_id = _entity_id(hass, "sensor", "testentry_status")
    assert status_id is not None
    registry = ir.async_get(hass)

    hass.states.async_set("sensor.pv", "unavailable", _power(0))
    await hass.async_block_till_done()
    status = hass.states.get(status_id)
    assert status is not None and status.state == "sensor_unavailable"

    hass.states.async_remove("sensor.pv")
    await hass.async_block_till_done()
    status = hass.states.get(status_id)
    assert status is not None and status.state == "sensor_missing"
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}")

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "120", _power(120))
    await hass.async_block_till_done()
    status = hass.states.get(status_id)
    assert status is not None and status.state == "recording"
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}") is None

    freezer.tick(timedelta(seconds=120))
    hass.states.async_set(
        "sensor.pv",
        "1.2",
        {"unit_of_measurement": "MW"},
    )
    await hass.async_block_till_done()
    assert registry.async_get_issue(
        DOMAIN, f"unsupported_unit_{entry.entry_id}"
    )


async def test_concurrent_exports_keep_the_newest_request_link(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import export

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    started = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def slow_csv(heatmap):
        calls["n"] += 1
        if calls["n"] == 1:
            started.set()
            release.wait(5)
        return b"azimuth,elevation,watt,count\n"

    monkeypatch.setattr(export, "csv_bytes", slow_csv)
    first = asyncio.create_task(runtime.async_export_csv())
    try:
        await hass.async_add_executor_job(started.wait, 2)
        second = asyncio.create_task(runtime.async_export_csv())
        await asyncio.sleep(0)
        release.set()
        (_name1, url1), (_name2, url2) = await asyncio.gather(first, second)
    finally:
        release.set()

    token1 = url1.split("token=", 1)[1]
    token2 = url2.split("token=", 1)[1]
    assert runtime.export_ticket(token2) is not None
    assert runtime.export_ticket(token1) is None


async def test_export_racing_unload_is_refused(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import export
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    started = threading.Event()
    release = threading.Event()

    def slow_csv(heatmap):
        started.set()
        release.wait(5)
        return b"azimuth,elevation,watt,count\n"

    monkeypatch.setattr(export, "csv_bytes", slow_csv)
    task = asyncio.create_task(runtime.async_export_csv())
    try:
        await hass.async_add_executor_job(started.wait, 2)
        assert await hass.config_entries.async_unload(entry.entry_id)
        release.set()
        with pytest.raises(BackfillError) as caught:
            await task
        assert caught.value.translation_key == "entry_not_loaded"
    finally:
        release.set()
        if not task.done():
            task.cancel()


async def test_unload_cancels_the_limit_warning_task_before_it_notifies(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    import asyncio

    from custom_components.spot_of_shade import messages
    from custom_components.spot_of_shade.const import CONF_MAX_POWER

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    note_id = f"spot_of_shade_{entry.entry_id}_limit"
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_title(hass_, key, **placeholders):
        started.set()
        await release.wait()
        return "Limit"

    async def slow_message(hass_, key, **placeholders):
        return "Above limit"

    monkeypatch.setattr(messages, "title", slow_title)
    monkeypatch.setattr(messages, "message", slow_message)

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "200", _power(200))
    await asyncio.wait_for(started.wait(), 2)
    assert runtime.limit_warning.task is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert runtime.limit_warning.task is None
    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    notes = hass.data.get("persistent_notification", {})
    assert note_id not in notes


async def test_card_sun_batch_refuses_mismatched_locations(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct = await _setup_duo_entries(
        hass,
        {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}},
        {CONF_LOCATION: {"latitude": 52.50, "longitude": 13.32}},
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/sun",
            "entry_ids": [charge.entry_id, direct.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "location_mismatch"
