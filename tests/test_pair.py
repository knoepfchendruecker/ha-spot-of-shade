"""Tests for the presentation-only pair grid."""

from __future__ import annotations

import pytest
from spot_of_shade.bounds import Window
from spot_of_shade.heatmap import NO_VALUE, Grid
from spot_of_shade.pair import (
    PairError,
    location_mismatch,
    location_tolerance,
    remap_into,
    union_grid,
    union_window,
    window_reference,
)


def grid(
    *,
    azimuth_min: int = 0,
    azimuth_max: int = 360,
    elevation_min: int = -10,
    cell_size: int = 2,
) -> Grid:
    return Grid.from_bounds(
        azimuth_min=azimuth_min,
        azimuth_max=azimuth_max,
        elevation_min=elevation_min,
        cell_size=cell_size,
        elevation_max=90,
    )


def test_same_grids_union_to_themselves() -> None:
    first = grid()
    union = union_grid(first, first)
    assert union == first


def test_different_elevation_bounds_union_to_the_lowest_floor() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    union = union_grid(first, second)
    assert union.elevation_min == -90
    assert union.elevation_max == 90
    assert union.cell_size == 2
    assert union.columns == 180
    assert union.rows == 91


def test_azimuth_arcs_union_over_the_wrap() -> None:
    first = grid(azimuth_min=300, azimuth_max=60)
    second = grid(azimuth_min=30, azimuth_max=120)
    union = union_grid(first, second)
    assert union.azimuth_min == 300
    assert union.azimuth_span == 180
    assert union.columns == 90
    # every cell of both sources is inside the union
    for source in (first, second):
        for azimuth in range(source.azimuth_min, source.azimuth_min + 360, 30):
            if (azimuth - source.azimuth_min) % 360 >= source.azimuth_span:
                continue
            index = union.cell(azimuth, 10)
            assert index is not None


def test_disjoint_arcs_keep_a_gap_in_the_hull() -> None:
    first = grid(azimuth_min=0, azimuth_max=60)
    second = grid(azimuth_min=180, azimuth_max=240)
    union = union_grid(first, second)
    assert union.azimuth_span == 240
    assert union.cell(30, 10) is not None
    assert union.cell(210, 10) is not None
    assert union.cell(120, 10) is None


def test_full_circle_wins_over_any_arc() -> None:
    full = grid()
    arc = grid(azimuth_min=30, azimuth_max=120)
    union = union_grid(full, arc)
    assert union.azimuth_min == full.azimuth_min
    assert union.azimuth_span == 360


def test_cell_size_mismatch_is_refused() -> None:
    with pytest.raises(PairError) as err:
        union_grid(grid(cell_size=1), grid(cell_size=2))
    assert err.value.code == "grid_mismatch"


def test_shifted_cell_lattice_is_refused() -> None:
    with pytest.raises(PairError) as err:
        union_grid(grid(azimuth_min=0), grid(azimuth_min=1))
    assert err.value.code == "grid_mismatch"
    with pytest.raises(PairError) as err:
        union_grid(grid(elevation_min=-10), grid(elevation_min=-9))
    assert err.value.code == "grid_mismatch"


def test_remap_into_places_cells_and_leaves_the_rest_unseen() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    union = union_grid(first, second)
    maxima = [NO_VALUE] * first.size
    counts = [0] * first.size
    source = first.cell(180, 30)
    assert source is not None
    maxima[source] = 1200
    counts[source] = 3
    mapped_maxima, mapped_counts = remap_into(first, maxima, counts, union)
    target = union.cell(180, 30)
    assert target is not None
    assert mapped_maxima[target] == 1200
    assert mapped_counts[target] == 3
    assert sum(mapped_counts) == 3
    assert mapped_maxima.count(NO_VALUE) == union.size - 1


def test_union_window_is_the_bounding_box_of_both_windows() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    union = union_grid(first, second)
    first_window = Window(columns=(10, 20), rows=(4, 20))
    second_window = Window(columns=(5, 15), rows=(10, 30))
    window = union_window(first, first_window, second, second_window, union)
    assert window.columns == (5, 20)
    # the first grid starts 40 rows above the union floor
    assert window.rows == (10, 60)
    # a full axis on either side opens that axis completely
    full = union_window(first, Window(), second, second_window, union)
    assert full.columns is None
    assert full.rows == (10, 90)


def test_union_window_maps_elevation_offsets() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    union = union_grid(first, second)
    # first row 0 is -10 degrees, which is row 40 on the union grid
    window = union_window(
        first,
        Window(columns=None, rows=(0, 5)),
        second,
        Window(columns=None, rows=(40, 45)),
        union,
    )
    assert window.rows == (40, 45)


def test_window_reference_ignores_cells_outside_the_window() -> None:
    first = grid(elevation_min=-10)
    maxima = [NO_VALUE] * first.size
    counts = [0] * first.size
    inside = first.cell(180, 30)
    outside = first.cell(180, 80)
    assert inside is not None and outside is not None
    maxima[inside] = 500
    maxima[outside] = 900
    counts[inside] = 1
    counts[outside] = 1
    row_inside = inside // first.columns
    row_outside = outside // first.columns
    assert window_reference(
        maxima, first, (0, first.columns - 1), (row_inside, row_inside)
    ) == 500
    assert window_reference(
        maxima, first, (0, first.columns - 1), (row_outside, row_outside)
    ) == 900
    assert window_reference(
        maxima, first, (0, first.columns - 1), (0, 0)
    ) == NO_VALUE


def test_location_tolerance_scales_with_the_cell_size() -> None:
    assert location_tolerance(1) == pytest.approx(0.01)
    assert location_tolerance(5) == pytest.approx(0.05)
    assert not location_mismatch((52.46, 13.32), (52.46, 13.32), 1)
    assert not location_mismatch((52.46, 13.32), (52.469, 13.32), 1)
    assert location_mismatch((52.46, 13.32), (52.471, 13.32), 1)
    assert not location_mismatch((52.46, 13.32), (52.46, 13.329), 1)
    assert location_mismatch((52.46, 13.32), (52.46, 13.331), 1)
    # longitude wraps at the date line
    assert not location_mismatch((0.0, 179.995), (0.0, -179.995), 1)
    # a coarse grid tolerates a wider offset
    assert not location_mismatch((52.46, 13.32), (52.50, 13.32), 5)
    assert location_mismatch((52.46, 13.32), (52.52, 13.32), 5)


def test_full_circle_with_a_wrapping_arc_keeps_both_orders() -> None:
    full = grid(cell_size=2)
    arc = grid(azimuth_min=350, azimuth_max=10, cell_size=2)
    for first, second in ((full, arc), (arc, full)):
        union = union_grid(first, second)
        assert union.azimuth_min == 0
        assert union.azimuth_span == 360
        assert union.columns == 180
        # the arc's cells wrap around the anchor: 0 degrees is column 0,
        # 355 degrees is column 177, and no cell is dropped
        maxima = [NO_VALUE] * arc.size
        counts = [0] * arc.size
        for azimuth, watt in ((0, 100), (355, 200), (5, 300)):
            index = arc.cell(azimuth, 10)
            assert index is not None
            maxima[index] = watt
            counts[index] = 1
        mapped_maxima, mapped_counts = remap_into(arc, maxima, counts, union)
        assert sum(mapped_counts) == 3
        for azimuth, watt in ((0, 100), (355, 200), (5, 300)):
            target = union.cell(azimuth, 10)
            assert target is not None
            assert mapped_maxima[target] == watt


def test_two_arcs_covering_the_circle_union_to_a_full_circle() -> None:
    first = grid(azimuth_min=200, azimuth_max=40, cell_size=5)
    second = grid(azimuth_min=30, azimuth_max=230, cell_size=5)
    union = union_grid(first, second)
    assert union.azimuth_span == 360
    assert union.columns == 72
    maxima = [NO_VALUE] * second.size
    counts = [0] * second.size
    index = second.cell(220, 10)
    assert index is not None
    maxima[index] = 450
    counts[index] = 1
    mapped_maxima, mapped_counts = remap_into(second, maxima, counts, union)
    target = union.cell(220, 10)
    assert target is not None
    assert mapped_maxima[target] == 450
    assert sum(mapped_counts) == 1


def test_union_window_on_a_full_circle_wraps_to_the_whole_axis() -> None:
    full = grid(cell_size=2)
    arc = grid(azimuth_min=350, azimuth_max=10, cell_size=2)
    union = union_grid(full, arc)
    # the arc window crosses the anchor: 4..7 maps to columns 179..182
    window = union_window(
        full,
        Window(columns=None, rows=(0, 10)),
        arc,
        Window(columns=(4, 7), rows=(0, 10)),
        union,
    )
    assert window.columns is None
    assert window.rows == (0, 10)
