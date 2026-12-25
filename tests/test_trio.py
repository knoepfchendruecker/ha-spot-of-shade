"""Tests for the presentation-only trio grid."""

from __future__ import annotations

import pytest
from spot_of_shade.bounds import Window
from spot_of_shade.heatmap import NO_VALUE, Grid
from spot_of_shade.trio import (
    TrioError,
    locations_mismatch,
    remap_into,
    union_grids,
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


def test_three_grids_union_to_the_common_extent() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    third = grid(elevation_min=-30)
    union = union_grids([first, second, third])
    assert union.elevation_min == -90
    assert union.elevation_max == 90
    assert union.cell_size == 2
    assert union.columns == 180
    assert union.rows == 91


def test_three_arcs_union_over_the_wrap() -> None:
    first = grid(azimuth_min=300, azimuth_max=60)
    second = grid(azimuth_min=30, azimuth_max=120)
    third = grid(azimuth_min=100, azimuth_max=200)
    union = union_grids([first, second, third])
    assert union.azimuth_min == 300
    assert union.azimuth_span == 260
    assert union.cell(10, 10) is not None
    assert union.cell(150, 10) is not None


def test_a_full_circle_among_three_wins() -> None:
    full = grid(azimuth_min=0)
    arc1 = grid(azimuth_min=30, azimuth_max=120)
    arc2 = grid(azimuth_min=200, azimuth_max=280)
    union = union_grids([arc1, full, arc2])
    assert union.azimuth_min == 0
    assert union.azimuth_span == 360


def test_second_cell_size_mismatch_is_refused() -> None:
    with pytest.raises(TrioError) as err:
        union_grids([grid(cell_size=1), grid(cell_size=1), grid(cell_size=2)])
    assert err.value.code == "grid_mismatch"


def test_shifted_lattice_in_third_grid_is_refused() -> None:
    with pytest.raises(TrioError) as err:
        union_grids(
            [grid(azimuth_min=0), grid(azimuth_min=0), grid(azimuth_min=1)]
        )
    assert err.value.code == "grid_mismatch"


def test_remap_into_places_third_channel_cells() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    third = grid(elevation_min=-30)
    union = union_grids([first, second, third])
    maxima = [NO_VALUE] * third.size
    counts = [0] * third.size
    source = third.cell(180, 30)
    assert source is not None
    maxima[source] = 700
    counts[source] = 2
    mapped_maxima, mapped_counts = remap_into(third, maxima, counts, union)
    target = union.cell(180, 30)
    assert target is not None
    assert mapped_maxima[target] == 700
    assert mapped_counts[target] == 2
    assert sum(mapped_counts) == 2


def test_union_window_covers_all_three_windows() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    third = grid(elevation_min=-30)
    union = union_grids([first, second, third])
    window = union_window(
        [first, second, third],
        [
            Window(columns=(10, 20), rows=(4, 20)),
            Window(columns=(5, 15), rows=(10, 30)),
            Window(columns=(0, 30), rows=(8, 12)),
        ],
        union,
    )
    assert window.columns == (0, 30)
    assert window.rows == (10, 60)


def test_union_window_opens_a_full_axis_and_wraps() -> None:
    first = grid(elevation_min=-10)
    second = grid(elevation_min=-90)
    third = grid(elevation_min=-30)
    union = union_grids([first, second, third])
    full = union_window(
        [first, second, third],
        [Window(), Window(columns=(0, 4), rows=(0, 10)), Window()],
        union,
    )
    assert full.columns is None
    assert full.rows is None
    # a full-circle grid in the union opens columns when a wrapped window
    # crosses the anchor
    arc = grid(azimuth_min=350, azimuth_max=10)
    full_grid = grid(azimuth_min=0)
    union2 = union_grids([full_grid, arc, full_grid])
    wrapped = union_window(
        [full_grid, arc, full_grid],
        [
            Window(columns=None, rows=(0, 10)),
            Window(columns=(4, 7), rows=(0, 10)),
            Window(),
        ],
        union2,
    )
    assert wrapped.columns is None


def test_window_reference_still_ignores_outside_cells() -> None:
    first = grid()
    values = [NO_VALUE] * first.size
    inside = first.cell(180, 30)
    outside = first.cell(180, 80)
    assert inside is not None and outside is not None
    values[inside] = 200
    values[outside] = 900
    assert (
        window_reference(
            values,
            first,
            (0, first.columns - 1),
            (inside // first.columns, inside // first.columns),
        )
        == 200
    )


def test_locations_mismatch_checks_every_pair() -> None:
    base = (52.46, 13.32)
    near = (52.475, 13.32)
    far = (52.445, 13.32)
    assert not locations_mismatch([base, near, near], 2)
    assert locations_mismatch([base, near, far], 2)


def test_fewer_than_three_grids_are_refused() -> None:
    with pytest.raises(TrioError) as err:
        union_grids([grid(), grid()])
    assert err.value.code == "grid_mismatch"


def test_union_window_requires_three_grids_and_windows() -> None:
    union = grid()
    with pytest.raises(TrioError) as err:
        union_window([grid(), grid(), grid()], [Window(), Window()], union)
    assert err.value.code == "grid_mismatch"
