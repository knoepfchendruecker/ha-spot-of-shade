"""Combining two entries into one view grid for the pair card.

Presentation only: the stored grids, maxima and counts stay untouched. The
union grid, the combined window and the shared reference are derived on every
request and never saved.
"""

from __future__ import annotations

from .bounds import Window
from .heatmap import NO_VALUE, Grid

#: smallest accepted distance between the effective locations of two entries
MIN_LOCATION_TOLERANCE: float = 0.01


class PairError(Exception):
    """A pair that cannot be drawn together, with a stable error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def location_tolerance(cell_size: int) -> float:
    """Coordinate difference in degrees that stays well below one cell.

    A shift of d degrees moves roughly d / cell_size of the samples into a
    neighbouring cell; a hundredth of a cell keeps that at about one percent.
    """
    return max(MIN_LOCATION_TOLERANCE, cell_size / 100)


def location_mismatch(
    first: tuple[float, float],
    second: tuple[float, float],
    cell_size: int,
) -> bool:
    """Whether two effective locations differ enough to matter."""
    tolerance = location_tolerance(cell_size)
    if abs(first[0] - second[0]) > tolerance:
        return True
    longitude = abs((first[1] - second[1] + 180) % 360 - 180)
    return longitude > tolerance


def _union_azimuth(first: Grid, second: Grid) -> tuple[int, int]:
    """The smallest contiguous arc covering both grids, or the full circle."""
    covered = [False] * 360
    for grid in (first, second):
        for step in range(grid.azimuth_span):
            covered[(grid.azimuth_min + step) % 360] = True
    if all(covered):
        # anchor on a full-circle grid's own start when there is one, so its
        # columns need no wrap in the usual case
        if first.azimuth_span == 360:
            return first.azimuth_min, 360
        if second.azimuth_span == 360:
            return second.azimuth_min, 360
        return first.azimuth_min, 360
    gap = 0
    start_after_gap = 0
    for start in range(360):
        if covered[start] or not covered[(start - 1) % 360]:
            continue
        length = 0
        while length < 360 and not covered[(start + length) % 360]:
            length += 1
        if length > gap:
            gap = length
            start_after_gap = (start + length) % 360
    return start_after_gap, 360 - gap


def union_grid(first: Grid, second: Grid) -> Grid:
    """A grid on the same cell lattice that covers both entries.

    Raises ``PairError("grid_mismatch")`` when the cells do not line up.
    """
    cell_size = first.cell_size
    if second.cell_size != cell_size:
        raise PairError("grid_mismatch")
    if (first.elevation_min - second.elevation_min) % cell_size:
        raise PairError("grid_mismatch")
    azimuth_min, azimuth_span = _union_azimuth(first, second)
    for grid in (first, second):
        offset = (grid.azimuth_min - azimuth_min) % 360
        if offset % cell_size:
            raise PairError("grid_mismatch")
        # a full circle has no end: every aligned arc fits into it, wrapping
        # around the anchor
        if azimuth_span < 360 and offset + grid.azimuth_span > azimuth_span:
            raise PairError("grid_mismatch")
    return Grid(
        azimuth_min=azimuth_min,
        azimuth_span=azimuth_span,
        elevation_min=min(first.elevation_min, second.elevation_min),
        elevation_max=max(first.elevation_max, second.elevation_max),
        cell_size=cell_size,
    )


def _offsets(grid: Grid, union: Grid) -> tuple[int, int]:
    """Column and row offset of a source grid inside the union grid."""
    column = ((grid.azimuth_min - union.azimuth_min) % 360) // grid.cell_size
    row = (grid.elevation_min - union.elevation_min) // grid.cell_size
    return column, row


def remap_into(
    grid: Grid,
    maxima: list[int],
    counts: list[int],
    union: Grid,
) -> tuple[list[int], list[int]]:
    """Copy one entry's cells onto the union grid; the rest stays unseen."""
    out_maxima = [NO_VALUE] * union.size
    out_counts = [0] * union.size
    column_offset, row_offset = _offsets(grid, union)
    for row in range(grid.rows):
        target_row = row_offset + row
        if target_row < 0 or target_row >= union.rows:
            continue
        for column in range(grid.columns):
            source = row * grid.columns + column
            if counts[source] == 0:
                continue
            target_column = column_offset + column
            if union.azimuth_span == 360:
                target_column %= union.columns
            elif target_column < 0 or target_column >= union.columns:
                continue
            target = target_row * union.columns + target_column
            out_maxima[target] = maxima[source]
            out_counts[target] = counts[source]
    return out_maxima, out_counts


def _mapped_window(
    grid: Grid, window: Window, union: Grid
) -> tuple[int, int, int, int]:
    """One entry's window as (column0, column1, row0, row1) in the union."""
    column_offset, row_offset = _offsets(grid, union)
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
    first_grid: Grid,
    first_window: Window,
    second_grid: Grid,
    second_window: Window,
    union: Grid,
) -> Window:
    """The bounding box of both entries' own windows on the union grid."""
    ranges = (
        _mapped_window(first_grid, first_window, union),
        _mapped_window(second_grid, second_window, union),
    )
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
    best = NO_VALUE
    for row in range(rows[0], rows[1] + 1):
        base = row * grid.columns
        row_best = max(
            maxima[base + columns[0] : base + columns[1] + 1], default=NO_VALUE
        )
        best = max(best, row_best)
    return best
