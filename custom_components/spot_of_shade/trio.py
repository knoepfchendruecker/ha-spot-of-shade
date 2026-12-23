"""Combining three entries into one view grid for the trio card.

Presentation only: the stored grids, maxima and counts stay untouched. The
union grid, the combined window and the per-channel references are derived on
every request and never saved.
"""

from __future__ import annotations

from collections.abc import Sequence

from . import duo
from .bounds import Window
from .heatmap import Grid

#: exactly the three services a trio card overlays
CHANNEL_COUNT = 3


class TrioError(Exception):
    """A trio that cannot be drawn together, with a stable error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def union_grids(grids: Sequence[Grid]) -> Grid:
    """The common view grid of three entries on the same cell lattice.

    Raises ``TrioError("grid_mismatch")`` when the cells do not line up.
    """
    if len(grids) != CHANNEL_COUNT:
        raise TrioError("grid_mismatch")
    union = grids[0]
    for grid in grids[1:]:
        try:
            union = duo.union_grid(union, grid)
        except duo.DuoError as err:
            raise TrioError(err.code) from err
    return union


def remap_into(
    grid: Grid,
    maxima: list[int],
    counts: list[int],
    union: Grid,
) -> tuple[list[int], list[int]]:
    """Copy one entry's cells onto the union grid; the rest stays unseen."""
    return duo.remap_into(grid, maxima, counts, union)


def _mapped_window(
    grid: Grid, window: Window, union: Grid
) -> tuple[int, int, int, int]:
    column_offset = ((grid.azimuth_min - union.azimuth_min) % 360) // grid.cell_size
    row_offset = (grid.elevation_min - union.elevation_min) // grid.cell_size
    if window.columns is None:
        column0, column1 = column_offset, column_offset + grid.columns - 1
    else:
        column0 = column_offset + window.columns[0]
        column1 = column_offset + window.columns[1]
    if window.rows is None:
        row0, row1 = row_offset, row_offset + grid.rows - 1
    else:
        row0 = row_offset + window.rows[0]
        row1 = row_offset + window.rows[1]
    return column0, column1, row0, row1


def union_window(
    grids: Sequence[Grid],
    windows: Sequence[Window],
    union: Grid,
) -> Window:
    """The bounding box of all three entries' own windows on the union grid."""
    if len(grids) != CHANNEL_COUNT or len(windows) != CHANNEL_COUNT:
        raise TrioError("grid_mismatch")
    ranges = [
        _mapped_window(grid, window, union)
        for grid, window in zip(grids, windows, strict=True)
    ]
    column0 = max(0, min(item[0] for item in ranges))
    column1 = min(union.columns - 1, max(item[1] for item in ranges))
    row0 = max(0, min(item[2] for item in ranges))
    row1 = min(union.rows - 1, max(item[3] for item in ranges))
    wraps = union.azimuth_span == 360 and any(
        item[1] >= union.columns for item in ranges
    )
    columns = (
        None
        if wraps or (column0, column1) == (0, union.columns - 1)
        else (column0, column1)
    )
    rows = None if (row0, row1) == (0, union.rows - 1) else (row0, row1)
    return Window(columns=columns, rows=rows)


def window_reference(
    maxima: list[int],
    grid: Grid,
    columns: tuple[int, int],
    rows: tuple[int, int],
) -> int:
    """Largest maximum inside a window, or NO_VALUE when it holds none."""
    return duo.window_reference(maxima, grid, columns, rows)


def location_mismatch(
    first: tuple[float, float],
    second: tuple[float, float],
    cell_size: int,
) -> bool:
    """Whether two effective locations differ enough to matter."""
    return duo.location_mismatch(first, second, cell_size)


def locations_mismatch(
    locations: Sequence[tuple[float, float]],
    cell_size: int,
) -> bool:
    """Whether any pair of effective locations differs enough to matter."""
    return any(
        location_mismatch(locations[first], locations[second], cell_size)
        for first in range(len(locations))
        for second in range(first + 1, len(locations))
    )
