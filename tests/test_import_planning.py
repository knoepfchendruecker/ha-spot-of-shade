"""Import planning tests that need the Home Assistant harness."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from homeassistant.util import dt as dt_util

from custom_components.spot_of_shade import backfill, planning
from custom_components.spot_of_shade.heatmap import Grid


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield


def test_csv_planner_keeps_the_lookahead_across_batch_boundaries() -> None:
    """A pending row binds to the next row's time even across executor batches."""
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    lines = [
        f"{(start + timedelta(minutes=10 * step)).isoformat()},{100 + step}"
        for step in range(5)
    ]

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    planner = backfill.CsvPlanner(
        "\n".join(lines) + "\n",
        Grid(),
        sun,
        spread_gaps=True,
        max_rows=2,
    )
    batches = []
    while True:
        batch = planner.next_batch()
        batches.append(batch)
        if batch.exhausted:
            break

    assert [len(batch.ops) for batch in batches] == [2, 2, 1]
    ops = [op for batch in batches for op in batch.ops]
    expected = [start + timedelta(minutes=10 * step) for step in range(5)]
    assert [op.row.at for op in ops] == expected
    assert [op.until for op in ops[:-1]] == expected[1:]
    assert ops[-1].until is None
    assert all(op.plan is not None for op in ops)


def test_stats_planning_skips_hours_with_raw_data() -> None:
    """A bucket the merge skips must not pay for an arc walk in the worker."""
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    calls: list[datetime] = []

    def sun(moment):
        calls.append(moment)
        return (180.0, 30.0)

    rows = [{"start": hour, "end": hour + timedelta(hours=1), "max": 100}]
    plans, index = backfill._plan_stats_batch(
        rows, 0, Grid(), sun, 1.0, True, frozenset({hour})
    )
    assert plans == []
    assert index == 1
    assert calls == []


def test_a_hour_plan_of_the_other_mode_is_rebuilt() -> None:
    """A mistyped plan must not silently turn a spread merge into a no-op."""
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    added: list[float] = []

    def sun(_moment):
        return (180.0, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        added.append(watt)
        return True

    ingest = backfill.Ingest(grid=Grid(), sun=sun, add=add)
    wrong = planning.plan_hour(Grid(), sun, hour, spread=False)
    assert ingest.merge_hour(hour, 500.0, spread=True, plan=wrong) == (1, "ok", 0)
    assert added == [500.0]
