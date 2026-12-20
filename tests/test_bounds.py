"""Where the bounds suggestion comes from: sun path, measurements, their union."""

from __future__ import annotations

import pytest
from spot_of_shade import bounds
from spot_of_shade.heatmap import NO_VALUE, Grid, Heatmap

BERLIN = 52.46


def test_sun_arc_for_berlin() -> None:
    """The sun above the horizon spans a bit more than 260° at 52° N."""
    arc = bounds.sun_arc(BERLIN)
    assert arc is not None
    assert 44 <= arc.azimuth_min <= 50
    assert 310 <= arc.azimuth_max <= 316
    assert 258 <= arc.span <= 272
    # the gap is the arc over north, and that is where the sun never is
    assert arc.azimuth_max - arc.azimuth_min == arc.span


def test_sun_arc_does_not_raise_if_the_limit_is_raised(monkeypatch) -> None:
    """The acos argument is clamped even if a later PATH_LIMIT change reaches it."""
    monkeypatch.setattr(bounds, "PATH_LIMIT", 70)
    assert bounds.sun_arc(68) is None


def test_sun_arc_gives_up_where_it_cannot_help() -> None:
    """Tropics and polar circles: every azimuth is possible, so no restriction."""
    assert bounds.sun_arc(0) is None
    assert bounds.sun_arc(10) is None
    assert bounds.sun_arc(70) is None
    assert bounds.sun_arc(-70) is None


def test_sun_top_follows_the_latitude() -> None:
    assert bounds.sun_top(BERLIN) == 61
    assert bounds.sun_top(0) == 90
    assert bounds.sun_top(89) == 24


@pytest.mark.parametrize(
    ("points", "expected"),
    [
        ([], None),
        ([180], (180, 181)),  # the end is exclusive
        ([180, 190], (180, 191)),
        ([10, 20, 280, 300], (280, 21)),  # over north, end exclusive
        (list(range(0, 360, 10)), None),  # the whole circle
    ],
)
def test_covering_arc_handles_the_wrap(points, expected) -> None:
    assert bounds.covering_arc(points) == expected


def _heatmap(*cells: tuple[float, float, int], grid: Grid | None = None) -> Heatmap:
    grid = grid or Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-10, elevation_max=90,
            cell_size=1
    )
    heatmap = Heatmap(
        grid=grid, maxima=[NO_VALUE] * grid.size, counts=[0] * grid.size
    )
    for azimuth, elevation, watt in cells:
        index = grid.cell(azimuth, elevation)
        assert index is not None
        heatmap.maxima[index] = watt
        heatmap.counts[index] = 1
    return heatmap


def test_covering_arc_treats_a_nearly_full_circle_as_full() -> None:
    """An inverter reporting all night leaves only a small gap - no bound worth it."""
    assert bounds.covering_arc([a for a in range(0, 360, 10) if a != 60]) is None
    # a real gap survives
    closed = [a for a in range(0, 360, 10) if 40 < a < 320]  # 50..310
    assert bounds.covering_arc(closed) == (50, 311)


def test_measure_reports_the_used_box() -> None:
    extent = bounds.measure(_heatmap((180, 30, 500), (190, 10, 400)))
    assert extent is not None
    assert (extent.azimuth_min, extent.azimuth_max) == (180, 191)
    assert extent.elevation_min == 7  # 10° minus the padding
    assert extent.elevation_max == 33
    assert extent.used_cells == 2
    assert extent.night_share == 0.0
    assert extent.is_pv


def test_the_suggested_arc_keeps_the_outermost_column() -> None:
    """Regression: the grid's azimuth_max is exclusive, so the arc must end past it.

    Returning the last measured azimuth as the end put that whole column outside
    the suggested frame, and a regrid drops what is outside for good.
    """
    extent = bounds.measure(_heatmap((180, 30, 500), (190, 30, 500)))
    assert extent is not None
    grid = Grid.from_bounds(
        azimuth_min=extent.azimuth_min,
        azimuth_max=extent.azimuth_max,
        elevation_min=-5,
        cell_size=1,
    )
    assert grid.contains(180, 30)
    assert grid.contains(190, 30)


def test_measure_ignores_what_the_sensor_never_saw() -> None:
    """A value far below the brightest cell is noise, not a used area."""
    heatmap = _heatmap((180, 30, 500), (20, 0, 3))
    extent = bounds.measure(heatmap)
    assert extent is not None
    assert extent.used_cells == 1
    assert (extent.azimuth_min, extent.azimuth_max) == (180, 181)


def test_measure_sees_power_below_the_horizon() -> None:
    """Deep below the horizon no panel produces: power there means a battery."""
    deep = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=1
    )
    extent = bounds.measure(
        _heatmap((180, 30, 500), (180, 10, 400), (180, -30, 200), grid=deep)
    )
    assert extent is not None
    assert extent.elevation_min == -33
    assert extent.night_share == pytest.approx(1 / 3)
    assert not extent.is_pv


def test_twilight_is_not_night() -> None:
    """Every array produces down to the horizon; only deeper means a battery."""
    deep = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=1
    )
    extent = bounds.measure(
        _heatmap((180, 30, 500), (180, -9, 300), grid=deep)
    )
    assert extent is not None
    assert extent.night_share == 0.0
    assert extent.is_pv


@pytest.mark.parametrize(("elevation", "night"), [(-10, False), (-11, True)])
def test_the_night_level_sits_at_minus_ten(elevation: float, night: bool) -> None:
    """The cut itself, not just a value either side of it."""
    deep = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=1
    )
    extent = bounds.measure(_heatmap((180, 30, 500), (180, elevation, 400), grid=deep))
    assert extent is not None
    assert extent.night_share == pytest.approx(0.5 if night else 0.0)


def test_a_battery_that_only_reports_at_dusk_is_not_pv() -> None:
    """No cell above the horizon: nothing ever saw the sun, whatever the share."""
    deep = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=1
    )
    extent = bounds.measure(
        _heatmap((250, -2, 400), (255, -6, 300), grid=deep)
    )
    assert extent is not None
    assert extent.night_share == 0.0  # nothing below the night level
    assert not extent.is_pv


def test_measure_reports_a_clipped_side() -> None:
    """A used cell on the bound means the current frame may cut data off."""
    grid = Grid(
        azimuth_min=20, azimuth_span=40, elevation_min=0, elevation_max=90, cell_size=1
    )
    extent = bounds.measure(_heatmap((20, 10, 500), (59, 20, 400), grid=grid))
    assert extent is not None
    assert "azimuth_min" in extent.clipped
    assert "azimuth_max" in extent.clipped


def test_measure_of_an_empty_map_is_none() -> None:
    assert bounds.measure(Heatmap.empty(Grid())) is None


def test_suggest_prefers_the_sun_path_for_a_pv_sensor() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-5, elevation_max=90, cell_size=1
    )
    suggestion = bounds.suggest(
        latitude=BERLIN, extent=bounds.measure(_heatmap((180, 30, 500))), grid=grid
    )
    assert suggestion.kind == "pv"
    # the sun path wins over the single measured azimuth: a short window must
    # never cut the June evening off
    assert suggestion.azimuth_min < 50
    assert suggestion.azimuth_max > 310
    assert suggestion.elevation_min == -5  # the configured dusk band stays
    assert suggestion.elevation_max == 61


def test_suggest_keeps_the_measured_box_for_a_night_sensor() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=1
    )
    extent = bounds.measure(_heatmap((180, 30, 500), (180, -40, 400), grid=grid))
    suggestion = bounds.suggest(latitude=BERLIN, extent=extent, grid=grid)
    assert suggestion.kind == "mixed"
    assert suggestion.elevation_min < 0
    assert suggestion.azimuth_min == 177 and suggestion.azimuth_max == 184


def test_suggest_widens_only_when_the_bottom_is_clipped() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-5, elevation_max=90, cell_size=1
    )
    # one used cell in the bottom row: the current bound sits on the data. The
    # day cell keeps the sensor pv, otherwise it would take the mixed branch and
    # the assertion would pass without this branch being reached at all.
    extent = bounds.measure(_heatmap((180, -5, 500), (185, 30, 400), grid=grid))
    assert extent is not None and "elevation_min" in extent.clipped
    suggestion = bounds.suggest(latitude=BERLIN, extent=extent, grid=grid)
    assert suggestion.kind == "pv"
    assert suggestion.elevation_min < -5


def test_suggest_keeps_the_dusk_band_when_nothing_is_clipped() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-5, elevation_max=90, cell_size=1
    )
    extent = bounds.measure(_heatmap((180, 20, 500), grid=grid))
    suggestion = bounds.suggest(latitude=BERLIN, extent=extent, grid=grid)
    assert suggestion.elevation_min == -5


def test_suggest_does_not_offer_the_whole_sky_for_a_forecast() -> None:
    """The trigger for the 0.1.9 crop fix: a forecast on the default full grid.

    Its cells stop at -9, so the proposal follows the data down instead of
    handing back the grid's -90.
    """
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=5
    )
    extent = bounds.measure(
        _heatmap((180, 40, 500), (180, 20, 400), (185, -9, 300), grid=grid)
    )
    suggestion = bounds.suggest(latitude=BERLIN, extent=extent, grid=grid)
    assert suggestion.kind == "pv"
    # the cell sits at -8 (5 degree bins), padded by 3: not the grid's -90
    assert suggestion.elevation_min == -11


def test_suggest_keeps_a_night_margin_on_a_full_sky_grid() -> None:
    """A panel on the full grid still gets the dusk band, but not the whole sky."""
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=5
    )
    extent = bounds.measure(_heatmap((180, 40, 500), (180, 20, 400), grid=grid))
    suggestion = bounds.suggest(latitude=BERLIN, extent=extent, grid=grid)
    assert suggestion.kind == "pv"
    assert suggestion.elevation_min == bounds.NIGHT_LEVEL


def test_suggest_keeps_a_full_circle_whole() -> None:
    """Padding must not turn "0 to 360" into a sliver over north."""
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=5
    )
    extent = bounds.Extent(
        azimuth_min=0,
        azimuth_max=360,
        elevation_min=-60,
        elevation_max=60,
        used_cells=100,
        night_share=0.5,
        full_circle=True,
    )
    suggestion = bounds.suggest(latitude=BERLIN, extent=extent, grid=grid)
    assert (suggestion.azimuth_min, suggestion.azimuth_max) == (0, 360)
    assert suggestion.is_full_circle


def test_measure_marks_a_full_circle() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-5, elevation_max=90, cell_size=5
    )
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    for azimuth in range(0, 360, 10):
        index = grid.cell(azimuth, 20)
        assert index is not None
        heatmap.maxima[index] = 500
        heatmap.counts[index] = 1
    extent = bounds.measure(heatmap)
    assert extent is not None
    assert extent.full_circle
    # the first and last column are neighbours here, not a cut
    assert not [side for side in extent.clipped if side.startswith("azimuth")]


def test_suggest_without_data_uses_the_sun_path() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-5, elevation_max=90, cell_size=1
    )
    suggestion = bounds.suggest(latitude=BERLIN, extent=None, grid=grid)
    assert suggestion.kind == "unknown"
    assert suggestion.azimuth_min < 50
    assert suggestion.elevation_min == -5


def test_suggestion_serializes_for_the_status_sensor() -> None:
    suggestion = bounds.Suggestion(
        azimuth_min=280,
        azimuth_max=20,
        elevation_min=-5,
        elevation_max=61,
        kind="mixed",
    )
    assert suggestion.as_dict() == {
        "azimuth_min": 280,
        "azimuth_max": 20,
        "elevation_min": -5,
        "elevation_max": 61,
        "kind": "mixed",
        "clipped": [],
    }


def _pv_grid() -> Grid:
    return Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-5, elevation_max=90, cell_size=5
    )


def _fill(grid: Grid, azimuths: range, elevation: float, watt: int = 500) -> Heatmap:
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    for azimuth in azimuths:
        index = grid.cell(azimuth, elevation)
        assert index is not None
        heatmap.maxima[index] = watt
        heatmap.counts[index] = 1
    return heatmap


def test_auto_window_follows_a_populated_box() -> None:
    """Data covering most of the sun path is worth cropping to."""
    grid = _pv_grid()
    extent = bounds.measure(_fill(grid, range(120, 300, 5), 30))
    assert extent is not None
    window = bounds.auto_window(extent=extent, latitude=BERLIN, grid=grid)
    assert window.columns is not None
    start, end = window.columns
    assert 20 <= start <= 25  # 120 degrees at bin 5, minus one cell of slack
    assert 55 <= end <= 60
    # the top follows the sun, not the grid
    assert window.rows is not None
    top = grid.elevation_min + (window.rows[1] + 1) * grid.cell_size
    assert top <= bounds.sun_top(BERLIN) + 2 * grid.cell_size


def test_auto_window_keeps_the_sun_path_when_the_data_is_thin() -> None:
    """A December install must not be cropped to its three days of data."""
    grid = _pv_grid()
    extent = bounds.measure(_fill(grid, range(150, 210, 5), 8))
    assert extent is not None
    arc = bounds.sun_arc(BERLIN)
    assert arc is not None
    window = bounds.auto_window(extent=extent, latitude=BERLIN, grid=grid)
    assert window.columns is not None
    start, end = window.columns
    first = grid.azimuth_min + start * grid.cell_size
    last = grid.azimuth_min + (end + 1) * grid.cell_size
    assert first <= arc.azimuth_min + grid.cell_size
    assert last >= arc.azimuth_max


def test_auto_window_keeps_the_full_azimuth_of_a_night_sensor() -> None:
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=5
    )
    heatmap = _fill(grid, range(0, 360, 10), 20)
    night = _fill(grid, range(0, 360, 10), -20)
    for index, value in enumerate(night.maxima):
        if value != NO_VALUE:
            heatmap.maxima[index] = value
            heatmap.counts[index] = 1
    extent = bounds.measure(heatmap)
    assert extent is not None and not extent.is_pv
    window = bounds.auto_window(extent=extent, latitude=BERLIN, grid=grid)
    # the whole circle stays (nothing to trim in azimuth), the sky above the
    # data does not
    assert window.columns is None
    assert window.rows is not None


def test_auto_window_keeps_the_azimuth_of_a_narrow_night_arc() -> None:
    """A battery discharging into the evening reports over the north.

    Cropping to the sun path there would hide exactly the cells that made the
    sensor non-PV; the rows still lose the empty sky.
    """
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=5
    )
    heatmap = _fill(grid, [340, 345, 350, 355, 0, 5, 10, 15], -20)
    extent = bounds.measure(heatmap)
    assert extent is not None and not extent.is_pv
    window = bounds.auto_window(extent=extent, latitude=BERLIN, grid=grid)
    assert window.columns is None
    assert window.rows is not None


def test_manual_window_does_not_cut_a_wrapping_arc() -> None:
    grid = _pv_grid()
    window = bounds.manual_window(
        azimuth_min=300,
        azimuth_max=40,
        elevation_min=-5,
        elevation_max=60,
        grid=grid,
    )
    assert window.columns is None  # two strips with a seam is not worth it
    assert window.rows is not None


def test_manual_window_uses_the_typed_numbers() -> None:
    grid = _pv_grid()
    window = bounds.manual_window(
        azimuth_min=120, azimuth_max=200, elevation_min=0, elevation_max=40, grid=grid
    )
    assert window.columns is not None
    start, end = window.columns
    assert 23 <= start <= 25 and 39 <= end <= 41
    rows = window.rows
    assert rows is not None


def test_window_for_dispatches_on_the_mode() -> None:
    grid = _pv_grid()
    extent = bounds.measure(_fill(grid, range(120, 300, 5), 30))
    manual = {
        "azimuth_min": 120,
        "azimuth_max": 200,
        "elevation_min": 0,
        "elevation_max": 40,
    }
    assert not bounds.window_for("off", extent=extent, latitude=BERLIN, grid=grid).crops
    assert bounds.window_for(
        "manual", extent=extent, latitude=BERLIN, grid=grid, manual=manual
    ).columns == bounds.manual_window(grid=grid, **manual).columns
    assert bounds.window_for(
        "auto", extent=extent, latitude=BERLIN, grid=grid
    ).columns is not None


def test_arc_ending_at_360_is_not_folded_onto_the_start() -> None:
    """The reviewer's blocker: 90..360 mapped to columns (89, 1) and crashed."""
    grid = _pv_grid()  # 0..360, bin 5
    columns = bounds._cells_between(grid, 90, 360)
    assert columns is not None
    assert columns[0] < columns[1]
    window = bounds.manual_window(
        azimuth_min=90, azimuth_max=360, elevation_min=-5, elevation_max=60, grid=grid
    )
    assert window.columns is not None
    assert window.columns[1] > window.columns[0]


def test_arc_wider_than_a_wrapping_grid_means_no_crop() -> None:
    """A grid running over north with the sun path across it: leave it whole."""
    grid = Grid(
        azimuth_min=300,
        azimuth_span=120,
        elevation_min=-5,
        elevation_max=90,
        cell_size=5,
    )
    assert bounds._cells_between(grid, 45, 315) is None
    extent = bounds.measure(_fill(grid, range(305, 360, 5), 20))
    assert extent is not None
    window = bounds.auto_window(extent=extent, latitude=BERLIN, grid=grid)
    assert window.columns is None  # no inverted range, no crash


def test_arc_covering_a_short_grid_means_no_crop() -> None:
    """The sun path covers the whole grid: cropping to it would hide nothing."""
    grid = Grid(
        azimuth_min=100,
        azimuth_span=100,
        elevation_min=-5,
        elevation_max=90,
        cell_size=5,
    )
    assert bounds._cells_between(grid, 45, 315) is None


def test_manual_without_values_is_no_crop_not_auto() -> None:
    grid = _pv_grid()
    extent = bounds.measure(_fill(grid, range(120, 300, 5), 30))
    window = bounds.window_for(
        "manual", extent=extent, latitude=BERLIN, grid=grid, manual=None
    )
    assert not window.crops


def test_sun_arc_is_rotated_on_the_southern_hemisphere() -> None:
    """Astral says the sun runs over north there: -34 gives 241..119."""
    south = bounds.sun_arc(-34.0)
    assert south is not None
    span = (south.azimuth_max - south.azimuth_min) % 360
    # over north means the arc wraps: its complementary gap is small
    assert 360 - span < 150
    assert 235 <= south.azimuth_min <= 245
    assert 115 <= south.azimuth_max <= 125
    # the southern arc is the northern one rotated by 180 degrees
    north = bounds.sun_arc(34.0)
    assert north is not None
    assert (north.azimuth_min + 180) % 360 == south.azimuth_min


def test_the_grid_anchor_follows_the_hemisphere() -> None:
    """The full circle starts opposite the noon sun, so the arc is not on the seam."""
    assert bounds.azimuth_anchor(BERLIN) == 0
    assert bounds.azimuth_anchor(-33.87) == 180
    assert bounds.azimuth_anchor(0.0) == 0
    # equal bounds mean the full circle, whichever end it starts at
    assert Grid.from_bounds(
        azimuth_min=180, azimuth_max=180, elevation_min=-90, cell_size=1
    ).azimuth_span == 360


def test_sun_window_shows_the_astronomical_day() -> None:
    grid = _pv_grid()
    window = bounds.window_for(
        "sun", extent=None, latitude=BERLIN, grid=grid, manual=None
    )
    assert window.columns is not None
    assert window.rows is not None
    # day only: the bottom row is the horizon, not the grid's own bottom
    assert grid.elevation_min + window.rows[0] * grid.cell_size >= -grid.cell_size


def test_sun_window_crops_even_a_night_sensor() -> None:
    """Someone who asks for the sun path may hide the night band on purpose."""
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=5
    )
    heatmap = _fill(grid, range(0, 360, 10), 20)
    night = _fill(grid, range(0, 360, 10), -20)
    for index, value in enumerate(night.maxima):
        if value != NO_VALUE:
            heatmap.maxima[index] = value
            heatmap.counts[index] = 1
    extent = bounds.measure(heatmap)
    assert extent is not None and not extent.is_pv
    assert bounds.window_for(
        "sun", extent=extent, latitude=BERLIN, grid=grid, manual=None
    ).columns is not None


def test_the_arc_gives_up_near_the_polar_circles() -> None:
    """From ~62 degrees the grazing moments set the extremes; the formula can't."""
    assert bounds.sun_arc(64) is None
    assert bounds.sun_arc(-64) is None
    assert bounds.sun_arc(62.5) is None
    # and it still works south of that
    assert bounds.sun_arc(60) is not None


def test_a_southern_sun_window_crops_rows_but_not_columns() -> None:
    """The mirrored arc wraps over north, so the default grid keeps its width."""
    grid = _pv_grid()  # 0..360, so the arc 238..122 covers two strips
    window = bounds.window_for(
        "sun", extent=None, latitude=-34.0, grid=grid, manual=None
    )
    assert window.columns is None
    assert window.rows is not None


def test_an_anchored_southern_grid_crops_the_sun_window() -> None:
    """On a grid that starts at south the mirrored arc is one straight run."""
    grid = Grid.from_bounds(
        azimuth_min=180, azimuth_max=180, elevation_min=-90, cell_size=5
    )
    window = bounds.window_for(
        "sun", extent=None, latitude=-34.0, grid=grid, manual=None
    )
    assert window.columns is not None
    assert window.rows is not None


def test_window_details_describes_degrees_and_cells() -> None:
    grid = _pv_grid()  # 0..360, bin 5, 72x19 rows
    full = bounds.window_details(grid, bounds.Window())
    assert full["azimuth_min"] == 0 and full["azimuth_max"] == 360
    assert full["columns"] == grid.columns and full["rows"] == grid.rows
    assert full["cropped"] is False

    window = bounds.manual_window(
        azimuth_min=120, azimuth_max=200, elevation_min=0, elevation_max=40, grid=grid
    )
    details = bounds.window_details(grid, window)
    assert details["cropped"] is True
    assert details["columns"] < grid.columns
    assert details["rows"] < grid.rows
    assert details["azimuth_min"] == 115  # one cell of slack each side
    assert details["elevation_max"] >= 40


def test_window_details_reports_a_restricted_grid_without_crop() -> None:
    """crop off shows the grid, and a grid may be an arc rather than 0..360."""
    grid = Grid(
        azimuth_min=300,
        azimuth_span=120,
        elevation_min=-5,
        elevation_max=90,
        cell_size=5,
    )
    details = bounds.window_details(grid, bounds.Window())
    assert details["azimuth_min"] == 300
    assert details["azimuth_max"] == 60
    assert details["columns"] == grid.columns
    assert details["rows"] == grid.rows


def test_window_details_of_a_window_that_ends_at_the_circle() -> None:
    grid = _pv_grid()
    window = bounds.manual_window(
        azimuth_min=300, azimuth_max=360, elevation_min=0, elevation_max=40, grid=grid
    )
    details = bounds.window_details(grid, window)
    assert details["azimuth_max"] == 360  # not 0, which the modulo would give


def test_the_classification_is_reproducible_from_the_published_counts() -> None:
    """A rounded share can land on the threshold and contradict the verdict.

    51 of 1021 cells below the night level is 0.049951, which rounds to 0.05 -
    a reader recomputing "share < NIGHT_SHARE" from that would claim the opposite
    of `is_pv`. The counts are published so that cannot happen.
    """
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-90, elevation_max=90,
            cell_size=1
    )
    cells = [(azimuth, -30, 200) for azimuth in range(51)]
    cells += [(azimuth, 30, 500) for azimuth in range(360)]
    cells += [(azimuth, 31, 500) for azimuth in range(360)]
    cells += [(azimuth, 32, 500) for azimuth in range(250)]
    extent = bounds.measure(_heatmap(*cells, grid=grid))
    assert extent is not None

    published = extent.as_dict()
    assert published["used_cells"] == 1021
    assert published["night_cells"] == 51
    assert published["night_share"] == 0.05  # the rounding, not the truth
    assert published["is_pv"] is True
    assert (published["night_cells"] / published["used_cells"]) < bounds.NIGHT_SHARE


def test_window_details_clamps_a_narrow_final_column_to_the_grid_arc() -> None:
    """A span that is not divisible by the bin has a narrower last column."""
    grid = Grid(
        azimuth_min=0,
        azimuth_span=10,
        elevation_min=0,
        elevation_max=90,
        cell_size=3,
    )
    details = bounds.window_details(grid, bounds.Window(columns=(3, 3)))

    assert details["azimuth_min"] == 9
    assert details["azimuth_max"] == 10
    assert details["columns"] == 1
