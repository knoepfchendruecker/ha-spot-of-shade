"""Merge-policy tests for the Home Assistant free import core.

The inline fallback plan builders reach the backfill pipeline, which imports
Home Assistant; the harness-only file keeps those tests working.  A small
HA-free contract test lives in test_merge_core.py.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from spot_of_shade.heatmap import Grid
from spot_of_shade.merge import Ingest


def test_classify_measurement() -> None:
    ingest = Ingest(
        grid=Grid(),
        sun=lambda _moment: (180.0, 30.0),
        add=lambda *args, **kwargs: True,
    )
    assert ingest.classify(180, 30, 100) == "ok"
    assert ingest.classify(180, -20, 100) == "outside"

    limited = Ingest(
        grid=Grid(),
        sun=lambda _moment: (180.0, 30.0),
        add=lambda *args, **kwargs: True,
        max_power=500,
    )
    assert limited.classify(180, 30, 600) == "limit"


def test_hours_are_spread_along_the_arc() -> None:
    from spot_of_shade.sunpos import SunPositioner

    added: list[tuple[float, float, float]] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append((azimuth, elevation, watt))
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = Ingest(grid=Grid(), sun=sun.at, add=add)

    hour = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    written, verdict, skipped = ingest.merge_hour(hour, 500.0, spread=True)
    single, single_verdict, single_skipped = ingest.merge_hour(
        hour + timedelta(hours=1), 500.0, spread=False
    )

    assert single == 1
    assert verdict == "ok"
    assert single_verdict == "ok"
    assert single_skipped == 0
    assert skipped == 0
    assert written > 5  # the arc of one hour covers several 1° cells
    assert all(watt == 500.0 for _, _, watt in added)


def test_a_moment_can_fill_the_arc_up_to_the_next_sample() -> None:
    from spot_of_shade.sunpos import SunPositioner

    added: list[tuple[float, float, object]] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append((azimuth, elevation, at))
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = Ingest(grid=Grid(), sun=sun.at, add=add)

    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    dot, dot_arc, _ = ingest.merge_span(start, None, 500.0)
    written, arc, verdict = ingest.merge_span(
        start, start + timedelta(hours=1), 500.0
    )
    assert dot == 1 and dot_arc == 0  # no next sample, no arc
    assert verdict == "ok"
    assert arc > 5  # an hour is about 15 degrees of azimuth
    assert written == arc + 1  # the sample itself plus the arc
    assert len(added) == dot + written

    # the cap: a day-long gap must not paint a day
    capped, capped_arc, _ = ingest.merge_span(
        start, start + timedelta(days=1), 500.0
    )
    assert (capped, capped_arc) == (written, arc)


def test_the_filled_arc_stops_at_the_horizon() -> None:
    """A value spread into the twilight would stay there forever."""
    from spot_of_shade.sunpos import SunPositioner

    added: list[tuple[float, float, object]] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append((azimuth, elevation, at))
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = Ingest(grid=Grid(), sun=sun.at, add=add)

    # sunset at this latitude and date is around 19:25 UTC
    start = datetime(2026, 6, 21, 19, 0, tzinfo=UTC)
    written, _arc, _ = ingest.merge_span(start, start + timedelta(hours=1), 500.0)
    assert written > 1
    arc = added[1:]  # the sample itself is where the sun was
    assert all(elevation >= 0 for _, elevation, _ in arc)
    assert max(at for _, _, at in arc) < start + timedelta(hours=1)


def test_an_estimate_fills_only_empty_cells() -> None:
    """The owner's measurement: a coarse hourly value must not raise a fine one.

    A CSV import at a 1 degree grid produced a smooth gradient, and a later import
    of hourly statistics made it look stepped.  The statistics were not lowering
    anything - maxima win - they were raising cells a finer measurement had set.
    """
    from spot_of_shade.heatmap import Heatmap
    from spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    heatmap = Heatmap.empty(grid)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    hour = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    measured = sun.at(hour + timedelta(minutes=20))
    cell = grid.cell(*measured)
    heatmap.add(*measured, 100)

    filled = Ingest(
        grid=grid,
        sun=sun.at,
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    written, verdict, _skipped = filled.merge_hour(hour, 500.0, spread=True)
    assert verdict == "ok"
    assert written > 1  # the rest of the arc is still filled
    assert heatmap.maxima[cell] == 100  # the measured cell kept its value
    assert heatmap.counts[cell] == 1  # and was not counted as another sample

    blind = Ingest(grid=grid, sun=sun.at, add=add)
    blind.merge_hour(hour, 500.0, spread=True)
    assert heatmap.maxima[cell] == 500  # without the guard the estimate raises it


def test_a_spread_arc_leaves_occupied_cells_alone() -> None:
    """The same for the CSV arc: a timestamp value fills gaps, not measurements."""
    from spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    end = start + timedelta(hours=1)
    taken = grid.cell(*sun.at(start + timedelta(minutes=30)))
    added: list[int | None] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append(grid.cell(azimuth, elevation))
        return True

    ingest = Ingest(
        grid=grid,
        sun=sun.at,
        add=add,
        filled=lambda index: index == taken,
    )
    written, arc, verdict = ingest.merge_span(start, end, 500.0)
    assert verdict == "ok"
    assert taken not in added  # the occupied cell was skipped
    assert arc == written - 1  # the sample itself is still written
    assert arc > 5


def test_a_higher_spread_estimate_replaces_an_earlier_one_but_not_a_measurement(
) -> None:
    """Spread estimates compete by maximum; a pre-existing cell stays protected."""
    from spot_of_shade.heatmap import Heatmap

    grid = Grid(
        azimuth_min=0,
        azimuth_span=360,
        elevation_min=0,
        elevation_max=90,
        cell_size=1,
    )
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    measured_azimuth, measured_elevation = sun(start + timedelta(minutes=6))
    measured = grid.cell(measured_azimuth, measured_elevation)
    assert measured is not None
    heatmap.add(measured_azimuth, measured_elevation, 100)

    ingest = Ingest(
        grid=grid,
        sun=sun,
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    ingest.merge_span(start, start + timedelta(minutes=10), 10.0)
    ingest.merge_span(start, start + timedelta(minutes=10), 500.0)

    arc = {
        grid.cell(*sun(start + timedelta(minutes=minute)))
        for minute in range(11)
    } - {None}
    for cell in arc:
        if cell == measured:
            assert heatmap.maxima[cell] == 100
            assert heatmap.counts[cell] == 1
        else:
            assert heatmap.maxima[cell] == 500


def test_a_zero_watt_sample_does_not_spread_into_empty_cells() -> None:
    """A measured 0 W stays a dot; spreading it would invent dark cells."""
    grid = Grid()
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    added: list[float] = []

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    ingest = Ingest(
        grid=grid,
        sun=sun,
        add=lambda azimuth, elevation, watt, **kwargs: added.append(watt)
        or True,
    )
    written, arc, verdict = ingest.merge_span(
        start, start + timedelta(minutes=10), 0.0
    )
    assert (written, arc, verdict) == (1, 0, "ok")
    assert added == [0.0]


def test_a_direct_zero_sample_does_not_block_a_later_spread_in_the_import() -> None:
    """A direct 0 W dot inside an empty map may still be raised by later data."""
    from spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=10)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = Ingest(
        grid=grid,
        sun=sun,
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    measured_at = start + timedelta(minutes=5)
    measured = grid.cell(*sun(measured_at))
    assert measured is not None
    ingest.merge_span(measured_at, None, 0.0)
    assert heatmap.maxima[measured] == 0
    assert heatmap.counts[measured] == 1
    ingest.merge_span(start, end, 500.0)
    assert heatmap.maxima[measured] == 500
    assert heatmap.counts[measured] == 2


@pytest.mark.parametrize("spread", [True, False])
def test_hourly_estimates_compete_by_max_in_one_import(spread: bool) -> None:
    """An earlier hour must not freeze a cell against a higher later hour."""
    from spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = Ingest(
        grid=grid,
        sun=lambda _moment: (180.0, 30.0),
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    cell = grid.cell(180.0, 30.0)
    assert cell is not None
    assert ingest.merge_hour(hour, 100.0, spread=spread) == (1, "ok", 0)
    assert ingest.merge_hour(hour, 300.0, spread=spread) == (1, "ok", 0)
    assert heatmap.maxima[cell] == 300
    assert heatmap.counts[cell] == 2
    assert ingest.merge_hour(hour, 200.0, spread=spread) == (0, "ok", 1)
    assert heatmap.maxima[cell] == 300
    assert heatmap.counts[cell] == 2


def test_raw_measurements_are_protected_from_hourly_estimates() -> None:
    """A direct recorder value stays protected even after an estimate existed."""
    from spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = Ingest(
        grid=grid,
        sun=lambda _moment: (180.0, 30.0),
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    cell = grid.cell(180.0, 30.0)
    assert cell is not None
    assert ingest.merge_hour(hour, 100.0, spread=True) == (1, "ok", 0)
    assert ingest.merge_raw_measurement(180.0, 30.0, 200.0)
    assert heatmap.maxima[cell] == 200
    assert ingest.merge_hour(hour, 500.0, spread=True) == (0, "ok", 1)
    assert heatmap.maxima[cell] == 200
    assert heatmap.counts[cell] == 2


def test_a_ten_minute_gap_covers_every_cell_at_the_summer_noon() -> None:
    """Two-minute samples skip cells near the zenith on a one-degree grid."""
    from spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    start = datetime(2026, 6, 21, 11, 0, tzinfo=UTC)
    end = start + timedelta(minutes=10)
    added: set[int] = set()

    def add(azimuth, elevation, watt, *, at=None):
        index = grid.cell(azimuth, elevation)
        if index is not None:
            added.add(index)
        return True

    ingest = Ingest(grid=grid, sun=sun.at, add=add)
    ingest.merge_span(start, end, 600.0)

    expected: set[int] = set()
    moment = start
    while moment < end:
        azimuth, elevation = sun.at(moment)
        if elevation >= 0:
            index = grid.cell(azimuth, elevation)
            if index is not None:
                expected.add(index)
        moment += timedelta(seconds=1)
    assert added == expected


def test_a_measurement_inside_a_spread_arc_competes_within_the_import() -> None:
    """Direct samples and spreads of one import compete by maximum."""
    from spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=10)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = Ingest(
        grid=grid,
        sun=sun,
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    ingest.merge_span(start, end, 100.0)
    measured_at = start + timedelta(minutes=5)
    measured_azimuth, measured_elevation = sun(measured_at)
    measured = grid.cell(measured_azimuth, measured_elevation)
    assert measured is not None
    ingest.merge_span(measured_at, None, 300.0)
    assert heatmap.maxima[measured] == 300
    assert heatmap.counts[measured] == 2
    ingest.merge_span(start, end, 500.0)
    assert heatmap.maxima[measured] == 500
    assert heatmap.counts[measured] == 3


def test_a_direct_low_sample_does_not_block_a_later_spread_in_the_import() -> None:
    """The reported 190/53 case: a low direct sample must not freeze the cell."""
    from spot_of_shade.heatmap import Heatmap
    from spot_of_shade.sunpos import SunPositioner

    grid = Grid(azimuth_min=0, azimuth_span=360, elevation_min=-10)
    heatmap = Heatmap.empty(grid)
    sun = SunPositioner(49.0238907357441, 8.390753040293932, 40)
    target = grid.cell(190, 53)
    assert target is not None

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = Ingest(
        grid=grid,
        sun=sun.at,
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    # 2026-04-21 local 13:41 and 13:51 (+02): 36 W spread reaches 190/53,
    # then the direct 41 W sample lands in it.
    ingest.merge_span(
        datetime(2026, 4, 21, 11, 41, tzinfo=UTC),
        datetime(2026, 4, 21, 11, 51, tzinfo=UTC),
        36.0,
    )
    ingest.merge_span(
        datetime(2026, 4, 21, 11, 51, tzinfo=UTC),
        datetime(2026, 4, 21, 12, 1, tzinfo=UTC),
        41.0,
    )
    assert heatmap.maxima[target] == 41
    # The next days spread 695 W and 713 W across the same cell.
    ingest.merge_span(
        datetime(2026, 4, 22, 11, 42, tzinfo=UTC),
        datetime(2026, 4, 22, 11, 52, tzinfo=UTC),
        695.0,
    )
    ingest.merge_span(
        datetime(2026, 4, 23, 11, 43, tzinfo=UTC),
        datetime(2026, 4, 23, 11, 53, tzinfo=UTC),
        713.0,
    )
    assert heatmap.maxima[target] == 713
    assert heatmap.counts[target] == 4


def test_an_hourly_arc_covers_every_cell_at_the_summer_noon() -> None:
    """The hourly spread must not skip cells on a one-degree grid either."""
    from spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    hour = datetime(2026, 6, 21, 11, 0, tzinfo=UTC)
    added: set[int] = set()

    def add(azimuth, elevation, watt, *, at=None):
        index = grid.cell(azimuth, elevation)
        if index is not None:
            added.add(index)
        return True

    ingest = Ingest(grid=grid, sun=sun.at, add=add)
    written, verdict, _skipped = ingest.merge_hour(hour, 600.0, spread=True)
    assert verdict == "ok"
    assert written == len(added)

    expected: set[int] = set()
    moment = hour
    while moment < hour + timedelta(hours=1):
        azimuth, elevation = sun.at(moment)
        if elevation >= 0:
            index = grid.cell(azimuth, elevation)
            if index is not None:
                expected.add(index)
        moment += timedelta(seconds=1)
    assert added == expected


def test_a_row_that_only_reaches_occupied_cells_is_not_outside() -> None:
    """The anchor's own verdict must not label the whole row outside.

    A timestamped row whose sample sits above the grid can still have an arc that
    reaches it; with every arc cell occupied nothing is written, and that is not
    the same as "the sun was outside".
    """
    grid = Grid()
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)

    def sun(moment):
        # the sample itself is above the grid (a bad clock), the arc is not
        return (180.0, 30.0) if moment > start else (180.0, 95.0)

    ingest = Ingest(
        grid=grid,
        sun=sun,
        add=lambda *args, **kwargs: True,
        filled=lambda _cell: True,
    )
    written, arc, verdict = ingest.merge_span(
        start, start + timedelta(hours=1), 500.0
    )
    assert (written, arc) == (0, 0)  # every arc cell is occupied
    assert verdict == "ok"  # but the row does reach the grid


def test_an_out_of_order_moment_gets_no_arc() -> None:
    """Timestamps that do not ascend cannot bound an arc."""
    from spot_of_shade.sunpos import SunPositioner

    added: list[float] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append(watt)
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = Ingest(grid=Grid(), sun=sun.at, add=add)

    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    assert ingest.merge_span(start, start, 500.0)[:2] == (1, 0)
    assert ingest.merge_span(start, start - timedelta(hours=1), 500.0)[:2] == (1, 0)
    assert len(added) == 2


def test_fill_only_off_writes_every_contact_without_skips() -> None:
    """With the guard off a pre-existing cell is raised and counted again."""
    from spot_of_shade.heatmap import Heatmap

    grid = Grid(
        azimuth_min=0,
        azimuth_span=360,
        elevation_min=0,
        elevation_max=90,
        cell_size=1,
    )
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=10)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    target = grid.cell(*sun(start + timedelta(minutes=5)))
    assert target is not None
    heatmap.maxima[target] = 100
    heatmap.counts[target] = 1
    ingest = Ingest(
        grid=grid, sun=sun, add=add, estimate_add=add, filled=None
    )
    written, arc, verdict = ingest.merge_span(start, end, 500.0)
    assert verdict == "ok"
    assert written > 1
    assert arc == written - 1
    assert heatmap.maxima[target] == 500
    assert heatmap.counts[target] == 2


def test_live_write_into_an_import_owned_cell_is_not_protected() -> None:
    """Characterize the current competition once the import owns a cell.

    The import wrote a 100 W estimate into an empty cell (owned).  A live
    measurement of 500 W reaches that cell before the next batch; the import's
    later 700 W estimate still writes because the cell is its own, not a
    pre-existing measurement.  A future merge-policy refactor must keep or
    deliberately change this, not drift silently.
    """
    from spot_of_shade.heatmap import Heatmap

    grid = Grid(
        azimuth_min=0,
        azimuth_span=360,
        elevation_min=0,
        elevation_max=90,
        cell_size=1,
    )
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=10)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = Ingest(
        grid=grid,
        sun=sun,
        add=add,
        estimate_add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    mid = start + timedelta(minutes=5)
    target = grid.cell(*sun(mid))
    assert target is not None
    ingest.merge_span(start, end, 100.0)
    assert heatmap.maxima[target] == 100
    assert heatmap.counts[target] == 1

    assert heatmap.add(*sun(mid), 500.0)
    assert heatmap.maxima[target] == 500
    assert heatmap.counts[target] == 2

    ingest.merge_span(start, end, 700.0)
    assert heatmap.maxima[target] == 700
    assert heatmap.counts[target] == 3
