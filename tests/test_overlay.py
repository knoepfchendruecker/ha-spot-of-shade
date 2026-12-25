"""Tests for the shared overlay helpers."""

from __future__ import annotations

import pytest
from spot_of_shade.bounds import Window
from spot_of_shade.heatmap import NO_VALUE, Grid
from spot_of_shade.overlay import OverlayError, remap_into, union_grids, union_window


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


def test_union_grids_needs_at_least_two_grids() -> None:
    with pytest.raises(OverlayError) as err:
        union_grids([grid()])
    assert err.value.code == "grid_mismatch"


def test_union_window_rejects_mismatched_lengths() -> None:
    only = grid()
    with pytest.raises(OverlayError) as err:
        union_window([only], [Window()], only)
    assert err.value.code == "grid_mismatch"


def test_remap_into_ignores_cells_outside_a_smaller_union() -> None:
    source = grid(elevation_min=-90, cell_size=5)
    union = grid(azimuth_max=60, cell_size=5)
    maxima = [NO_VALUE] * source.size
    counts = [0] * source.size
    below = source.cell(30, -85)
    outside_azimuth = source.cell(180, 30)
    inside = source.cell(30, 30)
    assert below is not None and outside_azimuth is not None and inside is not None
    for index, value in ((below, 10), (outside_azimuth, 20), (inside, 30)):
        maxima[index] = value
        counts[index] = 1
    mapped_maxima, mapped_counts = remap_into(source, maxima, counts, union)
    assert sum(mapped_counts) == 1
    target = union.cell(30, 30)
    assert target is not None
    assert mapped_maxima[target] == 30
    assert mapped_counts[target] == 1
