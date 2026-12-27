"""Focused tests for the behaviour added after the first review round.

Covers the power-sensor filter, the scale recommendation with its labels, the
placeholder contract of every flow step, the hourly spreading of statistics,
the CSV download view and the notification language.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import EntitySelector
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)

from custom_components.spot_of_shade import backfill, font, messages
from custom_components.spot_of_shade.config_flow import (
    _cell_options,
    _format_memory,
    _retention_placeholders,
    recommended_scale,
)
from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_ELEVATION_MIN,
    CONF_IMAGE_SCALE,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    DEFAULT_ELEVATION_MIN,
    DOMAIN,
)
from custom_components.spot_of_shade.heatmap import Grid
from custom_components.spot_of_shade.png import image_size

ENTRY_DATA = {
    CONF_NAME: "Ost",
    CONF_POWER_SENSOR: "sensor.pv",
    CONF_MAX_POWER: 0,
    CONF_AZIMUTH_MIN: 0,
    CONF_AZIMUTH_MAX: 360,
    CONF_ELEVATION_MIN: -5,
    CONF_CELL_SIZE: 1,
    CONF_IMAGE_SCALE: 1,
    CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32},
}
BERLIN = {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}}

PLACEHOLDER_PATTERNS = (
    re.compile(r"^[a-z_]+\.[a-z0-9_]+$"),  # entity id
    re.compile(r"^-?\d+([.,]\d+)?$"),  # plain number
    re.compile(r"^-?\d+([.,]\d+)?°$"),  # degrees
    re.compile(r"^\d+×\d+$"),  # pixel size
    re.compile(r"^\d{4}-\d{2}-\d{2}$"),  # ISO date
    re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:+.]+$"),  # ISO datetime
    re.compile(r"^-$"),  # unknown
    # download link: absolute in the dialog, relative without a known url
    re.compile(r"^\[[^\]]+\]\((https?://[^)\s]+)?/api/[^)]+\)$"),
    re.compile(r"^-?\d+\.\d+$"),  # coordinate
    # the compass letters the instance renders: the German or the English table
    re.compile(r"^(?:N, NO, O, SO, S, SW, W, NW|N, NE, E, SE, S, SW, W, NW)$"),
)


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    yield


async def _setup_entry(
    hass: HomeAssistant, data: dict | None = None
) -> MockConfigEntry:
    assert await async_setup_component(hass, "persistent_notification", {})
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    entry = MockConfigEntry(
        domain=DOMAIN, data=data or ENTRY_DATA, title="Ost", entry_id="testentry"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _assert_data_only(placeholders: dict[str, object], step: str) -> None:
    for key, value in placeholders.items():
        text = str(value)
        assert any(
            pattern.match(text) for pattern in PLACEHOLDER_PATTERNS
        ), f"{step}: placeholder {key}={text!r} looks like prose"


async def test_power_sensor_filter_is_configured(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    selector = next(
        value
        for value in result["data_schema"].schema.values()
        if isinstance(value, EntitySelector)
    )
    filters = selector.config["filter"]
    assert any(item.get("device_class") == ["power"] for item in filters)
    assert any(item.get("unit_of_measurement") == ["W", "kW"] for item in filters)


def test_recommended_scale() -> None:
    # the longer side aims at 720 px, whatever the bin: no size inversion
    assert recommended_scale(120, 32) == 6
    assert recommended_scale(360, 96) == 2
    assert recommended_scale(72, 20) == 10
    assert recommended_scale(20, 5) == 20  # clamped
    assert recommended_scale(360, 181) == 2
    # a narrow arc reaches the cap before the target
    assert recommended_scale(24, 19) == 20
    # exact halves round up, not to even (720 / 160 = 4.5 -> 5)
    assert recommended_scale(160, 32) == 5


def test_every_bin_renders_about_the_same_width() -> None:
    """A coarser bin must not render smaller - that would invite finer bins."""
    widths = []
    for cell_size in range(1, 6):
        grid = Grid.from_bounds(
            azimuth_min=0,
            azimuth_max=350,
            elevation_min=-5,
            cell_size=cell_size,
        )
        factor = recommended_scale(grid.columns, grid.rows)
        widths.append(image_size(grid.columns, grid.rows, factor)[0])
    assert all(700 <= width <= 730 for width in widths)
    assert max(widths) - min(widths) <= 10


def test_selector_labels_carry_size_and_memory() -> None:
    """The label shows what the choice will really produce, factor included."""
    grid = Grid.from_bounds(
        azimuth_min=0,
        azimuth_max=360,
        elevation_min=DEFAULT_ELEVATION_MIN,
        cell_size=1,
    )
    bins = {option["value"]: option["label"] for option in _cell_options(grid)}
    # 360 columns need a factor of 2 to reach the target side
    assert bins["1"] == "1° – 726×380 px · 5 MB"
    # 120 columns need 6 - the factor is not the user's choice any more
    assert bins["3"] == "3° – 726×398 px · 527 KB"
    # labels change the line below the picture, and the label says so
    none = {option["value"]: option["label"] for option in _cell_options(grid, "none")}
    assert none["1"] == "1° – 726×368 px · 5 MB"
    # the label no longer depends on a decimal separator
    assert bins["5"] == "5° – 726×416 px · 192 KB"
    assert _format_memory(0.9996) == "1 MB"
    assert _format_memory(0.527) == "527 KB"


def test_retention_placeholders(monkeypatch) -> None:
    from custom_components.spot_of_shade import config_flow

    fixed = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(config_flow.dt_util, "now", lambda: fixed)
    monkeypatch.setattr(config_flow, "purge_keep_days", lambda _hass: 10)
    placeholders = _retention_placeholders(None)
    assert placeholders["retention_days"] == "10"
    assert placeholders["retention_date"] == "2026-12-09"

    monkeypatch.setattr(config_flow, "purge_keep_days", lambda _hass: None)
    unknown = _retention_placeholders(None)
    assert unknown["retention_days"] == "-"
    assert unknown["retention_date"] == "-"


def test_last_import_timestamp_is_local() -> None:
    from zoneinfo import ZoneInfo

    from custom_components.spot_of_shade import config_flow

    previous = dt_util.DEFAULT_TIME_ZONE
    dt_util.set_default_time_zone(ZoneInfo("Europe/Berlin"))
    try:
        finished = "2026-12-19T09:52:06.822951+00:00"
        assert config_flow._format_finished(finished) == "2026-12-19, 10:52"
        assert config_flow._format_finished(None) == "-"
        assert config_flow._format_finished("not a timestamp") == "-"
    finally:
        dt_util.set_default_time_zone(previous)


def test_classify_measurement() -> None:
    ingest = backfill.Ingest(
        grid=Grid(),
        sun=lambda _moment: (180.0, 30.0),
        add=lambda *args, **kwargs: True,
    )
    assert ingest.classify(180, 30, 100) == "ok"
    assert ingest.classify(180, -20, 100) == "outside"

    limited = backfill.Ingest(
        grid=Grid(),
        sun=lambda _moment: (180.0, 30.0),
        add=lambda *args, **kwargs: True,
        max_power=500,
    )
    assert limited.classify(180, 30, 600) == "limit"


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
    wrong = backfill._plan_hour(Grid(), sun, hour, spread=False)
    assert ingest.merge_hour(hour, 500.0, spread=True, plan=wrong) == (1, "ok", 0)
    assert added == [500.0]


def test_hours_are_spread_along_the_arc() -> None:
    from custom_components.spot_of_shade.sunpos import SunPositioner

    added: list[tuple[float, float, float]] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append((azimuth, elevation, watt))
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = backfill.Ingest(grid=Grid(), sun=sun.at, add=add)

    hour = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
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
    from custom_components.spot_of_shade.sunpos import SunPositioner

    added: list[tuple[float, float, object]] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append((azimuth, elevation, at))
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = backfill.Ingest(grid=Grid(), sun=sun.at, add=add)

    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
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
    from custom_components.spot_of_shade.sunpos import SunPositioner

    added: list[tuple[float, float, object]] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append((azimuth, elevation, at))
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = backfill.Ingest(grid=Grid(), sun=sun.at, add=add)

    # sunset at this latitude and date is around 19:25 UTC
    start = datetime(2026, 6, 21, 19, 0, tzinfo=dt_util.UTC)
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
    from custom_components.spot_of_shade.heatmap import Heatmap
    from custom_components.spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    heatmap = Heatmap.empty(grid)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    hour = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    measured = sun.at(hour + timedelta(minutes=20))
    cell = grid.cell(*measured)
    heatmap.add(*measured, 100)

    filled = backfill.Ingest(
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

    blind = backfill.Ingest(grid=grid, sun=sun.at, add=add)
    blind.merge_hour(hour, 500.0, spread=True)
    assert heatmap.maxima[cell] == 500  # without the guard the estimate raises it


def test_a_spread_arc_leaves_occupied_cells_alone() -> None:
    """The same for the CSV arc: a timestamp value fills gaps, not measurements."""
    from custom_components.spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    end = start + timedelta(hours=1)
    taken = grid.cell(*sun.at(start + timedelta(minutes=30)))
    added: list[int | None] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append(grid.cell(azimuth, elevation))
        return True

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.heatmap import Heatmap

    grid = Grid(
        azimuth_min=0,
        azimuth_span=360,
        elevation_min=0,
        elevation_max=90,
        cell_size=1,
    )
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    measured_azimuth, measured_elevation = sun(start + timedelta(minutes=6))
    measured = grid.cell(measured_azimuth, measured_elevation)
    assert measured is not None
    heatmap.add(measured_azimuth, measured_elevation, 100)

    ingest = backfill.Ingest(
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
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    added: list[float] = []

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    end = start + timedelta(minutes=10)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    hour = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    start = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    end = start + timedelta(minutes=10)
    added: set[int] = set()

    def add(azimuth, elevation, watt, *, at=None):
        index = grid.cell(azimuth, elevation)
        if index is not None:
            added.add(index)
        return True

    ingest = backfill.Ingest(grid=grid, sun=sun.at, add=add)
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
    from custom_components.spot_of_shade.heatmap import Heatmap

    grid = Grid()
    heatmap = Heatmap.empty(grid)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    end = start + timedelta(minutes=10)

    def sun(moment):
        minutes = (moment - start).total_seconds() / 60
        return (180.0 + minutes / 2, 30.0)

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.heatmap import Heatmap
    from custom_components.spot_of_shade.sunpos import SunPositioner

    grid = Grid(azimuth_min=0, azimuth_span=360, elevation_min=-10)
    heatmap = Heatmap.empty(grid)
    sun = SunPositioner(49.0238907357441, 8.390753040293932, 40)
    target = grid.cell(190, 53)
    assert target is not None

    def add(azimuth, elevation, watt, *, at=None):
        return heatmap.add(azimuth, elevation, watt)

    ingest = backfill.Ingest(
        grid=grid,
        sun=sun.at,
        add=add,
        filled=lambda index: bool(heatmap.counts[index]),
    )
    # 2026-04-21 local 13:41 and 13:51 (+02): 36 W spread reaches 190/53,
    # then the direct 41 W sample lands in it.
    ingest.merge_span(
        datetime(2026, 4, 21, 11, 41, tzinfo=dt_util.UTC),
        datetime(2026, 4, 21, 11, 51, tzinfo=dt_util.UTC),
        36.0,
    )
    ingest.merge_span(
        datetime(2026, 4, 21, 11, 51, tzinfo=dt_util.UTC),
        datetime(2026, 4, 21, 12, 1, tzinfo=dt_util.UTC),
        41.0,
    )
    assert heatmap.maxima[target] == 41
    # The next days spread 695 W and 713 W across the same cell.
    ingest.merge_span(
        datetime(2026, 4, 22, 11, 42, tzinfo=dt_util.UTC),
        datetime(2026, 4, 22, 11, 52, tzinfo=dt_util.UTC),
        695.0,
    )
    ingest.merge_span(
        datetime(2026, 4, 23, 11, 43, tzinfo=dt_util.UTC),
        datetime(2026, 4, 23, 11, 53, tzinfo=dt_util.UTC),
        713.0,
    )
    assert heatmap.maxima[target] == 713
    assert heatmap.counts[target] == 4


def test_an_hourly_arc_covers_every_cell_at_the_summer_noon() -> None:
    """The hourly spread must not skip cells on a one-degree grid either."""
    from custom_components.spot_of_shade.sunpos import SunPositioner

    sun = SunPositioner(52.46, 13.32, 40)
    grid = Grid()
    hour = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    added: set[int] = set()

    def add(azimuth, elevation, watt, *, at=None):
        index = grid.cell(azimuth, elevation)
        if index is not None:
            added.add(index)
        return True

    ingest = backfill.Ingest(grid=grid, sun=sun.at, add=add)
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
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)

    def sun(moment):
        # the sample itself is above the grid (a bad clock), the arc is not
        return (180.0, 30.0) if moment > start else (180.0, 95.0)

    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.sunpos import SunPositioner

    added: list[float] = []

    def add(azimuth, elevation, watt, *, at=None):
        added.append(watt)
        return True

    sun = SunPositioner(52.46, 13.32, 40)
    ingest = backfill.Ingest(grid=Grid(), sun=sun.at, add=add)

    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    assert ingest.merge_span(start, start, 500.0)[:2] == (1, 0)
    assert ingest.merge_span(start, start - timedelta(hours=1), 500.0)[:2] == (1, 0)
    assert len(added) == 2


async def test_flow_placeholders_carry_data_only(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    _assert_data_only(
        result.get("description_placeholders") or {}, result["step_id"]
    )  # no placeholders on the first form

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    _assert_data_only(result["description_placeholders"], result["step_id"])

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "image"
    _assert_data_only(result["description_placeholders"] or {}, result["step_id"])

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "resolution"
    _assert_data_only(result["description_placeholders"], result["step_id"])

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "3"}
    )
    assert result["step_id"] == "history"
    _assert_data_only(result["description_placeholders"], result["step_id"])

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )
    assert result["type"] == "create_entry"
    assert result["data"][CONF_CELL_SIZE] == 3
    # the factor follows from the grid: 120 columns at 3 degrees
    assert result["data"][CONF_IMAGE_SCALE] == 6


async def test_image_step_shows_the_letters_the_instance_renders(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "image"
    assert result["description_placeholders"]["bearings"] == ", ".join(
        font.bearings(hass.config.language)
    )


async def test_resolution_defaults_follow_the_recommendation(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    # the picture step: keep the defaults
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )

    # 1° grid without recorder data, factor 2 for a 360 column image
    assert result["data"][CONF_CELL_SIZE] == 1
    assert result["data"][CONF_IMAGE_SCALE] == 2


async def test_csv_download_view(hass: HomeAssistant, hass_client) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()

    filename, url = await runtime.async_export_csv()
    assert filename == "ost-heatmap.csv"
    assert "/" not in filename

    client = await hass_client()
    response = await client.get(url)
    assert response.status == 200
    assert "text/csv" in response.headers["Content-Type"]
    assert "attachment" in response.headers["Content-Disposition"]
    body = await response.text()
    assert body.splitlines()[0] == "azimuth,elevation,watt,count"

    denied = await client.get(url.replace("token=", "token=wrong"))
    assert denied.status == 401


async def test_notifications_follow_the_instance_language(
    hass: HomeAssistant,
) -> None:
    hass.config.language = "de"
    german = await messages.message(
        hass,
        "import_finished_csv",
        name="BKW",
        csv_rows=1000,
        csv_derived=20,
        csv_cells=800,
        csv_spread=50,
        csv_outside=200,
        csv_limit=0,
        csv_unusable=0,
        duration=3,
    )
    assert "Zeilen gelesen" in german
    assert "1000" in german

    hass.config.language = "en"
    english = await messages.message(
        hass,
        "import_finished_csv",
        name="BKW",
        csv_rows=1000,
        csv_derived=20,
        csv_cells=800,
        csv_spread=50,
        csv_outside=200,
        csv_limit=0,
        csv_unusable=0,
        duration=3,
    )
    assert "rows read" in english
    assert (
        await messages.title(hass, "import_finished_csv", name="Charge")
        == "Spot of Shade CSV import finished for Charge"
    )



def test_notification_and_exception_placeholders_match_across_languages() -> None:
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    files = ["strings.json", "translations/en.json", "translations/de.json"]
    loaded = {
        name: json.loads((base / name).read_text(encoding="utf-8")) for name in files
    }

    def fields(text: str) -> set[str]:
        return {
            name
            for _, name, _, _ in __import__("string").Formatter().parse(text)
            if name is not None
        }

    for section in ("notifications", "exceptions"):
        keys = set(loaded["strings.json"][section])
        for name in files:
            assert set(loaded[name][section]) == keys, (section, name)
        for key in keys:
            for part in ("message", "title"):
                texts = {
                    name: data[section][key].get(part)
                    for name, data in loaded.items()
                    if data[section][key].get(part) is not None
                }
                if len(texts) < 2:
                    continue
                reference = fields(next(iter(texts.values())))
                for name, text in texts.items():
                    assert fields(text) == reference, (
                        f"{section}.{key}.{part} in {name}"
                    )

    # the abort texts of the config flow are not part of either section above
    abort_keys = set(loaded["strings.json"]["config"]["abort"])
    for name in files:
        assert set(loaded[name]["config"]["abort"]) == abort_keys, name


def test_services_yaml_matches_the_service_schemas() -> None:
    import pathlib

    import probatio as vol
    import yaml

    from custom_components.spot_of_shade import services
    from custom_components.spot_of_shade.const import (
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
        SERVICE_IMPORT_HISTORY,
    )

    schema = yaml.safe_load(
        (pathlib.Path("custom_components/spot_of_shade") / "services.yaml").read_text(
            encoding="utf-8"
        )
    )
    declared = {
        "import_history": services.SERVICE_SCHEMA_IMPORT_HISTORY,
        "export_csv": services.SERVICE_SCHEMA_EXPORT_CSV,
        "export_horizon": services.SERVICE_SCHEMA_HORIZON,
    }
    assert set(schema) == {
        SERVICE_IMPORT_HISTORY,
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
    }
    for name, service_schema in declared.items():
        fields = set(schema[name].get("fields") or {})
        expected = {
            str(getattr(key, "schema", key))
            for key in service_schema.schema
            if str(getattr(key, "schema", key)) != "entry_id"
        }
        missing = expected - fields
        assert not missing, f"{name}: services.yaml misses {sorted(missing)}"
        # a default declared twice drifts: the schema decides what a direct call
        # gets (it injects the value before the handler sees the call), the yaml
        # is what the UI prefills. The share default was wrong in the schema for
        # exactly that reason.
        for marker in service_schema.schema:
            key = str(getattr(marker, "schema", marker))
            default = getattr(marker, "default", vol.UNDEFINED)
            if key == "entry_id" or default is vol.UNDEFINED:
                continue
            if callable(default):
                # probatio hands defaults out as factories
                default = default()
            given = (schema[name]["fields"][key] or {}).get("default")
            assert given == default, (
                f"{name}.{key}: services.yaml says {given}, schema {default}"
            )


def test_step_placeholders_match_the_code() -> None:
    """Every step's placeholders are data only - lock the set in."""
    import json
    import pathlib
    import string

    base = pathlib.Path("custom_components/spot_of_shade")
    languages = ["strings.json", "translations/en.json", "translations/de.json"]
    loaded = {
        name: json.loads((base / name).read_text(encoding="utf-8"))
        for name in languages
    }

    def fields(text: str) -> set[str]:
        return {
            name
            for _, name, _, _ in string.Formatter().parse(text)
            if name is not None
        }

    reference = loaded["strings.json"]
    assert "cadence" not in reference["config"]["step"]
    expected = {
        "config": {
            "user": set(),
            "location": {"latitude", "longitude"},
            "reconfigure_location": {"latitude", "longitude"},
            "bounds": {"azimuth", "elevation_min"},
            "reconfigure_bounds": {"azimuth", "elevation_min"},
            "resolution": {
                "days",
                "values",
                "min_values",
                "median",
                "jump",
                "recommendation",
                "target_px",
                "max_scale",
            },
            "image": set(),
            "reconfigure_resolution": {
                "sensor",
                "days",
                "values",
                "min_values",
                "median",
                "jump",
                "recommendation",
                "stored_cell_size",
                "target_px",
                "max_scale",
            },
            "history": {"retention_days", "retention_date"},
        },
        "options": {
            "init": {"name"},
            "import_history": {"name", "last", "retention_days", "retention_date"},
            "import_csv": {"name"},
            "export_horizon": {"name"},
            "reset": {"filled", "name"},
            "image": {"size"},
        },
    }
    # placeholders in a field hint; nothing else may carry any
    expected_fields = {
        ("config", "user"): {"max_power": {"max_stored"}},
        ("config", "image"): {"labels": {"bearings"}},
        ("options", "image"): {"labels": {"bearings"}},
        ("options", "import_history"): {"reset_first": {"name"}},
        ("options", "import_csv"): {"reset_first": {"name"}},
        ("options", "reset"): {"confirm": {"name"}},
    }

    for section, steps in expected.items():
        assert set(reference[section]["step"]) == set(steps), section
        for step, wanted in steps.items():
            for name in languages:
                node = loaded[name][section]["step"][step]
                assert fields(node.get("description", "")) == wanted, f"{name}: {step}"
                actual = {
                    key: fields(value)
                    for key, value in node.get("data_description", {}).items()
                    if fields(value)
                }
                assert (
                    actual == expected_fields.get((section, step), {})
                ), f"{name}: {step}"


def test_german_copy_uses_clear_terms() -> None:
    """The settled German terms stay out of translated user strings."""
    import json
    import pathlib

    data = json.loads(
        (
            pathlib.Path("custom_components/spot_of_shade")
            / "translations"
            / "de.json"
        ).read_text(encoding="utf-8")
    )

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)

    text = "\n".join(strings(data))
    explanation = "logische Bildpunkt der Heatmap"
    assert explanation in text
    assert "Bildpunkt" not in text.replace(explanation, "")
    assert "produzierend" not in text
    assert data["entity"]["sensor"]["status"]["state"]["importing"] == "Import läuft"


def test_every_field_has_a_description() -> None:
    """HA shows data_description under the field; missing ones read like a bug."""
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    loaded = {
        name: json.loads((base / name).read_text(encoding="utf-8"))
        for name in ("strings.json", "translations/en.json", "translations/de.json")
    }

    for name, data in loaded.items():
        for section in ("config", "options"):
            for step_id, step in data[section]["step"].items():
                fields = set(step.get("data") or {})
                described = set(step.get("data_description") or {})
                missing = fields - described
                assert not missing, f"{name} {section}.{step_id}: {sorted(missing)}"


async def test_sampler_uses_its_own_clock_and_the_state_timestamp(
    hass: HomeAssistant,
) -> None:
    from datetime import UTC, datetime, timedelta

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    added: list[tuple[float, float, float, object]] = []
    sun = SunPositioner(52.46, 13.32, 40)
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=sun.at,
        add=lambda az, el, watt, at=None: added.append((az, el, watt, at)) or True,
        clock=lambda: now[0],
    )

    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    first = hass.states.get("sensor.pv")
    assert sampler.sample(first) is True
    # the measurement is placed at the state's own timestamp, not at the clock
    assert added[-1][3] == first.last_updated
    assert sampler.last_seen == now[0]

    # the very same stamp is a duplicate
    assert sampler.sample(first) is False

    # a new value closer than the minimum spacing is skipped. The stamps are set
    # explicitly: two async_set calls can share one clock tick, and then the
    # dedupe branch would stop the sample before the spacing branch is reached.
    hass.states.async_set(
        "sensor.pv",
        "410",
        {"unit_of_measurement": "W"},
        timestamp=first.last_updated.timestamp() + 1,
    )
    closer = hass.states.get("sensor.pv")
    assert closer.last_updated > first.last_updated
    assert sampler.sample(closer) is False
    assert closer.last_reported is not None  # it reported, it just was skipped

    now[0] += timedelta(seconds=61)
    hass.states.async_set(
        "sensor.pv",
        "420",
        {"unit_of_measurement": "W"},
        timestamp=first.last_updated.timestamp() + 62,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is True


async def test_sampler_spaces_measurement_time_and_drops_dense_changes(
    hass: HomeAssistant,
) -> None:
    """A value too close to the last accepted stamp is consumed, not retried."""
    from datetime import UTC, datetime, timedelta

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    added: list[object] = []
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda az, el, watt, at=None: added.append(at) or True,
        clock=lambda: now[0],
    )
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    first = hass.states.get("sensor.pv")
    assert sampler.sample(first) is True

    # A change 10 s later is rejected permanently; advancing the wall clock alone
    # and sampling the same state again must not pick it up at its old sun.
    hass.states.async_set(
        "sensor.pv",
        "410",
        {"unit_of_measurement": "W"},
        timestamp=first.last_changed.timestamp() + 10,
    )
    dense = hass.states.get("sensor.pv")
    assert sampler.sample(dense) is False
    now[0] += timedelta(minutes=5)
    assert sampler.sample(dense) is False

    # The next real change, at least 60 s after the accepted stamp, is taken.
    hass.states.async_set(
        "sensor.pv",
        "420",
        {"unit_of_measurement": "W"},
        timestamp=first.last_changed.timestamp() + 61,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is True
    assert len(added) == 2


async def test_a_reporting_sensor_with_a_bad_unit_stays_alive(
    hass: HomeAssistant,
) -> None:
    """Every report updates last_seen, even when the unit is unusable."""
    from datetime import UTC, datetime, timedelta

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda *args, **kwargs: True,
        clock=lambda: now[0],
    )
    hass.states.async_set("sensor.pv", "1.2", {"unit_of_measurement": "MW"})
    state = hass.states.get("sensor.pv")
    assert sampler.sample(state) is False
    first_seen = sampler.last_seen
    assert first_seen == now[0]

    now[0] += timedelta(minutes=15)
    hass.states.async_set(
        "sensor.pv",
        "1.3",
        {"unit_of_measurement": "MW"},
        timestamp=state.last_changed.timestamp() + 900,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is False
    assert sampler.last_seen == now[0]
    assert sampler.last_seen > first_seen


# A sample whose timestamp is at least the interval is accepted; the spacing
# unit tests above cover the border itself through the interval attribute.
async def test_a_sampler_interval_boundary_is_accepted(hass: HomeAssistant) -> None:
    from datetime import UTC, datetime

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    added: list[object] = []
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda az, el, watt, at=None: added.append(at) or True,
        clock=lambda: now,
    )
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    assert sampler.sample(hass.states.get("sensor.pv")) is True
    first = hass.states.get("sensor.pv")
    hass.states.async_set(
        "sensor.pv",
        "410",
        {"unit_of_measurement": "W"},
        timestamp=first.last_changed.timestamp() + 60,
    )
    assert sampler.sample(hass.states.get("sensor.pv")) is True
    assert len(added) == 2


async def test_sampler_counts_a_plateau_as_alive(hass: HomeAssistant) -> None:
    """A repeated value keeps the sensor alive, it just is not a measurement."""
    from datetime import UTC, datetime, timedelta

    from custom_components.spot_of_shade.sampler import Sampler
    from custom_components.spot_of_shade.sunpos import SunPositioner

    now = [datetime(2026, 6, 21, 10, 0, tzinfo=UTC)]
    sampler = Sampler(
        sensor="sensor.pv",
        max_power=0,
        sun=SunPositioner(52.46, 13.32, 40).at,
        add=lambda *args, **kwargs: False,
        clock=lambda: now[0],
    )

    hass.states.async_set("sensor.pv", "5", {"unit_of_measurement": "W"})
    state = hass.states.get("sensor.pv")
    sampler.sample(state)
    first_seen = sampler.last_seen

    now[0] += timedelta(minutes=10)
    hass.states.async_set("sensor.pv", "5", {"unit_of_measurement": "W"})
    plateau = hass.states.get("sensor.pv")
    assert plateau.last_updated == state.last_updated  # no change in value
    sampler.sample(plateau)

    assert sampler.last_seen > first_seen  # still reported, therefore alive


async def test_store_writes_the_scheduled_snapshot(hass: HomeAssistant) -> None:
    """The payload is encoded later, so it must not read live arrays.

    Pins the HA ``Store`` internals this relies on: the delayed save keeps the
    callable in ``_data["data_func"]`` and the flag in ``_serialize_in_event_loop``.
    A Store refactor that renames them fails here, not on the instance.
    """
    from custom_components.spot_of_shade.codec import decode

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    data.async_schedule_save()
    scheduled = data._store._data["data_func"]

    runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
    assert data.heatmap.reference == 999

    payload = scheduled()
    maxima, _counts = decode(payload["data"]["payload"], data.heatmap.grid.size)
    assert max(maxima) == 111  # the snapshot, not the live state
    # and it is encoded off the event loop
    assert data._store._serialize_in_event_loop is False


async def test_sensor_health_is_an_enum(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import SensorHealth

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.sensor_health() is SensorHealth.OK

    hass.states.async_set("sensor.pv", "unavailable")
    assert runtime.sensor_health() is SensorHealth.UNAVAILABLE

    hass.states.async_remove("sensor.pv")
    assert runtime.sensor_health() is SensorHealth.MISSING


async def test_translation_cache_lives_on_the_instance(hass: HomeAssistant) -> None:
    """No module globals: a second HomeAssistant must not see the first cache."""
    from custom_components.spot_of_shade import messages

    assert messages._DATA_KEY not in hass.data
    text = await messages.title(hass, "import_failed", name="X")

    cache, _missing = messages._cache(hass)
    assert hass.data[messages._DATA_KEY]["cache"] is cache
    assert cache  # the language file was parsed exactly once, into hass.data
    assert text  # and the text came out of that cache
    assert not [name for name in dir(messages) if name.startswith("_CACHE")]


async def test_notification_failure_logs_once(
    hass: HomeAssistant, caplog, monkeypatch
) -> None:
    """A broken notification is a warning, and repeating it adds no lines."""
    import logging

    from custom_components.spot_of_shade import messages

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    async def boom(*args, **kwargs):
        raise RuntimeError("no notification for you")

    monkeypatch.setattr(messages, "message", boom)
    with caplog.at_level(
        logging.WARNING, logger="custom_components.spot_of_shade.importer"
    ):
        await runtime.imports.async_notify_user("import_failed", error="x")
        await runtime.imports.async_notify_user("import_failed", error="x")

    lines = [
        record
        for record in caplog.records
        if "Could not create the Spot of Shade notification" in record.message
    ]
    assert len(lines) == 1
    assert lines[0].levelname == "WARNING"


async def test_stats_serialize_to_the_stored_shape() -> None:
    """to_dict() writes the nested import counters the store and UI publish."""
    from datetime import UTC, datetime

    from custom_components.spot_of_shade.stats import (
        CsvCounts,
        ImportRecord,
        ImportWindow,
        LtsCounts,
        RawCounts,
        RowTimes,
        SampleRecord,
        Stats,
    )

    at = datetime(2026, 6, 21, 10, 30, tzinfo=UTC)
    stats = Stats(
        samples=7,
        last_sample=SampleRecord(at=at, azimuth=180.0, elevation=31.5, watt=420),
        last_import=ImportRecord(
            kind="history",
            window=ImportWindow(
                "2026-06-01T00:00:00+00:00", "2026-06-02T00:00:00+00:00"
            ),
            include_lts=True,
            spread_hours=True,
            fill_only=True,
            raw=RawCounts(usable=12, merged=10, outside=1, limit=1, unusable=0),
            lts=LtsCounts(
                values=4,
                hours_written=2,
                cells_written=5,
                filled_skipped=1,
                outside=2,
                limit=0,
                unusable=0,
            ),
            duration=1.4,
            finished="2026-06-21T10:31:00+00:00",
        ),
        analysis={"sample_count": 3},
    )

    assert stats.to_dict() == {
        "samples": 7,
        "last_sample": {
            "at": "2026-06-21T10:30:00+00:00",
            "azimuth": 180.0,
            "elevation": 31.5,
            "watt": 420,
        },
        "last_import": {
            "kind": "history",
            "window": {
                "start": "2026-06-01T00:00:00+00:00",
                "end": "2026-06-02T00:00:00+00:00",
            },
            "options": {
                "include_lts": True,
                "spread_hours": True,
                "fill_only": True,
            },
            "counts": {
                "raw": {
                    "usable": 12,
                    "merged": 10,
                    "outside": 1,
                    "limit": 1,
                    "unusable": 0,
                },
                "lts": {
                    "values": 4,
                    "hours_written": 2,
                    "cells_written": 5,
                    "filled_skipped": 1,
                    "outside": 2,
                    "limit": 0,
                    "unusable": 0,
                },
            },
            "duration": 1.4,
            "finished": "2026-06-21T10:31:00+00:00",
        },
        "analysis": {"sample_count": 3},
    }

    csv_record = ImportRecord(
        kind="csv",
        file="bkw.csv",
        row_times=RowTimes("2026-06-01T00:00:00+00:00", "2026-06-01T01:00:00+00:00"),
        fill_only=True,
        spread_gaps=False,
        csv=CsvCounts(
            rows_parsed=12,
            rows_derived=2,
            cells_written=10,
            outside=1,
            limit=1,
        ),
        duration=0.3,
        finished="2026-06-21T10:32:00+00:00",
    )
    assert csv_record.to_dict() == {
        "kind": "csv",
        "file": "bkw.csv",
        "row_times": {
            "first": "2026-06-01T00:00:00+00:00",
            "last": "2026-06-01T01:00:00+00:00",
        },
        "options": {"fill_only": True, "spread_gaps": False},
        "counts": {
            "csv": {
                "rows_parsed": 12,
                "rows_derived": 2,
                "cells_written": 10,
                "spread_cells": 0,
                "outside": 1,
                "limit": 1,
                "unusable": 0,
            }
        },
        "duration": 0.3,
        "finished": "2026-06-21T10:32:00+00:00",
    }
    # A CSV without timestamps simply has no row_times key.
    untimed = ImportRecord(
        kind="csv", file="places.csv", csv=CsvCounts(rows_parsed=1, cells_written=1),
        duration=0.1, finished="",
    )
    assert "row_times" not in untimed.to_dict()


async def test_stats_roundtrip_and_survive_a_broken_payload() -> None:
    """A counter from another version must never keep the heatmap from loading."""
    from datetime import UTC, datetime

    from custom_components.spot_of_shade.stats import (
        CsvCounts,
        ImportRecord,
        SampleRecord,
        Stats,
    )

    original = Stats(
        samples=9,
        last_sample=SampleRecord(
            at=datetime(2026, 6, 21, 10, 30, tzinfo=UTC),
            azimuth=180.0,
            elevation=31.5,
            watt=420,
        ),
        last_import=ImportRecord(
            kind="csv", file="a.csv", csv=CsvCounts(rows_parsed=3), duration=0.1,
            finished="",
        ),
        analysis={"recommendation": 3},
    )
    assert Stats.from_dict(original.to_dict()) == original

    derived = Stats(
        last_import=ImportRecord(
            kind="csv",
            file="moments.csv",
            csv=CsvCounts(
                rows_parsed=20,
                rows_derived=20,
                cells_written=10,
                spread_cells=87,
            ),
            duration=0.2,
            finished="",
        )
    )
    assert Stats.from_dict(derived.to_dict()) == derived

    assert Stats.from_dict(None) == Stats()
    assert Stats.from_dict({}) == Stats()
    assert Stats.from_dict("kaputt") == Stats()
    # unknown keys are ignored, unusable values fall back to the defaults
    assert Stats.from_dict(
        {
            "samples": "viele",
            "last_sample": {"azimuth": 1.0},
            "last_import": {"kind": ""},
            "analysis": ["kein", "dict"],
            "zukunft": {"x": 1},
        }
    ) == Stats()
    # parse_datetime raises for a well-formed but impossible date (day 30 in
    # February) - that must not escape from_dict
    assert Stats.from_dict(
        {"last_sample": {"at": "2026-02-30T10:00:00+00:00", "watt": 5}}
    ).last_sample is None
    # "inf"/"nan" are parseable floats and must not reach the attributes or JSON
    broken_numbers = Stats.from_dict(
        {
            "last_sample": {
                "at": "2026-06-21T10:30:00+00:00",
                "azimuth": "inf",
                "elevation": "nan",
                "watt": "nan",
            },
            "last_import": {"kind": "csv", "duration": "inf", "counts": {"csv": {}}},
        }
    )
    assert broken_numbers.last_sample is not None
    assert broken_numbers.last_sample.azimuth == 0.0
    assert broken_numbers.last_sample.elevation == 0.0
    assert broken_numbers.last_sample.watt == 0
    assert broken_numbers.last_import is not None
    assert broken_numbers.last_import.duration == 0.0
    # a half-broken sample keeps what is usable instead of throwing it away
    half = Stats.from_dict(
        {"samples": 3, "last_sample": {"at": "2026-06-21T10:30:00+00:00", "watt": 5}}
    )
    assert half.samples == 3
    assert half.last_sample is not None
    assert half.last_sample.watt == 5
    assert half.last_sample.azimuth == 0.0
    # old flat import records are ignored without losing the heatmap or stats
    old = Stats.from_dict(
        {"samples": 2, "last_import": {"kind": "csv", "csv_rows": 10}}
    )
    assert old.samples == 2
    assert old.last_import is None


async def test_store_loads_a_payload_written_by_the_dict_version(
    hass: HomeAssistant,
) -> None:
    """The 0.1.1 file shape (plain stats dict) still loads."""
    from custom_components.spot_of_shade.stats import SampleRecord, Stats

    entry = await _setup_entry(hass)
    data = entry.runtime_data.data

    data.stats = Stats.from_dict(
        {
            "samples": 201278,
            "last_sample": {
                "at": "2026-11-23T07:44:32.517294+00:00",
                "azimuth": 131.9,
                "elevation": 6.7,
                "watt": 0,
            },
            "last_import": {
                "kind": "csv",
                "file": "bkw.csv",
                "csv_rows": 157530,
                "raw_samples": 100639,
                "outside": 56891,
                "limit": 0,
                "duration": 12.1,
                "finished": "2026-11-23T01:19:50.655723+00:00",
            },
            "analysis": None,
        }
    )
    assert data.stats.samples == 201278
    assert data.stats.last_sample == SampleRecord(
        at=dt_util.parse_datetime("2026-11-23T07:44:32.517294+00:00"),
        azimuth=131.9,
        elevation=6.7,
        watt=0,
    )
    assert data.last_sample_at is not None
    # Old flat import records are dropped cleanly; the heatmap stays loaded.
    assert data.stats.last_import is None
    assert data.stats.to_dict()["last_import"] is None


async def test_reset_clears_a_lone_import_record(hass: HomeAssistant) -> None:
    """An import that filled no cell still leaves state that reset must drop."""
    from custom_components.spot_of_shade.stats import CsvCounts, ImportRecord

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.data.record_import(
        ImportRecord(
            kind="csv",
            file="leer.csv",
            csv=CsvCounts(),
            duration=0.1,
            finished="",
        )
    )

    assert runtime.data.heatmap.filled_cells == 0  # nothing was merged
    assert runtime.reset() is True
    assert runtime.data.stats.last_import is None


async def test_download_ticket_expires_and_binds_one_token() -> None:
    """The ticket is the whole rule: ten minutes, one token, one file."""
    from datetime import UTC, datetime, timedelta

    from custom_components.spot_of_shade.export import DOWNLOAD_LIFETIME, DownloadTicket

    now = datetime(2026, 6, 21, 12, 0, tzinfo=UTC)
    ticket = DownloadTicket.issue(b"a,b\n1,2\n", "a.csv", now=now)

    assert ticket.expires_at == now + DOWNLOAD_LIFETIME
    assert ticket.filename == "a.csv"
    assert ticket.read() == (b"a,b\n1,2\n", "a.csv")
    assert ticket.url("entry1") == (
        f"/api/spot_of_shade/export/entry1?token={ticket.token}"
    )
    assert ticket.is_valid(ticket.token, now=now + timedelta(minutes=9))
    # valid *at* the expiry instant, refused one second later
    assert ticket.is_valid(ticket.token, now=now + DOWNLOAD_LIFETIME)
    assert not ticket.is_valid(
        ticket.token, now=now + DOWNLOAD_LIFETIME + timedelta(seconds=1)
    )
    assert not ticket.is_valid(ticket.token, now=now + timedelta(minutes=11))
    assert not ticket.is_valid("0123456789abcdef", now=now)
    assert not ticket.is_valid(None, now=now)
    assert not ticket.is_valid("", now=now)


def test_a_recorded_state_keeps_the_unit_it_was_recorded_with() -> None:
    """The rows the recorder hands back are States, not dictionaries."""
    from homeassistant.core import State

    from custom_components.spot_of_shade.recorder import state_watts

    row = State("sensor.pv", "500", {"unit_of_measurement": "W"})
    assert state_watts(row) == 500.0


def test_an_unsupported_unit_is_refused_not_assumed_to_be_watts() -> None:
    """A sensor switching to MW must not store 1.2 MW as 1.2 W forever."""
    from homeassistant.core import State

    from custom_components.spot_of_shade.values import power_to_watts

    megawatt = State("sensor.pv", "1.2", {"unit_of_measurement": "MW"})
    assert power_to_watts(megawatt) is None

    kilowatt = State("sensor.pv", "1.2", {"unit_of_measurement": "kW"})
    assert power_to_watts(kilowatt) == 1200.0

    no_unit = State("sensor.pv", "42")
    assert power_to_watts(no_unit) == 42.0
    alias = State("sensor.pv", "1.2", {"unit_of_measurement": "kilowatt"})
    assert power_to_watts(alias) is None


def test_a_recorded_row_uses_the_unit_it_was_recorded_with() -> None:
    """The past keeps its unit: a sensor that switched to kW must not repay it."""
    from custom_components.spot_of_shade.recorder import state_watts

    old = {"state": "500", "attributes": {"unit_of_measurement": "W"}}
    new = {"state": "0.5", "attributes": {"unit_of_measurement": "kW"}}
    unsupported = {"state": "1", "attributes": {"unit_of_measurement": "MW"}}
    bare = {"state": "700"}

    assert state_watts(old) == 500.0  # its own W, not today's kW
    assert state_watts(new) == 500.0
    assert state_watts(unsupported) is None
    assert state_watts(bare) == 700.0  # no unit is unitless: watts
    alias = {"state": "0.7", "attributes": {"unit_of_measurement": "kilowatt"}}
    assert state_watts(alias) is None  # long unit names are not accepted


def test_actions_offer_the_spot_of_shade_entries() -> None:
    """A dropdown of the entries beats a text field that expects an entry id."""
    import pathlib

    import yaml

    schema = yaml.safe_load(
        (pathlib.Path("custom_components/spot_of_shade") / "services.yaml").read_text(
            encoding="utf-8"
        )
    )
    for name, spec in schema.items():
        selector = spec["fields"]["entry_id"]["selector"]
        assert selector == {"config_entry": {"integration": "spot_of_shade"}}, name


def test_translations_carry_no_markup() -> None:
    """Flow texts and labels are rendered as HTML: "<name>" becomes UNCLOSED_TAG."""
    import json
    import pathlib

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        for section in ("config", "options", "services"):
            for text in strings(data[section]):
                assert "<" not in text, (name, section, text[:60])


def test_crop_help_mentions_measured_zero_in_every_language() -> None:
    """The wizard and options crop help explain the 0 W exception in EN and DE."""
    import json
    import pathlib
    import re

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        for section in ("config", "options"):
            text = data[section]["step"]["image"]["data_description"]["crop"]
            assert re.search(r"0[ -]W", text), (name, section)


def test_the_attachment_name_is_safe_for_the_header() -> None:
    """The header gets a cleaned name; the file on disk keeps its own."""
    from custom_components.spot_of_shade.http import (
        attachment_name,
        content_disposition,
    )

    assert attachment_name("ost-2026-11-29.csv") == "ost-2026-11-29.csv"
    assert attachment_name("küste.csv") == "küste.csv"
    assert attachment_name('a"b.csv') == "ab.csv"
    assert attachment_name("a\nb.csv") == "ab.csv"
    assert attachment_name("a\\b.csv") == "ab.csv"
    assert attachment_name('"\n') == "spot_of_shade-export"

    assert (
        content_disposition("ost-2026-11-29.csv")
        == 'attachment; filename="ost-2026-11-29.csv"'
    )
    assert content_disposition("küste.csv") == (
        'attachment; filename="kuste.csv"; filename*=UTF-8\'\'k%C3%BCste.csv'
    )


def test_the_download_link_opts_out_of_the_frontend_router(monkeypatch) -> None:
    """Same-origin links are routed in-app unless the anchor has a target."""
    from custom_components.spot_of_shade import http as http_module

    monkeypatch.setattr(
        http_module,
        "absolute_url",
        lambda hass, url: "https://haus.example/api/spot_of_shade/export/x?token=a&b=1",
    )
    link = http_module.download_link(
        None, "a&b.csv", "/api/spot_of_shade/export/x"
    )
    assert link == (
        '<a href="https://haus.example/api/spot_of_shade/export/x?token=a&amp;b=1"'
        ' target="_blank">a&amp;b.csv</a>'
    )


def test_markdown_text_leaves_no_styling_characters() -> None:
    """A file name is text, not markup: marked would italicise the underscores."""
    from custom_components.spot_of_shade.http import markdown_text

    assert markdown_text("ost-2026.csv") == "ost-2026.csv"
    assert markdown_text("day_1*csv") == "day&#95;1&#42;csv"
    assert markdown_text("a[1]`x`.csv") == "a&#91;1&#93;&#96;x&#96;.csv"
    assert markdown_text("a&b.csv") == "a&amp;b.csv"


def test_both_exports_offer_a_download_placeholder() -> None:
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        for reason in ("csv_exported", "horizon_exported"):
            assert "{download}" in data["options"]["abort"][reason], (name, reason)


def test_reconfigure_dialogs_reuse_the_base_fields_and_add_the_name() -> None:
    """Only the title differs; copied fields must stay the source wording."""
    import json
    import pathlib

    base = pathlib.Path("custom_components/spot_of_shade")
    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        steps = json.loads((base / name).read_text(encoding="utf-8"))["config"]["step"]
        for variant, source in (
            ("reconfigure_location", "location"),
            ("reconfigure_bounds", "bounds"),
        ):
            assert steps[variant]["title"] == f"{{name}}: {steps[source]['title']}", (
                name,
                variant,
            )
            for key in ("description", "data", "data_description"):
                assert steps[variant][key] == steps[source][key], (name, variant, key)
        assert steps["reconfigure_resolution"]["title"] == (
            f"{{name}}: {steps['resolution']['title']}"
        ), name


def test_every_options_dialog_and_outcome_uses_the_service_name() -> None:
    """Every settings dialog and outcome names the service it applies to."""
    import json
    import pathlib
    import string

    base = pathlib.Path("custom_components/spot_of_shade")

    def fields(text: str) -> set[str]:
        return {
            value
            for _, value, _, _ in string.Formatter().parse(text)
            if value is not None
        }

    for name in ("strings.json", "translations/en.json", "translations/de.json"):
        data = json.loads((base / name).read_text(encoding="utf-8"))
        options = data["options"]
        init = options["step"]["init"]
        # Home Assistant's options menu does not interpolate its title, but it
        # does render placeholders in the description.
        assert "{" not in init["title"], name
        assert fields(init["description"]) == {"name"}, name
        for step_id, step in options["step"].items():
            if step_id == "init":
                continue
            assert fields(step["title"]) == {"name"}, (name, step_id)
        for reason, message in options["abort"].items():
            assert "{name}" in message, (name, reason)
        for step_id in ("import_history", "import_csv"):
            assert "{name}" in options["step"][step_id]["data_description"][
                "reset_first"
            ], (name, step_id)
        reset = options["step"]["reset"]
        assert "{name}" in reset["description"], name
        assert "{name}" in reset["data_description"]["confirm"], name
        assert fields(reset["description"]) == {"filled", "name"}, name


async def test_store_payload_shape_is_frozen() -> None:
    """Stored files keep the codec name, grid dict and codec string shape."""
    from custom_components.spot_of_shade.data import SpotOfShadeData
    from custom_components.spot_of_shade.heatmap import NO_VALUE, Grid

    grid = Grid(
        azimuth_min=0,
        azimuth_span=2,
        elevation_min=0,
        elevation_max=1,
        cell_size=1,
    )
    payload = SpotOfShadeData._encode(
        (grid.as_dict(), [NO_VALUE, 500, 0, 7], [0, 2, 1, 4], {})
    )
    assert payload == {
        "data": {
            "codec": "u32u16-zlib-b64",
            "grid": {
                "azimuth_min": 0,
                "azimuth_span": 2,
                "elevation_min": 0,
                "elevation_max": 1,
                "cell_size": 1,
            },
            "payload": "eNr7/////y+MDGDADiaZGBgZWBgAbU0FAA==",
        },
        "stats": {},
    }


async def test_diagnostics_payload_keys_are_frozen(hass: HomeAssistant) -> None:
    """The diagnostics download keeps its keys when the config model changes."""
    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = await _setup_entry(hass)
    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert set(payload) == {
        "integration_version",
        "config",
        "labels",
        "crop",
        "location",
        "grid",
        "stats",
        "window",
        "extent",
        "suggestion",
        "progress",
        "import_running",
        "unsupported_unit",
        "data_version",
        "heartbeat",
        "domain",
    }
    assert set(payload["config"]) == {
        "name",
        "power_sensor",
        "max_power",
        "stale_after",
        "azimuth_min",
        "azimuth_max",
        "elevation_min",
        "cell_size",
        "image_scale",
        "location",
    }
    assert set(payload["crop"]) == {
        "mode",
        "azimuth_min",
        "azimuth_max",
        "elevation_min",
        "elevation_max",
    }


async def test_immediate_store_save_keeps_its_snapshot(
    hass: HomeAssistant, hass_storage, monkeypatch
) -> None:
    """The immediate save copies on the loop before encoding in the worker."""
    import asyncio
    import threading

    from custom_components.spot_of_shade.codec import decode
    from custom_components.spot_of_shade.data import SpotOfShadeData

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    started = threading.Event()
    release = threading.Event()
    real_encode = SpotOfShadeData._encode

    def blocking_encode(snapshot):
        started.set()
        assert release.wait(5)
        return real_encode(snapshot)

    monkeypatch.setattr(SpotOfShadeData, "_encode", staticmethod(blocking_encode))
    task = asyncio.create_task(runtime.data.async_save())
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
        assert runtime.data.heatmap.reference == 999
    finally:
        release.set()
    await task
    stored = hass_storage["spot_of_shade.testentry"]["data"]
    maxima, _counts = decode(stored["data"]["payload"], runtime.data.grid.size)
    assert max(maxima) == 111


async def test_image_render_keeps_its_snapshot(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A sample arriving during the PNG worker render does not enter the picture."""
    import asyncio
    import threading

    from custom_components.spot_of_shade import image as image_module
    from custom_components.spot_of_shade.heatmap import Heatmap
    from custom_components.spot_of_shade.image import SpotOfShadeHeatmapImage

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 100, at=dt_util.utcnow())
    runtime.add_measurement(120, 20, 500, at=dt_util.utcnow())
    entity = SpotOfShadeHeatmapImage(runtime)
    entity.hass = hass
    snapshot = Heatmap.from_arrays(
        runtime.data.grid,
        list(runtime.data.heatmap.maxima),
        list(runtime.data.heatmap.counts),
    )
    expected = await hass.async_add_executor_job(
        image_module._render,
        snapshot,
        runtime.config.image_scale,
        runtime.config.labels,
        hass.config.language,
        runtime.window,
    )
    started = threading.Event()
    release = threading.Event()
    real_render = image_module._render

    def blocking_render(*args):
        started.set()
        assert release.wait(5)
        return real_render(*args)

    monkeypatch.setattr(image_module, "_render", blocking_render)
    task = asyncio.create_task(entity.async_image())
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        runtime.add_measurement(180, 30, 900, at=dt_util.utcnow())
    finally:
        release.set()
    assert await task == expected


async def test_csv_export_keeps_its_snapshot(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import export

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    started = threading.Event()
    release = threading.Event()
    real_csv = export.csv_bytes

    def blocking_csv(heatmap):
        started.set()
        assert release.wait(5)
        return real_csv(heatmap)

    monkeypatch.setattr(export, "csv_bytes", blocking_csv)
    task = asyncio.create_task(runtime.async_export_csv())
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
    finally:
        release.set()
    _filename, url = await task
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    payload, _name = ticket.read()
    assert b"111" in payload
    assert b"999" not in payload


async def test_horizon_export_keeps_its_snapshot(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import export

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    for elevation in range(15, 60, 5):
        runtime.add_measurement(180, elevation, 500, at=dt_util.utcnow())
    expected = export.render_horizon(export.copy_heatmap(runtime.data.heatmap))
    assert expected is not None
    started = threading.Event()
    release = threading.Event()
    real_render = export.render_horizon

    def blocking_render(heatmap, *args, **kwargs):
        started.set()
        assert release.wait(5)
        return real_render(heatmap, *args, **kwargs)

    monkeypatch.setattr(export, "render_horizon", blocking_render)
    task = asyncio.create_task(runtime.async_export_horizon())
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        runtime.add_measurement(100, 5, 500, at=dt_util.utcnow())
    finally:
        release.set()
    summary, _filename, url = await task
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    payload, _name = ticket.read()
    assert summary == expected[0]
    assert payload == expected[1]


def test_fill_only_off_writes_every_contact_without_skips() -> None:
    """With the guard off a pre-existing cell is raised and counted again."""
    from custom_components.spot_of_shade.heatmap import Heatmap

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
    ingest = backfill.Ingest(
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
    from custom_components.spot_of_shade.heatmap import Heatmap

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

    ingest = backfill.Ingest(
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
