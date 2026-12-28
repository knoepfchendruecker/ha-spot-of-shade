"""Sun-path geometry and import plan builders.

This module computes where an imported value lands and which grid cells an arc
crosses.  It is free of Home Assistant imports so both ``merge.py`` (the merge
policy) and ``backfill.py`` (the import pipeline) can use it without a lazy
import or a dependency on the harness.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from .heatmap import Grid

#: a value says nothing about a longer gap than this, so the arc stops here
SPREAD_LIMIT = timedelta(hours=1)
LTS_SPREAD_STEP = timedelta(minutes=2)


def _line_cells(
    azimuth0: float,
    elevation0: float,
    azimuth1: float,
    elevation1: float,
) -> Iterator[tuple[int, int, float]]:
    """Yield the rounded cells a straight segment crosses and its entry fraction.

    The sun moves smoothly; between two short samples its path is close enough to
    a line. Walking the cell boundaries of that line instead of sampling at a
    fixed time step guarantees every crossed cell is visited, however briefly the
    sun stayed in it. Labels are the rounded whole degrees the grid bins on;
    azimuth is returned modulo 360 and elevation as the unwrapped label.
    """
    delta = (azimuth1 - azimuth0 + 180.0) % 360.0 - 180.0
    start_azimuth = azimuth0
    delta_azimuth = delta
    delta_elevation = elevation1 - elevation0
    azimuth_label = math.floor(start_azimuth + 0.5)
    elevation_label = math.floor(elevation0 + 0.5)
    if delta_azimuth > 0:
        azimuth_step = 1
    elif delta_azimuth < 0:
        azimuth_step = -1
    else:
        azimuth_step = 0
    if delta_elevation > 0:
        elevation_step = 1
    elif delta_elevation < 0:
        elevation_step = -1
    else:
        elevation_step = 0
    edge = 1e-12
    entry = 0.0
    while True:
        yield azimuth_label % 360, elevation_label, entry
        if azimuth_step > 0:
            next_azimuth = (
                azimuth_label + 0.5 - start_azimuth
            ) / delta_azimuth
        elif azimuth_step < 0:
            next_azimuth = (
                azimuth_label - 0.5 - start_azimuth
            ) / delta_azimuth
        else:
            next_azimuth = math.inf
        if elevation_step > 0:
            next_elevation = (
                elevation_label + 0.5 - elevation0
            ) / delta_elevation
        elif elevation_step < 0:
            next_elevation = (
                elevation_label - 0.5 - elevation0
            ) / delta_elevation
        else:
            next_elevation = math.inf
        next_entry = min(next_azimuth, next_elevation)
        if next_entry >= 1.0 - edge:
            break
        if azimuth_step and next_azimuth <= next_entry + edge:
            azimuth_label += azimuth_step
        if elevation_step and next_elevation <= next_entry + edge:
            elevation_label += elevation_step
        entry = max(0.0, next_entry)


def _walk_cells(
    grid: Grid,
    sun: Callable[[datetime], tuple[float, float]],
    start: datetime,
    stop: datetime,
    *,
    above_horizon: bool,
) -> Iterator[tuple[datetime, int, int]]:
    """Yield every rounded grid cell the sun crosses between start and stop.

    ``moment`` is when the cell is entered (start itself for the first cell).
    Samples between the two endpoints keep the straight cell walk close to the
    sun's curve; a cell entered only at ``stop`` is left to the next sample.
    With ``above_horizon`` the walk is clipped where elevation drops below 0.
    """
    start_azimuth, start_elevation = sun(start)
    stop_azimuth, stop_elevation = sun(stop)
    duration = stop - start
    travel = max(
        abs((stop_azimuth - start_azimuth + 180) % 360 - 180),
        abs(stop_elevation - start_elevation),
    )
    base_steps = math.ceil(duration / LTS_SPREAD_STEP)
    cell_steps = math.ceil(travel / max(0.5 * grid.cell_size, 0.1))
    steps = max(1, base_steps, cell_steps)
    previous_azimuth, previous_elevation = start_azimuth, start_elevation
    previous_moment = start
    for index in range(1, steps + 1):
        moment = stop if index == steps else start + duration * (index / steps)
        if index == steps:
            next_azimuth, next_elevation = stop_azimuth, stop_elevation
        else:
            next_azimuth, next_elevation = sun(moment)
        low = 0.0
        high = 1.0
        if above_horizon:
            if previous_elevation < 0:
                if next_elevation <= 0:
                    previous_azimuth = next_azimuth
                    previous_elevation = next_elevation
                    previous_moment = moment
                    continue
                low = -previous_elevation / (
                    next_elevation - previous_elevation
                )
            elif next_elevation < 0:
                high = previous_elevation / (
                    previous_elevation - next_elevation
                )
        if low < high:
            delta = (
                next_azimuth - previous_azimuth + 180
            ) % 360 - 180
            rise = next_elevation - previous_elevation
            segment_azimuth = previous_azimuth + delta * low
            segment_elevation = previous_elevation + rise * low
            endpoint_azimuth = previous_azimuth + delta * high
            endpoint_elevation = previous_elevation + rise * high
            for label_azimuth, label_elevation, fraction in _line_cells(
                segment_azimuth,
                segment_elevation,
                endpoint_azimuth,
                endpoint_elevation,
            ):
                entering = low + fraction * (high - low)
                at = previous_moment + (moment - previous_moment) * entering
                yield at, label_azimuth, label_elevation
        previous_azimuth = next_azimuth
        previous_elevation = next_elevation
        previous_moment = moment


class CachedSun:
    """Memoize sun positions within one planning batch."""

    def __init__(self, sun: Callable[[datetime], tuple[float, float]]) -> None:
        self._sun = sun
        self._cache: dict[datetime, tuple[float, float]] = {}

    def clear(self) -> None:
        self._cache.clear()

    def __call__(self, moment: datetime) -> tuple[float, float]:
        point = self._cache.get(moment)
        if point is None:
            point = self._sun(moment)
            self._cache[moment] = point
        return point


@dataclass(frozen=True, slots=True)
class SpanPlan:
    """Where one timestamped CSV sample sits and the cells its arc crosses."""

    azimuth: float
    elevation: float
    cells: tuple[tuple[datetime, int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class HourPlan:
    """One hourly value at its midpoint or along the cells its hour crosses."""

    midpoint: tuple[float, float] | None = None
    cells: tuple[tuple[datetime, int, int], ...] = ()


def plan_span(
    grid: Grid,
    sun: Callable[[datetime], tuple[float, float]],
    start: datetime,
    end: datetime | None,
    watt: float,
) -> SpanPlan:
    """Compute the expensive geometry of one span without touching the heatmap."""
    azimuth, elevation = sun(start)
    cells: tuple[tuple[datetime, int, int], ...] = ()
    if end is not None and end > start and watt > 0:
        stop = min(end, start + SPREAD_LIMIT)
        if stop > start:
            cells = tuple(_walk_cells(grid, sun, start, stop, above_horizon=True))
    return SpanPlan(azimuth=azimuth, elevation=elevation, cells=cells)


def plan_hour(
    grid: Grid,
    sun: Callable[[datetime], tuple[float, float]],
    hour_start: datetime,
    *,
    spread: bool,
) -> HourPlan:
    """Compute the geometry of one hourly statistics value off the heatmap."""
    if not spread:
        midpoint = sun(hour_start + timedelta(minutes=30))
        return HourPlan(midpoint=midpoint)
    cells = tuple(
        _walk_cells(
            grid,
            sun,
            hour_start,
            hour_start + timedelta(hours=1),
            above_horizon=False,
        )
    )
    return HourPlan(cells=cells)
