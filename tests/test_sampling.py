"""Tests for the measurement cadence analysis."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from wattmap.heatmap import Grid
from wattmap.sampling import (
    SamplingAnalysis,
    analyze,
    azimuth_gap_for,
    format_seconds,
    static_recommendation,
)

START = datetime(2026, 6, 21, 6, 0, tzinfo=UTC)


def make_position(
    degrees_per_minute: float = 0.25, elevation: float = 30.0
):
    """A fake sun path: constant elevation, azimuth moving at a known rate."""

    def position(moment: datetime) -> tuple[float, float]:
        minutes = (moment - START).total_seconds() / 60
        return (90 + degrees_per_minute * minutes) % 360, elevation

    return position


def stamps(start: datetime, count: int, step_seconds: int) -> list[datetime]:
    return [start + timedelta(seconds=step_seconds * i) for i in range(count)]


def test_five_minute_sensor_recommends_two_degrees() -> None:
    analysis = analyze(
        stamps(START, 48, 300), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.enough_data is True
    assert analysis.sample_count == 48
    assert analysis.median_interval == 300
    assert analysis.azimuth_jump_p95 == 1.25
    assert analysis.coverage is not None
    assert analysis.coverage[1] < 0.95
    assert analysis.coverage[2] >= 0.95
    assert analysis.recommendation == 2


def test_one_minute_sensor_recommends_one_degree() -> None:
    analysis = analyze(
        stamps(START, 120, 60), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.recommendation == 1
    assert analysis.coverage is not None
    assert analysis.coverage[1] >= 0.95


def test_fifteen_minute_sensor_needs_coarse_bins() -> None:
    analysis = analyze(
        stamps(START, 21, 900), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.recommendation is not None
    assert analysis.recommendation >= 3


def test_coverage_grows_with_bin_size() -> None:
    analysis = analyze(
        stamps(START, 20, 600), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.coverage is not None
    shares = [analysis.coverage[size] for size in sorted(analysis.coverage)]
    assert shares == sorted(shares)


def test_too_few_samples_is_reported() -> None:
    analysis = analyze(
        stamps(START, 5, 300), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.enough_data is False
    assert analysis.recommendation is None
    assert analysis.sample_count == 5


def test_samples_outside_the_window_are_ignored() -> None:
    night = datetime(2026, 6, 21, 0, 0, tzinfo=UTC)

    def position(moment: datetime) -> tuple[float, float]:
        minutes = (moment - night).total_seconds() / 60
        return (90 + 0.25 * minutes) % 360, -20.0

    analysis = analyze(stamps(night, 40, 300), position, Grid(elevation_min=-5))
    assert analysis.sample_count == 0
    assert analysis.enough_data is False


def test_empty_input() -> None:
    analysis = analyze([], make_position(), Grid())
    assert analysis == SamplingAnalysis(
        sample_count=0, total_rows=0, enough_data=False, coverage=None
    )


def test_format_seconds() -> None:
    assert format_seconds(None) == "-"
    assert format_seconds(42) == "42 s"
    assert format_seconds(298) == "4:58 min"
    assert format_seconds(900) == "15 min"


def test_static_fallback() -> None:
    assert static_recommendation(None) == 3
    assert static_recommendation(60) == 1
    assert static_recommendation(300) == 2
    assert static_recommendation(900) == 4
    assert static_recommendation(3600) == 5


def test_azimuth_gap_helper() -> None:
    assert azimuth_gap_for(1, 60) == 0.25
    assert azimuth_gap_for(1, 900) == 3.75
