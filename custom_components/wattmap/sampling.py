"""Derive a bin size recommendation from the sensor's real cadence.

A heatmap cell is only filled when a measurement happens to fall into it.  How
much of the sun's path ends up covered therefore depends on how often the power
sensor reports: a sensor that publishes every five minutes moves the sun ~1.25°
in azimuth (and much more near the horizon) between two values, so one-degree
bins leave holes.

Instead of guessing from the nominal interval, this module measures the actual
timestamps of the last days (the caller reads them from the recorder) and then
simulates the sun's path of the same window at one-minute resolution:

* how far the azimuth jumped between two consecutive measurements,
* which share of the path cells each candidate bin size would receive.

Free of Home Assistant imports so it can be unit tested standalone.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .heatmap import Grid, round_degrees

CANDIDATE_BIN_SIZES: tuple[int, ...] = (1, 2, 3, 4, 5)
COVERAGE_TARGET = 0.95
MIN_SAMPLES = 20
MAX_GAP_SECONDS = 30 * 60
PATH_STEP_SECONDS = 60
MAX_PATH_STEPS = 6000
MAX_CANDIDATE_SECONDS = 3600
P95 = 0.95


@dataclass(frozen=True)
class SamplingAnalysis:
    """What the recorded timestamps say about a good bin size."""

    sample_count: int
    total_rows: int
    enough_data: bool
    median_interval: float | None = None
    azimuth_jump_p95: float | None = None
    azimuth_jump_max: float | None = None
    coverage: dict[int, float] | None = None
    recommendation: int | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None

    def coverage_text(self) -> str:
        if not self.coverage:
            return "-"
        return " · ".join(
            f"{size}° {share * 100:.0f} %" for size, share in self.coverage.items()
        )

    def summary(self) -> dict[str, object]:
        return {
            "sample_count": self.sample_count,
            "median_interval": self.median_interval,
            "azimuth_jump_p95": self.azimuth_jump_p95,
            "azimuth_jump_max": self.azimuth_jump_max,
            "coverage": self.coverage,
            "recommendation": self.recommendation,
            "window_start": self.window_start.isoformat() if self.window_start else None,
            "window_end": self.window_end.isoformat() if self.window_end else None,
        }


def format_seconds(seconds: float | None) -> str:
    """Format a duration for the UI: 5 min, 4:58 min, 40 s."""
    if seconds is None:
        return "-"
    if seconds < 90:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(int(round(seconds)), 60)
    if minutes < 10:
        return f"{minutes}:{rest:02d} min"
    return f"{minutes} min"


def _percentile(values: Sequence[float], share: float) -> float:
    if not values:
        raise ValueError("percentile of an empty sequence")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(share * len(ordered))) - 1))
    return ordered[index]


def _azimuth_jump(first: float, second: float) -> float:
    """Shortest angular distance between two azimuths (0..180)."""
    difference = (second - first) % 360
    if difference > 180:
        difference = 360 - difference
    return abs(difference)


def analyze(
    timestamps: Iterable[datetime],
    position: Callable[[datetime], tuple[float, float]],
    grid: Grid,
    *,
    candidates: Sequence[int] = CANDIDATE_BIN_SIZES,
    target: float = COVERAGE_TARGET,
) -> SamplingAnalysis:
    """Measure the cadence and simulate the coverage per candidate bin size."""
    ordered = sorted({stamp for stamp in timestamps if stamp is not None})
    total_rows = len(ordered)
    if not ordered:
        return SamplingAnalysis(
            sample_count=0, total_rows=0, enough_data=False, coverage=None
        )

    samples: list[tuple[datetime, float, float]] = []
    for stamp in ordered:
        azimuth, elevation = position(stamp)
        if grid.contains(azimuth, elevation):
            samples.append((stamp, azimuth, elevation))

    if len(samples) < MIN_SAMPLES:
        return SamplingAnalysis(
            sample_count=len(samples),
            total_rows=total_rows,
            enough_data=False,
            coverage=None,
            window_start=ordered[0],
            window_end=ordered[-1],
        )

    intervals: list[float] = []
    jumps: list[float] = []
    for previous, current in zip(samples, samples[1:], strict=False):
        gap = (current[0] - previous[0]).total_seconds()
        if not 0 < gap <= MAX_GAP_SECONDS:
            continue
        intervals.append(gap)
        jumps.append(_azimuth_jump(previous[1], current[1]))

    window_start = samples[0][0]
    window_end = samples[-1][0]
    coverage: dict[int, float] = {}
    length = (window_end - window_start).total_seconds()
    if length > 0:
        step = max(PATH_STEP_SECONDS, length / MAX_PATH_STEPS)
        path_lengths: dict[int, int] = {}
        hits: dict[int, int] = {}
        grids = {size: replace(grid, bin_size=size) for size in candidates}
        for size, candidate_grid in grids.items():
            path_lengths[size] = 0
            hits[size] = 0
        sample_cells: dict[int, set[int]] = {}
        for size, candidate_grid in grids.items():
            sample_cells[size] = {
                cell
                for cell in (
                    candidate_grid.cell(azimuth, elevation)
                    for _, azimuth, elevation in samples
                )
                if cell is not None
            }

        seen: dict[int, set[int]] = {size: set() for size in candidates}
        steps = int(length // step) + 1
        for index in range(steps):
            moment = window_start + timedelta(seconds=index * step)
            azimuth, elevation = position(moment)
            for size, candidate_grid in grids.items():
                cell = candidate_grid.cell(azimuth, elevation)
                if cell is None:
                    continue
                cells = seen[size]
                if cell not in cells:
                    cells.add(cell)
                    path_lengths[size] += 1
                    if cell in sample_cells[size]:
                        hits[size] += 1

        for size in candidates:
            total = path_lengths[size]
            coverage[size] = hits[size] / total if total else 0.0

    recommendation = next(
        (size for size in candidates if coverage.get(size, 0.0) >= target), None
    )
    if recommendation is None and coverage:
        # Nothing reaches the target: the coarsest candidate is still the best
        # advice available.
        recommendation = max(candidates, key=lambda size: coverage.get(size, 0.0))

    return SamplingAnalysis(
        sample_count=len(samples),
        total_rows=total_rows,
        enough_data=True,
        median_interval=_percentile(intervals, 0.5) if intervals else None,
        azimuth_jump_p95=_percentile(jumps, P95) if jumps else None,
        azimuth_jump_max=max(jumps) if jumps else None,
        coverage=coverage or None,
        recommendation=recommendation,
        window_start=window_start,
        window_end=window_end,
    )


def azimuth_gap_for(bin_size: int, seconds: float | None) -> float:
    """Rough azimuth travelled within ``seconds`` (mean 15°/h)."""
    if not seconds:
        return 0.0
    return round(15.0 * seconds / 3600.0, 2)


def static_recommendation(seconds: float | None) -> int:
    """Fallback without recorder data: the mean travel per measurement."""
    if not seconds:
        return 3
    return min(
        CANDIDATE_BIN_SIZES[-1],
        max(CANDIDATE_BIN_SIZES[0], math.ceil(azimuth_gap_for(1, seconds))),
    )


def describe_grid(grid: Grid) -> str:
    """Human readable extent, e.g. '0°-360°, -5°-90°'."""
    return (
        f"{round_degrees(grid.azimuth_min)}°-{round_degrees(grid.azimuth_max)}°, "
        f"{grid.elevation_min}°-{grid.elevation_max}°"
    )
