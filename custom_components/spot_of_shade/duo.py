"""Combining two entries into one view grid for the duo card.

Presentation only: the stored grids, maxima and counts stay untouched. The
union grid, the combined window and the shared reference are derived on every
request and never saved.
"""

from __future__ import annotations

from .bounds import Window
from .heatmap import Grid
from .overlay import (
    MIN_LOCATION_TOLERANCE,
    OverlayError,
    location_mismatch,
    location_tolerance,
    locations_mismatch,
    remap_into,
    union_grids,
    window_reference,
)
from .overlay import union_window as _union_window


class DuoError(Exception):
    """A duo that cannot be drawn together, with a stable error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def union_grid(first: Grid, second: Grid) -> Grid:
    """A grid on the same cell lattice that covers both entries.

    Raises ``DuoError("grid_mismatch")`` when the cells do not line up.
    """
    try:
        return union_grids((first, second))
    except OverlayError as err:
        raise DuoError(err.code) from err


def union_window(
    first_grid: Grid,
    first_window: Window,
    second_grid: Grid,
    second_window: Window,
    union: Grid,
) -> Window:
    """The bounding box of both entries' own windows on the union grid."""
    try:
        return _union_window(
            (first_grid, second_grid), (first_window, second_window), union
        )
    except OverlayError as err:
        raise DuoError(err.code) from err


__all__ = [
    "DuoError",
    "MIN_LOCATION_TOLERANCE",
    "location_mismatch",
    "location_tolerance",
    "locations_mismatch",
    "remap_into",
    "union_grid",
    "union_window",
    "window_reference",
]
