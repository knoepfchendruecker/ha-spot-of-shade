"""Derived window state of one Spot of Shade entry.

The stored heatmap decides the measured extent, the bounds suggestion and the
crop window the picture shows.  This object owns those derived values and the
live check whether a new measurement should make the auto window follow; it is
free of Home Assistant imports and only reads what the runtime hands in.
"""

from __future__ import annotations

from . import bounds
from .const import CROP_AUTO
from .heatmap import Grid, Heatmap
from .model import SpotOfShadeConfig


class WindowState:
    """Extent, suggestion, crop window and the live auto-follow rule."""

    def __init__(self, config: SpotOfShadeConfig) -> None:
        self._config = config
        #: what the bounds step and the status sensor propose
        self.suggestion: dict[str, object] | None = None
        #: the part of the grid the image shows
        self.window: bounds.Window = bounds.Window()
        #: the same window in degrees and cells, for the status sensor
        self.window_info: dict[str, int | bool] | None = None
        #: the measured box the suggestion and the crop were derived from
        self.extent_info: dict[str, object] | None = None
        #: the same box as cells, for the live crop check
        self._extent: bounds.Extent | None = None
        #: the used-cell threshold of the last refresh, to notice a reference
        #: rise that makes former used cells fall back out of the extent
        self._threshold: int | None = None

    def refresh(self, heatmap: Heatmap) -> bool:
        """Recompute the derived values; True when the crop window changed.

        This stays on the event loop on purpose: measuring walks the maxima
        twice with plain arithmetic and no await (65 160 cells at bin 1, a few
        milliseconds), while the expensive PNG rendering snapshots into the
        executor already.
        """
        before = self.window
        reference = heatmap.reference
        self._threshold = (
            bounds.used_threshold(reference) if reference > 0 else None
        )
        extent = bounds.measure(heatmap)
        self._extent = extent
        self.extent_info = None if extent is None else extent.as_dict()
        grid = heatmap.grid
        self.suggestion = bounds.suggest(
            latitude=self._config.latitude, extent=extent, grid=grid
        ).as_dict()
        self.window = bounds.window_for(
            self._config.crop,
            extent=extent,
            latitude=self._config.latitude,
            grid=grid,
            manual={
                "azimuth_min": self._config.crop_azimuth_min,
                "azimuth_max": self._config.crop_azimuth_max,
                "elevation_min": self._config.crop_elevation_min,
                "elevation_max": self._config.crop_elevation_max,
            },
        )
        self.window_info = bounds.window_details(grid, self.window)
        return self.window != before

    def should_follow(
        self, heatmap: Heatmap, azimuth: float, elevation: float
    ) -> bool:
        """Whether a live measurement should move the auto window."""
        if self._config.crop != CROP_AUTO:
            return False
        grid = heatmap.grid
        index = grid.cell(azimuth, elevation)
        if index is None:
            return False
        reference = heatmap.reference
        if reference <= 0:
            # an all-zero map has no measured extent (measure() returns None), so
            # refreshing cannot change the crop - and 0 W is still a measurement
            return False
        threshold = bounds.used_threshold(reference)
        if self._threshold is not None and threshold != self._threshold:
            # A higher reference raises the used-cell threshold: cells that
            # were part of the extent can fall below it and the crop can shrink,
            # even when the sample itself is inside the window.
            return True
        if not self._window_misses(grid, index) and (
            not self._window_is_full() or self._inside_extent(grid, index)
        ):
            # A full window is the one case where "outside the window" cannot
            # happen: a fresh entry and a reset start there, and the crop could
            # never follow live measurements. Then the stored extent is the
            # reference - a sample inside it cannot change the crop either.
            return False
        # measure() looks at the stored (rounded) maximum and ignores cells below
        # its used_threshold(): a dim sample outside the window cannot move the
        # extent and would only repeat the same full-grid measurement
        return heatmap.maxima[index] >= threshold

    def _window_is_full(self) -> bool:
        """Whether the image shows the whole grid."""
        return self.window.columns is None and self.window.rows is None

    def _inside_extent(self, grid: Grid, index: int) -> bool:
        """Whether a cell lies inside the measured box of the last refresh."""
        extent = self._extent
        if extent is None:
            return False
        row, column = divmod(index, grid.columns)
        first, last = extent.columns
        if not first <= column <= last:
            return False
        first, last = extent.rows
        return first <= row <= last

    def _window_misses(self, grid: Grid, index: int) -> bool:
        """Whether a cell falls outside the window the image shows."""
        row, column = divmod(index, grid.columns)
        if self.window.columns is not None:
            first, last = self.window.columns
            if not first <= column <= last:
                return True
        if self.window.rows is not None:
            first, last = self.window.rows
            if not first <= row <= last:
                return True
        return False
