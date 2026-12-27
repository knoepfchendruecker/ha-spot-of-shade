"""Home Assistant free contract tests for merge.py."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from spot_of_shade.heatmap import Grid, Heatmap
from spot_of_shade.merge import Ingest, classify_measurement


def _ingest(heatmap):
    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    return Ingest(
        grid=heatmap.grid,
        sun=lambda _moment: (180.0, 30.0),
        add=add,
        estimate_add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )


def test_classify_measurement_is_home_assistant_free() -> None:
    grid = Grid()
    assert classify_measurement(grid, 0, 180.0, 30.0, 100.0) == "ok"
    assert classify_measurement(grid, 0, 180.0, 95.0, 100.0) == "outside"
    assert classify_measurement(grid, 500, 180.0, 30.0, 600.0) == "limit"


def test_merge_span_with_a_precomputed_plan_runs_without_backfill() -> None:
    heatmap = Heatmap.empty(Grid())
    ingest = _ingest(heatmap)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    plan = SimpleNamespace(
        azimuth=180.0,
        elevation=30.0,
        cells=((start + timedelta(minutes=5), 181.0, 30.0),),
    )
    written, arc, verdict = ingest.merge_span(
        start, start + timedelta(minutes=10), 100.0, plan=plan
    )
    assert (written, arc, verdict) == (2, 1, "ok")


def test_merge_hour_with_a_precomputed_plan_runs_without_backfill() -> None:
    heatmap = Heatmap.empty(Grid())
    ingest = _ingest(heatmap)
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    single = SimpleNamespace(midpoint=(180.0, 30.0), cells=())
    assert ingest.merge_hour(hour, 100.0, spread=False, plan=single) == (1, "ok", 0)
    cell = heatmap.grid.cell(180.0, 30.0)
    assert cell is not None
    assert heatmap.maxima[cell] == 100
    assert heatmap.counts[cell] == 1
    assert ingest.merge_csv_sample(180.0, 30.0, 500.0, at=hour) is True
    assert heatmap.maxima[cell] == 500
    assert heatmap.counts[cell] == 2
