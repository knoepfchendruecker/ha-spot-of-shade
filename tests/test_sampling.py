"""Tests for the measurement cadence analysis."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from spot_of_shade.heatmap import Grid
from spot_of_shade.sampling import (
    SamplingAnalysis,
    analyze,
    azimuth_gap_for,
    format_seconds,
    recommend_cell_size,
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
    assert 0 < analysis.coverage[1] < 1
    assert analysis.coverage_at(1) == analysis.coverage[1]
    assert analysis.recommendation == 2


def test_one_minute_sensor_recommends_one_degree() -> None:
    analysis = analyze(
        stamps(START, 120, 60), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.recommendation == 1
    assert analysis.coverage is not None
    assert analysis.coverage[1] == 1.0


def test_fifteen_minute_sensor_needs_coarse_bins() -> None:
    analysis = analyze(
        stamps(START, 21, 900), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.recommendation == 4


def test_steep_elevation_change_raises_the_cell_size() -> None:
    """A path that climbs fast needs coarse bins even if the azimuth is calm."""

    def position(moment: datetime) -> tuple[float, float]:
        minutes = (moment - START).total_seconds() / 60
        return 180.0, min(60.0, -4.0 + 0.4 * minutes)

    analysis = analyze(
        stamps(START, 60, 300), position, Grid(elevation_min=-5)
    )
    assert analysis.azimuth_jump_p95 == 0
    assert analysis.elevation_jump_p95 == 2
    assert analysis.recommendation == 2


def test_coverage_is_reported_per_candidate() -> None:
    analysis = analyze(
        stamps(START, 20, 600), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.coverage is not None
    assert set(analysis.coverage) == {1, 2, 3, 4, 5}
    assert all(0 <= share <= 1 for share in analysis.coverage.values())


def test_recommend_cell_size() -> None:
    assert recommend_cell_size(None) == 1
    assert recommend_cell_size(0.25) == 1
    assert recommend_cell_size(1.0) == 1
    assert recommend_cell_size(1.01) == 2
    assert recommend_cell_size(1.25) == 2
    assert recommend_cell_size(3.75) == 4
    assert recommend_cell_size(40) == 5
    assert recommend_cell_size(0.4, 2.2) == 3


def test_few_samples_lose_the_coverage_not_the_cadence() -> None:
    """The coverage needs twenty points; the cadence is measured from five."""
    analysis = analyze(
        stamps(START, 5, 300), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.enough_data is False
    assert analysis.coverage is None
    assert analysis.median_interval == 300
    assert analysis.recommendation == 2
    assert analysis.sample_count == 5


def test_a_sensor_below_the_horizon_still_has_a_cadence() -> None:
    """A battery reports at night, outside any sensible grid: that is still data.

    The interval and the sun's movement are properties of the sensor, so they are
    measured from every timestamp; only the path coverage needs samples inside
    the grid.
    """
    night = datetime(2026, 6, 21, 0, 0, tzinfo=UTC)

    def position(moment: datetime) -> tuple[float, float]:
        minutes = (moment - night).total_seconds() / 60
        return (90 + 0.25 * minutes) % 360, -20.0

    analysis = analyze(stamps(night, 40, 300), position, Grid(elevation_min=-5))
    assert analysis.sample_count == 40
    assert analysis.median_interval == 300.0
    assert analysis.coverage is None  # nothing of it is on the sun's path
    assert analysis.enough_data is True  # the cadence is measured, that is the point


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
    assert azimuth_gap_for(60) == 0.25
    assert azimuth_gap_for(900) == 3.75


def test_an_hourly_sensor_is_measured() -> None:
    """A forecast polls hourly; the old 30 minute cap left it without cadence."""
    analysis = analyze(
        stamps(START, 48, 3600), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.enough_data is True
    assert analysis.median_interval == 3600
    assert analysis.azimuth_jump_p95 == 15.0
    assert analysis.recommendation == 5


def test_a_silence_is_not_the_cadence() -> None:
    """An outage gap stays out of the jump percentile; the median survives it."""
    series = stamps(START, 10, 300) + stamps(START + timedelta(hours=5), 10, 300)
    analysis = analyze(series, make_position(), Grid(elevation_min=-5))
    assert analysis.median_interval == 300
    assert analysis.azimuth_jump_p95 == 1.25
    assert analysis.recommendation == 2


def test_a_slower_second_mode_is_still_the_cadence() -> None:
    """Alternating 5 and 15 minute gaps: the old 30 minute tolerance keeps both."""
    series = [START]
    for index in range(19):
        series.append(series[-1] + timedelta(seconds=300 if index % 2 == 0 else 900))
    analysis = analyze(series, make_position(), Grid(elevation_min=-5))
    assert analysis.median_interval == 300
    assert analysis.azimuth_jump_p95 == 3.75
    assert analysis.recommendation == 4


def test_a_daily_report_at_the_same_time_is_not_the_cadence() -> None:
    """24 hours bring the sun back: its endpoint distance says nothing.

    The jump set stops at six hours, so the recommendation comes from the median
    (the static rule) rather than from a ~0 degree endpoint difference.
    """
    analysis = analyze(
        stamps(START, 7, 24 * 3600), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.median_interval == 24 * 3600
    assert analysis.azimuth_jump_p95 is None
    assert analysis.recommendation is None
    assert analysis.enough_data is False


def test_two_values_are_not_a_percentile() -> None:
    """One pair supports the median, not a measured recommendation."""
    analysis = analyze(
        stamps(START, 2, 10), make_position(), Grid(elevation_min=-5)
    )
    assert analysis.median_interval == 10
    assert analysis.recommendation is None


def test_coverage_helpers() -> None:
    empty = SamplingAnalysis(sample_count=0, total_rows=0, enough_data=False)
    assert empty.coverage_at(1) is None
    assert empty.coverage_at(None) is None
    assert empty.coverage_text() == "-"

    full = SamplingAnalysis(
        sample_count=1, total_rows=1, enough_data=False, coverage={1: 0.5, 3: 0.25}
    )
    assert full.coverage_at(1) == 0.5
    assert full.coverage_text() == "1° 50 % · 3° 25 %"


def test_percentile_and_azimuth_jump() -> None:
    import pytest
    from spot_of_shade import sampling

    with pytest.raises(ValueError):
        sampling._percentile([], 0.5)
    assert sampling._azimuth_jump(350, 10) == 20
    assert sampling._azimuth_jump(10, 350) == 20


def test_the_percentile_uses_the_nearest_rank():
    """Ties-to-even picked one rank too low at 30, 70, 110 ... values."""
    from spot_of_shade.sampling import _percentile

    values = [float(index) for index in range(30)]
    # 0.95 * 30 = 28.5 -> the 29th value (index 28), not the 28th
    assert _percentile(values, 0.95) == 28.0
    # an odd count has a real middle; round(2.5) used to pick the second value
    assert _percentile([1.0, 2.0, 3.0, 4.0, 5.0], 0.5) == 3.0


def test_decimal_format_follows_the_language():
    from spot_of_shade.sampling import format_decimal

    assert format_decimal(4.25, "en") == "4.2"
    assert format_decimal(4.25, "de") == "4,2"
    assert format_decimal(4.25, "de-DE") == "4,2"
    assert format_decimal(14.0, "de") == "14,0"
