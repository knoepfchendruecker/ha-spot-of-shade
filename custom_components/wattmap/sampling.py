"""Derive a bin size recommendation from the sensor's real cadence.

A heatmap cell is only filled when a measurement happens to fall into it.  How
much of the sun's path ends up covered therefore depends on how often the power
sensor reports: a sensor that publishes every five minutes moves the sun ~1.25°
in azimuth (and much more near the horizon) between two values, so one-degree
bins leave holes.

Instead of guessing from the nominal interval, this module measures the actual
timestamps of the last days (the caller reads them from the recorder) and looks
at how far the sun travelled between two consecutive measurements.  The 95th
percentile of that jump is the bin size that just covers the sensor's cadence;
a "path coverage" figure is reported alongside as context.

Free of Home Assistant imports so it can be unit tested standalone.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .heatmap import Grid, round_degrees

CANDIDATE_BIN_SIZES: tuple[int, ...] = (1, 2, 3, 4, 5)
MIN_SAMPLES = 20
#: A gap is the cadence when it is not far beyond the typical one: at most twice
#: the median, never below the old 30 minute tolerance (a fast sensor with a
#: slower second mode stays measurable), and never above six hours. A gap that
#: long is a silence, and its endpoint distance is no longer what the sun
#: travelled: a daily reporter at the same clock time would even jump ~0.
MIN_GAP_SECONDS = 30 * 60
MAX_GAP_FACTOR = 2.0
MAX_GAP_SECONDS = 6 * 60 * 60
#: one pair is not a percentile; below this the caller falls back to the rule of
#: thumb on the median, which one interval still supports
MIN_JUMPS = 3
PATH_STEP_SECONDS = 60
MAX_PATH_STEPS = 6000
P95 = 0.95
EPSILON = 1e-9  # a jump of exactly 1.0° still fits into 1° bins


@dataclass(frozen=True)
class SamplingAnalysis:
    """What the recorded timestamps say about a good bin size."""

    sample_count: int
    total_rows: int
    enough_data: bool
    median_interval: float | None = None
    azimuth_jump_p95: float | None = None
    azimuth_jump_max: float | None = None
    elevation_jump_p95: float | None = None
    coverage: dict[int, float] | None = None
    recommendation: int | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None

    def coverage_at(self, bin_size: int | None) -> float | None:
        if not self.coverage or bin_size is None:
            return None
        return self.coverage.get(bin_size)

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
            "elevation_jump_p95": self.elevation_jump_p95,
            "coverage": self.coverage,
            "recommendation": self.recommendation,
            "window_start": (
                self.window_start.isoformat() if self.window_start else None
            ),
            "window_end": self.window_end.isoformat() if self.window_end else None,
        }


def format_decimal(value: float, language: str, digits: int = 1) -> str:
    """Format a decimal for the UI; German uses a comma, the translations cover de."""
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if language.lower().startswith("de") else text


def format_seconds(seconds: float | None) -> str:
    """Format a duration for the UI: 5 min, 4:58 min, 40 s."""
    if seconds is None:
        return "-"
    if seconds < 90:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(round(seconds), 60)
    if minutes < 10:
        return f"{minutes}:{rest:02d} min"
    return f"{minutes} min"


def _percentile(values: Sequence[float], share: float) -> float:
    """Nearest-rank percentile: the smallest value above ``share`` of the set.

    ``round()`` uses ties-to-even, which picked one rank too low for 30, 70, 110
    ... values (round(28.5) is 28) and hid a high jump near the tail. Ceiling the
    rank is the definition used by the recommendation.
    """
    if not values:
        raise ValueError("percentile of an empty sequence")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(share * len(ordered)) - 1))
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
) -> SamplingAnalysis:
    """Measure the cadence and simulate how much of the path each bin covers."""
    ordered = sorted({stamp for stamp in timestamps if stamp is not None})
    total_rows = len(ordered)
    if not ordered:
        return SamplingAnalysis(
            sample_count=0, total_rows=0, enough_data=False, coverage=None
        )

    # the cadence is a property of the sensor, not of the sun: a battery sensor
    # reports at night, outside any sensible grid, and its intervals are just as
    # real.  Only the coverage simulation below cares where the sun stands.
    samples: list[tuple[datetime, float, float]] = []
    inside: list[tuple[datetime, float, float]] = []
    for stamp in ordered:
        azimuth, elevation = position(stamp)
        samples.append((stamp, azimuth, elevation))
        if grid.contains(azimuth, elevation):
            inside.append((stamp, azimuth, elevation))

    pairs = list(zip(samples, samples[1:], strict=False))
    gaps: list[float] = []
    for previous, current in pairs:
        gap = (current[0] - previous[0]).total_seconds()
        if gap > 0:
            gaps.append(gap)
    median = _percentile(gaps, 0.5) if gaps else None

    # A gap is the cadence within MIN_GAP_SECONDS .. MAX_GAP_SECONDS around twice
    # the median; anything longer is a silence (see the constants), and its jump
    # would only push the percentile towards the cap.
    cadence_cap = (
        None
        if median is None
        else min(
            MAX_GAP_SECONDS, max(MIN_GAP_SECONDS, median * MAX_GAP_FACTOR)
        )
    )
    azimuth_jumps: list[float] = []
    elevation_jumps: list[float] = []
    for previous, current in pairs:
        gap = (current[0] - previous[0]).total_seconds()
        if gap <= 0 or (cadence_cap is not None and gap > cadence_cap):
            continue
        azimuth_jumps.append(_azimuth_jump(previous[1], current[1]))
        elevation_jumps.append(abs(current[2] - previous[2]))

    azimuth_p95 = _percentile(azimuth_jumps, P95) if azimuth_jumps else None
    elevation_p95 = _percentile(elevation_jumps, P95) if elevation_jumps else None
    # One or two pairs are not a percentile; the caller then falls back to the
    # static rule of thumb on the median, which a single interval still supports.
    recommendation = (
        recommend_bin_size(azimuth_p95, elevation_p95)
        if len(azimuth_jumps) >= MIN_JUMPS
        else None
    )
    # the coverage simulation needs points on the sun's path; the cadence does
    # not, so it is measured from whatever pairs exist
    enough_data = len(samples) >= MIN_SAMPLES

    window_start = samples[0][0]
    window_end = samples[-1][0]
    coverage: dict[int, float] | None = None
    length = (window_end - window_start).total_seconds()
    if enough_data and length > 0:
        step = max(PATH_STEP_SECONDS, length / MAX_PATH_STEPS)
        grids = {size: replace(grid, bin_size=size) for size in candidates}
        sample_cells: dict[int, set[int]] = {
            size: {
                cell
                for cell in (
                    candidate_grid.cell(azimuth, elevation)
                    for _, azimuth, elevation in inside
                )
                if cell is not None
            }
            for size, candidate_grid in grids.items()
        }
        seen: dict[int, set[int]] = {size: set() for size in candidates}
        steps = int(length // step) + 1
        for index in range(steps):
            moment = window_start + timedelta(seconds=index * step)
            azimuth, elevation = position(moment)
            for size, candidate_grid in grids.items():
                cell = candidate_grid.cell(azimuth, elevation)
                if cell is not None:
                    seen[size].add(cell)
        filled: dict[int, float] = {}
        for size, cells in seen.items():
            filled[size] = (
                len(cells & sample_cells[size]) / len(cells) if cells else 0.0
            )
        # all-zero coverage means "nothing was on the path", not "0 % covered"
        coverage = filled if inside else None

    return SamplingAnalysis(
        sample_count=len(samples),
        total_rows=total_rows,
        enough_data=enough_data,
        median_interval=median,
        azimuth_jump_p95=azimuth_p95,
        azimuth_jump_max=max(azimuth_jumps) if azimuth_jumps else None,
        elevation_jump_p95=elevation_p95,
        coverage=coverage,
        recommendation=recommendation,
        window_start=window_start,
        window_end=window_end,
    )


def recommend_bin_size(
    azimuth_p95: float | None, elevation_p95: float | None = None
) -> int:
    """Smallest bin that still catches the gap between two measurements.

    A bin has to be at least as wide as the distance the sun travelled between
    two values, otherwise cells between them stay empty forever.  The 95th
    percentile is used instead of the maximum so that a single irregular gap
    does not force the coarsest grid.
    """
    worst = max(azimuth_p95 or 0.0, elevation_p95 or 0.0)
    return min(
        CANDIDATE_BIN_SIZES[-1],
        max(CANDIDATE_BIN_SIZES[0], math.ceil(worst - EPSILON)),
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
    return recommend_bin_size(azimuth_gap_for(1, seconds))


def describe_grid(grid: Grid) -> str:
    """Human readable extent, e.g. '0°-360°, -5°-90°'."""
    return (
        f"{round_degrees(grid.azimuth_min)}°-{round_degrees(grid.azimuth_max)}°, "
        f"{grid.elevation_min}°-{grid.elevation_max}°"
    )
