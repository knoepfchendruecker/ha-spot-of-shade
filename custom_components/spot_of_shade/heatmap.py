"""Grid, binning and grey-scale rendering for Spot of Shade.

Deliberately free of Home Assistant imports: everything in here is unit
tested without Home Assistant being installed.

Semantics (see README): the grid spans an azimuth arc starting at
``azimuth_min`` and running eastward (increasing, wrapping at 360) up to
``azimuth_min + azimuth_span``; elevation runs from ``elevation_min`` up to
``elevation_max`` (always 90).  Both axes are divided into ``cell_size`` wide
bins, anchored at the lower bound.  Every cell stores the maximum power that
was observed for it and how many samples landed in it.  Cell ``-1`` (i.e.
``NO_VALUE`` in ``maxima``) means "never seen" and is drawn black.
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from .const import ELEVATION_TOP

NO_VALUE: Final = -1
ELEVATION_BOTTOM_ALLOWED: Final = -90
MIN_CELL_SIZE: Final = 1
MAX_CELL_SIZE: Final = 5
MAX_BRIGHTNESS: Final = 255
MAX_COUNT: Final = 65535
#: highest maximum the storage format can hold; values above it are rejected
#: instead of being clamped or stored at the limit
MAX_VALUE: Final = 0xFFFFFFFE


def round_half_away(value: float) -> int:
    """Round to a whole number, halves away from zero (359.5 -> 360)."""
    if value >= 0:
        return math.floor(value + 0.5)
    return math.ceil(value - 0.5)


def round_degrees(value: float) -> int:
    """Round to whole degrees, halves away from zero (359.5 -> 360)."""
    return round_half_away(value)


def round_watt(value: float) -> int:
    """Round power to whole watts, halves away from zero like the angles."""
    return round_half_away(value)


@dataclass(frozen=True)
class Grid:
    """The bounding box of sun positions a heatmap covers."""

    azimuth_min: int = 0
    azimuth_span: int = 360
    elevation_min: int = -5
    elevation_max: int = ELEVATION_TOP
    cell_size: int = 1

    def __post_init__(self) -> None:
        if not 0 <= self.azimuth_min < 360:
            raise ValueError(f"azimuth_min must be 0..359, got {self.azimuth_min}")
        if not 1 <= self.azimuth_span <= 360:
            raise ValueError(f"azimuth_span must be 1..360, got {self.azimuth_span}")
        if not ELEVATION_BOTTOM_ALLOWED <= self.elevation_min < self.elevation_max:
            raise ValueError(
                f"elevation_min must be {ELEVATION_BOTTOM_ALLOWED}.."
                f"{self.elevation_max - 1}, got {self.elevation_min}"
            )
        if self.elevation_max > ELEVATION_TOP:
            raise ValueError(f"elevation_max must be <= {ELEVATION_TOP}")
        if not MIN_CELL_SIZE <= self.cell_size <= MAX_CELL_SIZE:
            raise ValueError(
                f"cell_size must be {MIN_CELL_SIZE}..{MAX_CELL_SIZE}, "
                f"got {self.cell_size}"
            )

    # -- construction ---------------------------------------------------------
    @classmethod
    def from_bounds(
        cls,
        *,
        azimuth_min: int,
        azimuth_max: int,
        elevation_min: int,
        cell_size: int,
        elevation_max: int = ELEVATION_TOP,
    ) -> Grid:
        """Build a grid from the user facing bounds (``azimuth_max`` = end)."""
        if not 0 <= azimuth_min < 360:
            raise ValueError(f"azimuth_min must be 0..359, got {azimuth_min}")
        if not 0 <= azimuth_max <= 360:
            raise ValueError(f"azimuth_max must be 0..360, got {azimuth_max}")
        span = (azimuth_max - azimuth_min) % 360
        if span == 0:
            # 0..360 (or an empty arc like 90..90) means the full circle
            span = 360
        return cls(
            azimuth_min=azimuth_min,
            azimuth_span=span,
            elevation_min=elevation_min,
            elevation_max=elevation_max,
            cell_size=cell_size,
        )

    def as_dict(self) -> dict[str, int]:
        return {
            "azimuth_min": self.azimuth_min,
            "azimuth_span": self.azimuth_span,
            "elevation_min": self.elevation_min,
            "elevation_max": self.elevation_max,
            "cell_size": self.cell_size,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Grid:
        return cls(
            azimuth_min=int(data["azimuth_min"]),
            azimuth_span=int(data["azimuth_span"]),
            elevation_min=int(data["elevation_min"]),
            elevation_max=int(data.get("elevation_max", ELEVATION_TOP)),
            cell_size=int(data.get("cell_size", MIN_CELL_SIZE)),
        )

    # -- geometry -------------------------------------------------------------
    @property
    def columns(self) -> int:
        """Number of azimuth bins (image width at scale 1)."""
        return max(1, math.ceil(self.azimuth_span / self.cell_size))

    @property
    def rows(self) -> int:
        """Number of elevation bins (image height at scale 1)."""
        return max(
            1,
            math.floor((self.elevation_max - self.elevation_min) / self.cell_size) + 1,
        )

    @property
    def size(self) -> int:
        return self.columns * self.rows

    @property
    def azimuth_max(self) -> int:
        return (self.azimuth_min + self.azimuth_span) % 360

    def contains(self, azimuth: float, elevation: float) -> bool:
        return self.cell(azimuth, elevation) is not None

    def cell(self, azimuth: float, elevation: float) -> int | None:
        """Return the flat cell index for a sun position, None if outside."""
        elevation_rounded = round_degrees(elevation)
        if not self.elevation_min <= elevation_rounded <= self.elevation_max:
            return None
        azimuth_rounded = round_degrees(azimuth) % 360
        offset = (azimuth_rounded - self.azimuth_min) % 360
        if offset >= self.azimuth_span:
            return None
        column = int(offset // self.cell_size)
        row = int((elevation_rounded - self.elevation_min) // self.cell_size)
        if row >= self.rows:  # defensive: impossible with the checks above
            return None
        return row * self.columns + column

    def coordinates(self, index: int) -> tuple[float, float]:
        """A point inside the cell, close to its centre.

        The last column of a short arc can be narrower than a full bin, so its
        centre would fall outside the arc and ``cell()`` would reject the point
        it just produced - regridding would drop that cell.
        """
        row, column = divmod(index, self.columns)
        # (bin - 1) / 2 keeps the point inside the cell after the half-away-from-
        # zero rounding: a true centre of a 1 degree cell (c + 0.5) would round
        # into the next cell and shift the whole heatmap on every regrid.
        extent = (self.cell_size - 1) / 2
        offset = column * self.cell_size + extent
        offset = min(offset, max(0, self.azimuth_span - 1))
        azimuth = (self.azimuth_min + offset) % 360
        elevation = self.elevation_min + row * self.cell_size + extent
        elevation = min(elevation, self.elevation_max)
        return round(azimuth, 2), round(elevation, 2)

    def anchor(self, index: int) -> tuple[float, float]:
        """Lower-left corner of a cell; always inside it after rounding.

        Used for exports: a corner survives a trip through CSV and the
        measurement rounding unchanged, a centre does not.
        """
        row, column = divmod(index, self.columns)
        azimuth = (self.azimuth_min + column * self.cell_size) % 360
        elevation = min(
            self.elevation_min + row * self.cell_size, self.elevation_max
        )
        return azimuth, elevation

    def iter_cells(self) -> Iterator[int]:
        yield from range(self.size)


def window_reference(
    maxima: Sequence[int],
    grid: Grid,
    columns: tuple[int, int],
    rows: tuple[int, int],
) -> int:
    """Largest maximum inside the inclusive cell window, or NO_VALUE."""
    best = NO_VALUE
    for row in range(rows[0], rows[1] + 1):
        base = row * grid.columns
        row_best = max(
            maxima[base + columns[0] : base + columns[1] + 1], default=NO_VALUE
        )
        best = max(best, row_best)
    return best


def empty_maxima(size: int) -> array[int]:
    """Signed 64-bit maxima with the existing ``-1`` sentinel preserved."""
    return array("q", [NO_VALUE]) * size


def empty_counts(size: int) -> array[int]:
    """Unsigned 16-bit sample counters, matching the storage limit."""
    return array("H", [0]) * size


@dataclass
class Heatmap:
    """Maximum power and sample count per grid cell.

    Direct construction reuses an array whose typecode already matches; use
    ``from_arrays`` (or ``empty``) when an independent snapshot copy is needed.
    """

    grid: Grid
    maxima: array[int]
    counts: array[int]

    def __post_init__(self) -> None:
        if not isinstance(self.maxima, array) or self.maxima.typecode != "q":
            self.maxima = array("q", self.maxima)
        if not isinstance(self.counts, array) or self.counts.typecode != "H":
            self.counts = array("H", self.counts)
        if len(self.maxima) != self.grid.size or len(self.counts) != self.grid.size:
            raise ValueError(
                f"expected {self.grid.size} cells, got {len(self.maxima)}/"
                f"{len(self.counts)}"
            )

    # -- construction ---------------------------------------------------------
    @classmethod
    def empty(cls, grid: Grid) -> Heatmap:
        return cls(
            grid=grid,
            maxima=empty_maxima(grid.size),
            counts=empty_counts(grid.size),
        )

    @classmethod
    def from_arrays(
        cls, grid: Grid, maxima: Sequence[int], counts: Sequence[int]
    ) -> Heatmap:
        heatmap = cls(
            grid=grid,
            maxima=array("q", maxima),
            counts=array("H", counts),
        )
        heatmap.validate_consistency()
        return heatmap

    def validate_consistency(self) -> None:
        """Reject arrays that contradict each other (damaged storage)."""
        for index, count in enumerate(self.counts):
            value = self.maxima[index]
            if count and value == NO_VALUE:
                raise ValueError(f"cell {index} counts but has no value")
            if value != NO_VALUE and not count:
                raise ValueError(f"cell {index} has a value but never counted")

    # -- sampling -------------------------------------------------------------
    def add(self, azimuth: float, elevation: float, watt: float) -> bool:
        """Merge one measurement; True if it was accepted.

        An accepted measurement whose cell counter is already saturated, or
        whose value does not raise the maximum, still counts as accepted. A
        value above the storage limit is rejected instead of being clamped.
        """
        if not math.isfinite(azimuth) or not math.isfinite(elevation):
            return False
        if not math.isfinite(watt):
            return False
        index = self.grid.cell(azimuth, elevation)
        if index is None:
            return False
        if watt > MAX_VALUE:
            return False
        value = round_watt(watt)
        if value < 0:
            value = 0
        if value > MAX_VALUE:
            return False
        if self.counts[index] < MAX_COUNT:
            self.counts[index] += 1
        if value > self.maxima[index]:
            self.maxima[index] = value
        return True

    def reset(self) -> bool:
        """Forget every measurement.  Returns True if there was data."""
        had_data = any(count for count in self.counts)
        self.maxima = empty_maxima(self.grid.size)
        self.counts = empty_counts(self.grid.size)
        return had_data

    # -- inspection -----------------------------------------------------------
    @property
    def filled_cells(self) -> int:
        return sum(1 for count in self.counts if count)

    @property
    def sample_count(self) -> int:
        return sum(self.counts)

    @property
    def reference(self) -> int:
        """Largest maximum in the image, i.e. the white point."""
        return max(self.maxima, default=NO_VALUE)

    def brightness(self, reference: int | None = None) -> bytes:
        """Grey-scale values, row 0 = highest elevation, 0 = no data."""
        wanted = self.reference if reference is None else reference
        buffer = bytearray(self.grid.size)
        if wanted < 0:
            # nothing measured at all
            return bytes(buffer)
        columns = self.grid.columns
        rows = self.grid.rows
        for row in range(rows):
            target_row = rows - 1 - row
            source_base = row * columns
            target_base = target_row * columns
            for column in range(columns):
                value = self.maxima[source_base + column]
                if value == NO_VALUE:
                    continue
                # A measured 0 W cell must stay distinguishable from "no data";
                # when every measurement is 0 W (wanted == 0) it stays at 1 too.
                scaled = (
                    0
                    if wanted == 0
                    else math.floor(MAX_BRIGHTNESS * value / wanted + 0.5)
                )
                buffer[target_base + column] = min(MAX_BRIGHTNESS, max(1, scaled))
        return bytes(buffer)

    def export_rows(self) -> Iterator[tuple[float, float, int, int]]:
        """(azimuth, elevation, watt, count) for every cell that has data."""
        for index, count in enumerate(self.counts):
            if not count:
                continue
            azimuth, elevation = self.grid.anchor(index)
            yield azimuth, elevation, self.maxima[index], count

    # -- regridding -----------------------------------------------------------
    def remap(self, new_grid: Grid) -> Heatmap:
        """Carry the data over into another grid.

        Cells are mapped by their centre, so a coarser grid merges cell maxima
        (taking the larger one and summing the counts) while a finer grid keeps
        every old cell in exactly one new cell instead of inventing detail.
        Cells outside the new bounds are dropped.
        """
        target = Heatmap.empty(new_grid)
        for index, count in enumerate(self.counts):
            if not count:
                continue
            azimuth, elevation = self.grid.coordinates(index)
            new_index = new_grid.cell(azimuth, elevation)
            if new_index is None:
                continue
            value = self.maxima[index]
            target.counts[new_index] = min(
                MAX_COUNT, target.counts[new_index] + count
            )
            if value > target.maxima[new_index]:
                target.maxima[new_index] = value
        return target

    # -- debugging ------------------------------------------------------------
    def summary(self) -> dict[str, object]:
        return {
            "grid": self.grid.as_dict(),
            "cells": self.grid.size,
            "filled_cells": self.filled_cells,
            "samples": self.sample_count,
            "reference": self.reference,
        }
