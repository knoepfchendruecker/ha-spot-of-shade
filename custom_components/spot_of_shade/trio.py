"""Combining three entries into one view grid for the trio card.

Presentation only: the stored grids, maxima and counts stay untouched. The
union grid, the combined window and the per-channel references are derived on
every request and never saved.
"""

from __future__ import annotations

from collections.abc import Sequence

from .bounds import Window
from .heatmap import Grid
from .overlay import (
    OverlayError,
    location_mismatch,
    location_tolerance,
    locations_mismatch,
    remap_into,
    window_reference,
)
from .overlay import union_grids as _union_grids
from .overlay import union_window as _union_window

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
    try:
        return _union_grids(grids)
    except OverlayError as err:
        raise TrioError(err.code) from err


def union_window(
    grids: Sequence[Grid],
    windows: Sequence[Window],
    union: Grid,
) -> Window:
    """The bounding box of all three entries' own windows on the union grid."""
    if len(grids) != CHANNEL_COUNT or len(windows) != CHANNEL_COUNT:
        raise TrioError("grid_mismatch")
    try:
        return _union_window(grids, windows, union)
    except OverlayError as err:
        raise TrioError(err.code) from err


__all__ = [
    "CHANNEL_COUNT",
    "TrioError",
    "location_mismatch",
    "location_tolerance",
    "locations_mismatch",
    "remap_into",
    "union_grids",
    "union_window",
    "window_reference",
]
