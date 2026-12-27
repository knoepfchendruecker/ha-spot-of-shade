"""Frozen picture and card payload formats and snapshot isolation."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from support import (
    _setup_duo_entries,
    _setup_entry,
    _setup_trio_entries,
)

from custom_components.spot_of_shade.stats import ImportRecord

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


OVERLAY_CHANNEL_KEYS = {
    "entry_id",
    "title",
    "status_entity",
    "image_entity",
    "labels",
    "values",
    "reference",
    "window_reference",
    "stats",
}
OVERLAY_TOP_KEYS = {
    "api_version",
    "grid",
    "window",
    "channels",
    "reference",
    "window_reference",
    "labels",
    "location",
    "timezone",
    "sun_paths",
}


async def test_rendered_png_picture_is_frozen(hass: HomeAssistant) -> None:
    """A complete picture (frame, horizon, ticks, labels) as golden PNG bytes."""
    import base64

    from custom_components.spot_of_shade.const import LABELS_DEGREES
    from custom_components.spot_of_shade.heatmap import NO_VALUE, Grid, Heatmap
    from custom_components.spot_of_shade.image import _render

    grid = Grid(
        azimuth_min=350,
        azimuth_span=20,
        elevation_min=-5,
        elevation_max=10,
        cell_size=1,
    )
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    for azimuth, elevation, watt, count in (
        (350, -5, 0, 1),
        (359, 0, 123, 2),
        (0, 0, 456, 7),
        (9, 3, 45, 1),
        (5, 10, 1000, 3),
    ):
        index = grid.cell(azimuth, elevation)
        assert index is not None
        heatmap.maxima[index] = watt
        heatmap.counts[index] = count

    payload = await hass.async_add_executor_job(
        _render, heatmap, 1, LABELS_DEGREES, "en", None
    )
    assert base64.b64encode(payload) == (
        b"iVBORw0KGgoAAAANSUhEUgAAABoAAAAiCAAAAABkCJbSAAAAVUlEQVR4nGOIwgkYyJZiQAX/"
        b"QQR2KYYhIcVNvoE9YADkAEn5EgY4G0jT2V+MuKUQ4ATuWMYjRUraICh14sQJEIFF6gQY45HC"
        b"aiDVpSAuxC6FAciTAgAoFdiL5+6dogAAAABJRU5ErkJggg=="
    )


async def test_card_payload_keys_are_frozen(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Top-level and nested WS payload keys of heatmap and sun are fixed."""
    entry = await _setup_entry(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    result = (await client.receive_json())["result"]
    assert set(result) == {
        "api_version",
        "entry_id",
        "title",
        "status_entity",
        "image_entity",
        "grid",
        "window",
        "values",
        "reference",
        "window_reference",
        "labels",
        "crop",
        "location",
        "timezone",
        "stats",
        "sun_paths",
    }
    assert set(result["grid"]) == {
        "azimuth_min",
        "azimuth_span",
        "elevation_min",
        "elevation_max",
        "cell_size",
        "columns",
        "rows",
    }
    assert set(result["window"]) == {
        "azimuth_min",
        "azimuth_max",
        "elevation_min",
        "elevation_max",
        "columns",
        "rows",
        "cropped",
        "column0",
        "row0",
    }
    assert set(result["values"]) == {
        "codec",
        "payload",
        "cells",
        "row_zero",
        "sentinel",
        "max_count",
    }
    assert set(result["stats"]) == {"filled_cells", "samples", "last_sample"}
    assert set(result["location"]) == {"latitude", "longitude"}
    assert set(result["sun_paths"]) == {"today", "june", "december"}

    await client.send_json(
        {"id": 2, "type": "spot_of_shade/sun", "entry_id": entry.entry_id}
    )
    sun = (await client.receive_json())["result"]
    assert set(sun) == {
        "azimuth",
        "elevation",
        "is_up",
        "at",
        "source_reported",
    }


async def test_duo_payload_keys_are_frozen(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """The two-service card reads a fixed top-level and channel shape."""
    await _setup_duo_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": ["chargeentry", "dischargeentry"],
        }
    )
    duo = (await client.receive_json())["result"]
    assert set(duo) == OVERLAY_TOP_KEYS
    assert all(set(channel) == OVERLAY_CHANNEL_KEYS for channel in duo["channels"])
    assert all(
        set(channel["stats"]) == {"filled_cells", "samples"}
        for channel in duo["channels"]
    )


async def test_trio_payload_keys_are_frozen(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """The three-service card reads the same frozen shape as duo."""
    await _setup_trio_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": ["chargeentry", "directentry", "dischargeentry"],
        }
    )
    trio = (await client.receive_json())["result"]
    assert set(trio) == OVERLAY_TOP_KEYS
    assert all(set(channel) == OVERLAY_CHANNEL_KEYS for channel in trio["channels"])
    assert all(
        set(channel["stats"]) == {"filled_cells", "samples"}
        for channel in trio["channels"]
    )


async def test_card_payload_values_pin_no_value_zero_and_counts(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Values, not only keys: no data stays -1; a measured 0 W stays a value."""
    from custom_components.spot_of_shade.codec import decode

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    client = await hass_ws_client(hass)

    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    empty = (await client.receive_json())["result"]
    assert empty["reference"] == -1
    assert empty["window_reference"] == -1
    assert empty["stats"] == {
        "filled_cells": 0,
        "samples": 0,
        "last_sample": None,
    }
    maxima, counts = decode(empty["values"]["payload"], grid.size)
    assert set(maxima) == {-1}
    assert set(counts) == {0}

    zero_index = grid.cell(180, 30)
    positive_index = grid.cell(120, 20)
    assert zero_index is not None and positive_index is not None
    at = dt_util.utcnow()
    assert runtime.data.add_sample(180, 30, 0, at=at, schedule_save=False)
    assert runtime.data.add_sample(120, 20, 500, at=at, schedule_save=False)

    await client.send_json(
        {"id": 2, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    filled = (await client.receive_json())["result"]
    assert filled["reference"] == 500
    assert filled["window_reference"] == 500
    maxima, counts = decode(filled["values"]["payload"], grid.size)
    assert maxima[zero_index] == 0
    assert counts[zero_index] == 1
    assert maxima[positive_index] == 500
    assert counts[positive_index] == 1
    untouched = grid.cell(0, 30)
    assert untouched is not None
    assert maxima[untouched] == -1
    assert counts[untouched] == 0
    assert filled["stats"]["filled_cells"] == 2
    assert filled["stats"]["samples"] == 2
    assert isinstance(filled["stats"]["last_sample"], str)


async def test_empty_overlay_channels_keep_no_value_references(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Duo channels carry their own -1 references when neither entry has data."""
    from custom_components.spot_of_shade.codec import decode

    first, second = await _setup_duo_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [first.entry_id, second.entry_id],
        }
    )
    result = (await client.receive_json())["result"]
    assert result["reference"] == -1
    assert result["window_reference"] == -1
    cells = result["grid"]["columns"] * result["grid"]["rows"]
    for channel in result["channels"]:
        assert channel["reference"] == -1
        assert channel["window_reference"] == -1
        maxima, counts = decode(channel["values"]["payload"], cells)
        assert set(maxima) == {-1}
        assert set(counts) == {0}
        assert channel["stats"] == {"filled_cells": 0, "samples": 0}


async def test_card_payload_keeps_its_snapshot(
    hass: HomeAssistant, hass_ws_client, monkeypatch
) -> None:
    """A live sample during the worker encoding stays out of the response."""
    import threading

    from custom_components.spot_of_shade import ws
    from custom_components.spot_of_shade.codec import decode

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    started = threading.Event()
    release = threading.Event()
    real_values = ws._card_values

    def blocking_values(*args):
        started.set()
        assert release.wait(5)
        return real_values(*args)

    monkeypatch.setattr(ws, "_card_values", blocking_values)
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
    finally:
        release.set()
    result = (await client.receive_json())["result"]
    maxima, counts = decode(result["values"]["payload"], runtime.data.grid.size)
    index = runtime.data.grid.cell(180, 30)
    assert index is not None
    assert maxima[index] == 111
    assert counts[index] == 1
    assert result["reference"] == 111
    assert result["window_reference"] == 111


async def test_version_and_pixel_version_transitions(hass: HomeAssistant) -> None:
    """Pin the two independent counters and what each of them reacts to."""
    from dataclasses import replace

    from custom_components.spot_of_shade.heatmap import MAX_COUNT
    from custom_components.spot_of_shade.stats import CsvCounts

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    assert (data.version, data.pixel_version) == (0, 0)

    # rejected measurements change nothing
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 95, 500) is False
    assert (data.version, data.pixel_version) == before

    # first value in a cell raises the maximum: both counters move
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 30, 500) is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1

    # same or lower value: the count changes, the picture does not
    for watt in (500, 300):
        before = (data.version, data.pixel_version)
        assert runtime.add_measurement(180, 30, watt) is True
        assert data.version == before[0] + 1
        assert data.pixel_version == before[1]

    # a higher maximum changes the picture again
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 30, 700) is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1

    # a saturated count still accepts and counts the sample logically
    index = data.grid.cell(180, 30)
    assert index is not None
    data.heatmap.counts[index] = MAX_COUNT
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 30, 700) is True
    assert data.heatmap.counts[index] == MAX_COUNT
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1]

    # regridding once moves both counters; the same grid is a no-op
    coarser = replace(data.grid, cell_size=2)
    before = (data.version, data.pixel_version)
    assert data.regrid(coarser) is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1
    before = (data.version, data.pixel_version)
    assert data.regrid(coarser) is False
    assert (data.version, data.pixel_version) == before

    # one finished import forces one pixel refresh even without a new maximum
    before = (data.version, data.pixel_version)
    data.record_import(
        ImportRecord(
            kind="csv", duration=1.0, finished="", csv=CsvCounts(rows_parsed=1)
        )
    )
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1

    # an analysis record alone does not rotate the image
    before = (data.version, data.pixel_version)
    data.record_analysis({"sample_count": 1})
    assert (data.version, data.pixel_version) == before

    # reset moves both once; an already empty reset is a no-op
    before = (data.version, data.pixel_version)
    assert runtime.reset() is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1
    before = (data.version, data.pixel_version)
    assert runtime.reset() is False
    assert (data.version, data.pixel_version) == before


async def test_import_version_transitions(hass: HomeAssistant) -> None:
    """A successful import bumps the picture once; failed and cancelled do not."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    runtime.add_measurement(180, 30, 800, at=dt_util.utcnow())
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)

    lower = directory / "lower-values.csv"
    lower.write_text("180,30,100\n180,30,50\n", encoding="utf-8")
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(lower)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    assert data.heatmap.reference == 800
    assert data.stats.last_import is not None
    assert data.pixel_version == before[1] + 1
    assert data.version == before[0] + 3

    broken = directory / "header-only.csv"
    broken.write_text("azimuth,elevation,watt\n", encoding="utf-8")
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(broken, reset_first=True)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert (data.version, data.pixel_version) == before

    started = threading.Event()
    release = threading.Event()
    original = runtime.sun.at

    def gated(when):
        started.set()
        release.wait(5)
        return original(when)

    runtime.sun.at = gated  # type: ignore[method-assign]
    timed = directory / "cancelled.csv"
    timed.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(timed)
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.005)
    assert started.is_set()
    try:
        await asyncio.wait_for(runtime.imports.async_cancel(), timeout=2)
    finally:
        release.set()
        await asyncio.sleep(0.05)
    assert runtime.progress == {"phase": "cancelled"}
    assert (data.version, data.pixel_version) == before


async def test_live_sample_during_blocked_import_is_not_raised_by_estimate(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A live measurement in an initially empty cell stays protected."""
    import asyncio
    import threading

    from custom_components.spot_of_shade import backfill

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    started = threading.Event()
    release = threading.Event()
    real_planner = backfill.CsvPlanner

    class GatedPlanner(real_planner):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, max_rows=1, **kwargs)
            self.calls = 0

        def next_batch(self):
            self.calls += 1
            if self.calls == 2:
                started.set()
                assert release.wait(5)
            return super().next_batch()

    monkeypatch.setattr(backfill, "CsvPlanner", GatedPlanner)
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "spread-live.csv"
    first = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    second = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    third = datetime(2026, 6, 21, 12, 0, tzinfo=dt_util.UTC)
    source.write_text(
        "\n".join(
            f"{moment.isoformat()},500"
            for moment in (first, second, third)
        )
        + "\n",
        encoding="utf-8",
    )
    await runtime.start_import_csv(source, spread_gaps=True)
    try:
        for _ in range(500):
            if started.is_set():
                break
            await asyncio.sleep(0.005)
        assert started.is_set()
        mid = second + (third - second) / 2
        azimuth, elevation = runtime.sun.at(mid)
        live_cell = grid.cell(azimuth, elevation)
        assert live_cell is not None
        assert runtime.add_measurement(azimuth, elevation, 300, at=mid)
    finally:
        release.set()
    for _ in range(500):
        if not runtime.import_running:
            break
        await asyncio.sleep(0.005)
    await hass.async_block_till_done()
    assert runtime.imports.progress is None
    assert runtime.data.heatmap.maxima[live_cell] == 300
    assert runtime.data.heatmap.counts[live_cell] == 1

    # the rest of the blocked batch's arc was still merged
    arc_moment = second + (third - second) / 4
    arc_azimuth, arc_elevation = runtime.sun.at(arc_moment)
    arc_cell = grid.cell(arc_azimuth, arc_elevation)
    assert arc_cell is not None and arc_cell != live_cell
    assert runtime.data.heatmap.maxima[arc_cell] == 500


async def test_reset_first_lets_spread_fill_cells_filled_before(
    hass: HomeAssistant,
) -> None:
    """Old filled cells must not block estimates after reset_first cleared them."""
    import asyncio

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    first = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    second = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    mid = first + (second - first) / 2
    mid_azimuth, mid_elevation = runtime.sun.at(mid)
    old_cell = grid.cell(mid_azimuth, mid_elevation)
    assert old_cell is not None
    runtime.add_measurement(mid_azimuth, mid_elevation, 900, at=mid)
    assert runtime.data.heatmap.maxima[old_cell] == 900

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "reset-spread.csv"
    source.write_text(
        f"{first.isoformat()},420\n{second.isoformat()},420\n",
        encoding="utf-8",
    )
    await runtime.start_import_csv(source, reset_first=True, spread_gaps=True)
    for _ in range(500):
        if not runtime.import_running:
            break
        await asyncio.sleep(0.005)
    await hass.async_block_till_done()
    assert runtime.data.heatmap.maxima[old_cell] == 420


async def test_partially_merged_failed_import_keeps_sample_bumps_only(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    path = Path(hass.config.path("spot_of_shade", "imports", "partial-failed.csv"))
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
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(path)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert data.heatmap.filled_cells == 1
    assert data.heatmap.reference == 100
    assert data.stats.last_import is None
    assert data.stats.samples == 1
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1


async def test_partially_merged_cancelled_import_keeps_sample_bumps_only(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import backfill

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    started = threading.Event()
    release = threading.Event()
    real_planner = backfill.CsvPlanner

    class GatedPlanner(real_planner):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, max_rows=1, **kwargs)
            self.calls = 0

        def next_batch(self):
            self.calls += 1
            if self.calls == 2:
                started.set()
                assert release.wait(5)
            return super().next_batch()

    monkeypatch.setattr(backfill, "CsvPlanner", GatedPlanner)
    path = Path(hass.config.path("spot_of_shade", "imports", "partial-cancelled.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("180,30,100\n190,20,200\n200,10,300\n", encoding="utf-8")

    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(path)
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.005)
    assert started.is_set()
    try:
        await asyncio.wait_for(runtime.imports.async_cancel(), timeout=2)
    finally:
        release.set()
        await asyncio.sleep(0.05)

    assert runtime.progress == {"phase": "cancelled"}
    assert data.heatmap.filled_cells == 1
    assert data.heatmap.reference == 100
    assert data.stats.last_import is None
    assert data.stats.samples == 1
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1
