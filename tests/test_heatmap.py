"""Tests for grid geometry, binning and rendering."""

from __future__ import annotations

import pytest
from spot_of_shade.heatmap import NO_VALUE, Grid, Heatmap, round_degrees


def test_a_value_above_the_catalogued_maximum_is_rejected() -> None:
    """The storage limit discards a value; it is never clamped or counted."""
    from spot_of_shade.heatmap import MAX_VALUE

    grid = Grid(
        azimuth_min=0,
        azimuth_span=10,
        elevation_min=0,
        elevation_max=10,
        cell_size=1,
    )
    heatmap = Heatmap.empty(grid)
    index = grid.cell(5, 5)
    assert index is not None
    assert heatmap.add(5, 5, float(MAX_VALUE) * 3) is False
    assert heatmap.maxima[index] == NO_VALUE
    assert heatmap.counts[index] == 0
    assert heatmap.add(5, 5, MAX_VALUE) is True
    assert heatmap.maxima[index] == MAX_VALUE
    assert heatmap.counts[index] == 1


def test_round_watt_rounds_halves_away_from_zero() -> None:
    from spot_of_shade.heatmap import round_watt

    assert round_watt(0.5) == 1
    assert round_watt(1.5) == 2
    assert round_watt(2.5) == 3
    assert round_watt(3.5) == 4
    assert round_watt(-0.5) == -1
    assert round_watt(-2.5) == -3
    assert round_watt(2.49) == 2


def test_saturation_still_accepts_measurements() -> None:
    from spot_of_shade.heatmap import MAX_COUNT

    grid = Grid(
        azimuth_min=0,
        azimuth_span=10,
        elevation_min=0,
        elevation_max=10,
        cell_size=1,
    )
    heatmap = Heatmap.empty(grid)
    index = grid.cell(5, 5)
    assert index is not None
    assert heatmap.add(5, 5, 400) is True
    heatmap.counts[index] = MAX_COUNT
    # Same/lower value: count stays saturated, but the measurement is accepted.
    assert heatmap.add(5, 5, 300) is True
    assert heatmap.maxima[index] == 400
    assert heatmap.counts[index] == MAX_COUNT
    # A higher value still raises the maximum.
    assert heatmap.add(5, 5, 500) is True
    assert heatmap.maxima[index] == 500


def test_round_degrees_halves_away_from_zero() -> None:
    assert round_degrees(359.4) == 359
    assert round_degrees(359.5) == 360
    assert round_degrees(-0.5) == -1
    assert round_degrees(-4.5) == -5
    assert round_degrees(12.49) == 12


def test_default_grid_is_360_by_96() -> None:
    grid = Grid()
    assert grid.columns == 360
    assert grid.rows == 96
    assert grid.size == 34_560


def test_grid_columns_and_rows_per_cell_size() -> None:
    assert Grid(cell_size=2).columns == 180
    assert Grid(cell_size=2).rows == 48
    assert Grid(cell_size=5).columns == 72
    assert Grid(cell_size=5).rows == 20
    assert Grid(cell_size=3).columns == 120
    assert Grid(cell_size=3).rows == 32


def test_deeper_elevation_window_is_higher_image() -> None:
    shallow = Grid(elevation_min=-5)
    deep = Grid(elevation_min=-90)
    assert deep.rows == 181
    assert deep.rows > shallow.rows


def test_from_bounds_full_circle_and_wrap() -> None:
    assert Grid.from_bounds(
        azimuth_min=0, azimuth_max=360, elevation_min=-5, cell_size=1
    ) == Grid()
    wrapped = Grid.from_bounds(
        azimuth_min=300, azimuth_max=60, elevation_min=-5, cell_size=1
    )
    assert wrapped.azimuth_span == 120
    assert wrapped.columns == 120
    assert wrapped.azimuth_max == 60


def test_cell_maps_degrees_to_flat_index() -> None:
    grid = Grid()
    assert grid.cell(0, -5) == 0
    assert grid.cell(359.4, 89.4) == 94 * 360 + 359
    # 359.6 rounds up to 360, which wraps to 0
    assert grid.cell(359.6, 0) == 5 * 360
    assert grid.cell(180, 90) == 95 * 360 + 180


def test_cell_rejects_positions_outside_the_window() -> None:
    grid = Grid(elevation_min=-5)
    assert grid.cell(100, -5.6) is None
    assert grid.cell(100, 90.6) is None
    wrapped = Grid.from_bounds(
        azimuth_min=90, azimuth_max=270, elevation_min=-5, cell_size=1
    )
    assert wrapped.cell(90, 10) is not None
    assert wrapped.cell(270, 10) is None
    assert wrapped.cell(0, 10) is None
    assert wrapped.cell(269.4, 10) is not None


def test_coordinates_stays_inside_the_cell() -> None:
    grid = Grid()
    index = grid.cell(180, 20)
    assert index is not None
    azimuth, elevation = grid.coordinates(index)
    assert azimuth == 180
    assert elevation == 20
    assert grid.cell(azimuth, elevation) == index

    bin2 = Grid(cell_size=2)
    index = bin2.cell(180, 20)
    azimuth, elevation = bin2.coordinates(index)
    assert (azimuth, elevation) == (180.5, 19.5)
    assert bin2.cell(azimuth, elevation) == index


def test_invalid_geometry_is_rejected() -> None:
    with pytest.raises(ValueError):
        Grid(azimuth_min=360)
    with pytest.raises(ValueError):
        Grid(azimuth_span=0)
    with pytest.raises(ValueError):
        Grid(cell_size=0)
    with pytest.raises(ValueError):
        Grid(cell_size=6)
    with pytest.raises(ValueError):
        Grid(elevation_min=90)


def test_add_keeps_maximum_and_counts_every_sample() -> None:
    heatmap = Heatmap.empty(Grid())
    assert heatmap.add(180, 20, 400) is True
    assert heatmap.add(180, 20, 120) is True  # count changes
    assert heatmap.maxima[heatmap.grid.cell(180, 20)] == 400
    assert heatmap.counts[heatmap.grid.cell(180, 20)] == 2
    assert heatmap.add(180, -30, 999) is False  # outside the window
    assert heatmap.filled_cells == 1
    assert heatmap.sample_count == 2
    assert heatmap.reference == 400


def test_negative_measurements_are_stored_as_zero() -> None:
    heatmap = Heatmap.empty(Grid())
    heatmap.add(180, 20, -350)
    index = heatmap.grid.cell(180, 20)
    assert heatmap.maxima[index] == 0
    assert heatmap.counts[index] == 1


def pixel_index(heatmap: Heatmap, azimuth: float, elevation: float) -> int:
    """Index of a sun position inside the rendered image (rows flipped)."""
    cell = heatmap.grid.cell(azimuth, elevation)
    assert cell is not None
    row, column = divmod(cell, heatmap.grid.columns)
    return (heatmap.grid.rows - 1 - row) * heatmap.grid.columns + column


def test_brightness_is_normalised_to_reference() -> None:
    grid = Grid()
    heatmap = Heatmap.empty(grid)
    heatmap.add(180, 20, 1000)
    heatmap.add(90, 40, 500)
    pixels = heatmap.brightness()
    assert pixels[pixel_index(heatmap, 180, 20)] == 255
    assert pixels[pixel_index(heatmap, 90, 40)] == 128
    assert pixels[pixel_index(heatmap, 0, 0)] == 0


def test_brightness_rounds_halves_up() -> None:
    """A half grey level follows the half-away-from-zero rule like watts."""
    heatmap = Heatmap.empty(Grid())
    heatmap.add(180, 20, 510)
    heatmap.add(90, 40, 101)  # 255 * 101 / 510 = 50.5
    pixels = heatmap.brightness()
    assert pixels[pixel_index(heatmap, 90, 40)] == 51


def test_brightness_rows_are_flipped() -> None:
    grid = Grid()
    heatmap = Heatmap.empty(grid)
    heatmap.add(180, 90, 500)  # zenith
    pixels = heatmap.brightness()
    assert pixel_index(heatmap, 180, 90) == 180  # top image row, column 180
    assert pixels[180] == 255
    assert pixels[-1] == 0


def test_measured_zero_is_visible_but_low() -> None:
    heatmap = Heatmap.empty(Grid())
    heatmap.add(180, 20, 0)
    heatmap.add(180, 30, 800)
    pixels = heatmap.brightness()
    assert pixels[pixel_index(heatmap, 180, 20)] == 1


def test_all_black_without_data() -> None:
    heatmap = Heatmap.empty(Grid())
    assert set(heatmap.brightness()) == {0}
    assert heatmap.reference == NO_VALUE


def test_reset_forgets_everything() -> None:
    heatmap = Heatmap.empty(Grid())
    heatmap.add(180, 20, 100)
    assert heatmap.reset() is True
    assert heatmap.filled_cells == 0
    assert heatmap.reset() is False


def test_remap_to_coarser_grid_merges_max_and_counts() -> None:
    fine = Heatmap.empty(Grid())
    fine.add(180, 20, 300)
    fine.add(181, 21, 500)
    coarse = fine.remap(Grid(cell_size=3))
    assert coarse.filled_cells >= 1
    assert coarse.reference == 500
    assert coarse.sample_count == 2


def test_remap_to_finer_grid_does_not_duplicate() -> None:
    coarse = Heatmap.empty(Grid(cell_size=5))
    coarse.add(180, 20, 400)
    fine = coarse.remap(Grid())
    assert fine.filled_cells == 1
    assert fine.sample_count == 1


def test_remap_drops_cells_outside_new_bounds() -> None:
    heatmap = Heatmap.empty(Grid())
    heatmap.add(10, 20, 300)
    heatmap.add(200, 20, 500)
    narrow = heatmap.remap(
        Grid.from_bounds(
            azimuth_min=90, azimuth_max=270, elevation_min=-5, cell_size=1
        )
    )
    assert narrow.reference == 500
    assert narrow.sample_count == 1


def test_export_rows_round_trip() -> None:
    heatmap = Heatmap.empty(Grid())
    heatmap.add(180, 20, 420)
    rows = list(heatmap.export_rows())
    assert len(rows) == 1
    azimuth, elevation, watt, count = rows[0]
    assert 179 <= azimuth <= 181
    assert 20 <= elevation <= 21
    assert watt == 420
    assert count == 1


def test_export_round_trip_keeps_every_cell() -> None:
    """Export → import must land in the same cell, not the neighbour."""
    grid = Grid.from_bounds(
        azimuth_min=350, azimuth_max=20, elevation_min=-10, cell_size=2
    )
    heatmap = Heatmap.empty(grid)
    for index in range(0, grid.size, 37):
        azimuth, elevation = grid.coordinates(index)
        heatmap.add(azimuth, elevation, 100 + index % 500)
        heatmap.add(azimuth, elevation, 50)
    heatmap.add(359.6, -9.4, 999)

    restored = Heatmap.empty(grid)
    for azimuth, elevation, watt, count in heatmap.export_rows():
        restored.add(azimuth, elevation, watt)
        for _ in range(count - 1):
            restored.add(azimuth, elevation, watt)

    assert restored.maxima == heatmap.maxima
    assert restored.counts == heatmap.counts


def test_partial_last_column_survives_a_regrid() -> None:
    """A short arc with wide bins has a partial column; its cell must not vanish."""
    for span in (1, 2, 4):
        for cell_size in (1, 2, 3, 5):
            grid = Grid.from_bounds(
                azimuth_min=10,
                azimuth_max=10 + span,
                elevation_min=-5,
                cell_size=cell_size,
            )
            heatmap = Heatmap.empty(grid)
            heatmap.add(*grid.coordinates(grid.size - 1), 400)
            assert heatmap.filled_cells == 1, (span, cell_size)

            finer = Grid.from_bounds(
                azimuth_min=10,
                azimuth_max=10 + span,
                elevation_min=-5,
                cell_size=1,
            )
            assert heatmap.remap(finer).filled_cells == 1, (span, cell_size)


def test_all_zero_heatmap_still_marks_measured_cells() -> None:
    heatmap = Heatmap.empty(Grid())
    heatmap.add(180, 20, 0)

    pixels = heatmap.brightness()
    assert pixels[pixel_index(heatmap, 180, 20)] == 1
    assert set(pixels) == {0, 1}


def test_non_finite_measurements_are_rejected() -> None:
    heatmap = Heatmap.empty(Grid())
    assert heatmap.add(float("nan"), 20, 100) is False
    assert heatmap.add(180, float("inf"), 100) is False
    assert heatmap.add(180, 20, float("nan")) is False
    assert heatmap.add(180, 20, float("-inf")) is False
    assert heatmap.filled_cells == 0


def test_inconsistent_arrays_are_rejected() -> None:
    grid = Grid(cell_size=5)
    with pytest.raises(ValueError):
        Heatmap.from_arrays(
            grid,
            [NO_VALUE] + [-1] * (grid.size - 1),
            [3] + [0] * (grid.size - 1),
        )
    with pytest.raises(ValueError):
        Heatmap.from_arrays(
            grid,
            [100] + [-1] * (grid.size - 1),
            [0] * grid.size,
        )


def test_coordinates_always_map_back_into_their_cell() -> None:
    """Rounding is half away from zero - the point must survive it."""
    for cell_size in (1, 2, 3, 4, 5):
        for bounds in ((0, 360), (350, 20), (90, 92), (10, 11), (0, 1)):
            grid = Grid.from_bounds(
                azimuth_min=bounds[0],
                azimuth_max=bounds[1],
                elevation_min=-5,
                cell_size=cell_size,
            )
            for index in range(0, grid.size, max(1, grid.size // 53)):
                assert grid.cell(*grid.coordinates(index)) == index, (
                    cell_size,
                    bounds,
                    index,
                )


def test_regrid_keeps_cells_in_place() -> None:
    """Same grid in and out must not move a single cell."""
    for cell_size in (1, 2, 3, 5):
        grid = Grid(cell_size=cell_size)
        heatmap = Heatmap.empty(grid)
        for index in range(0, grid.size, max(1, grid.size // 41)):
            azimuth, elevation = grid.coordinates(index)
            heatmap.add(azimuth, elevation, 100 + index % 700)

        again = heatmap.remap(Grid(cell_size=cell_size))
        assert again.maxima == heatmap.maxima, cell_size
        assert again.counts == heatmap.counts, cell_size


def test_export_round_trip_across_bin_widths() -> None:
    for cell_size in (1, 3, 5):
        for bounds in ((0, 360), (350, 20), (10, 12)):
            grid = Grid.from_bounds(
                azimuth_min=bounds[0],
                azimuth_max=bounds[1],
                elevation_min=-20,
                cell_size=cell_size,
            )
            heatmap = Heatmap.empty(grid)
            for index in range(0, grid.size, max(1, grid.size // 31)):
                azimuth, elevation = grid.coordinates(index)
                heatmap.add(azimuth, elevation, 200 + index % 300)

            restored = Heatmap.empty(grid)
            for azimuth, elevation, watt, _count in heatmap.export_rows():
                restored.add(azimuth, elevation, watt)

            assert restored.maxima == heatmap.maxima, (cell_size, bounds)


def test_cells_are_typed_arrays() -> None:
    from array import array

    heatmap = Heatmap.empty(Grid())
    assert isinstance(heatmap.maxima, array)
    assert isinstance(heatmap.counts, array)
    assert heatmap.maxima.typecode == "q"
    assert heatmap.counts.typecode == "H"
    assert heatmap.maxima.itemsize == 8
    assert heatmap.counts.itemsize == 2
    assert heatmap.maxima[0] == NO_VALUE
    copied = Heatmap.from_arrays(Grid(), heatmap.maxima, heatmap.counts)
    assert copied.maxima is not heatmap.maxima
    assert copied.counts is not heatmap.counts
    assert copied.maxima.typecode == "q"
    assert copied.counts.typecode == "H"
