"""Estimating a horizon from what the panels produced."""

from __future__ import annotations

from wattmap import horizon
from wattmap.heatmap import NO_VALUE, Grid, Heatmap

GRID = Grid(
    azimuth_min=0, azimuth_span=360, elevation_min=0, elevation_max=90, bin_size=1
)


def _map(points: list[tuple[float, float, int]]) -> Heatmap:
    heatmap = Heatmap(GRID, [NO_VALUE] * GRID.size, [0] * GRID.size)
    for azimuth, elevation, watt in points:
        index = GRID.cell(azimuth, elevation)
        assert index is not None, (azimuth, elevation)
        heatmap.maxima[index] = max(heatmap.maxima[index], watt)
        heatmap.counts[index] += 1
    return heatmap


def _sun(*, horizon_elevation: float, step: int = 1) -> list[tuple[float, float, int]]:
    """Production everywhere the sun is above the given horizon."""
    points = []
    for azimuth in range(0, 360, step):
        # a fake clear-sky profile: higher sun, more power, 20 W right at the edge
        for elevation in range(int(horizon_elevation), 60, step):
            watt = 20 + int((elevation - horizon_elevation) * 10)
            points.append((azimuth, elevation, watt))
    return points


def test_estimate_finds_a_flat_horizon() -> None:
    heatmap = _map(_sun(horizon_elevation=20))
    estimated = horizon.estimate(heatmap)
    assert estimated.points
    assert estimated.measured == 72  # every 5 degree bucket produced something
    for point in estimated.points:
        # the lowest producing cell, with the smoothing window of two buckets
        assert 20 <= point.elevation <= 21


def test_estimate_reports_azimuths_that_never_produced() -> None:
    """A north facing balcony: nothing in the north, so the horizon says "never"."""
    points = [
        (azimuth, elevation, watt)
        for azimuth, elevation, watt in _sun(horizon_elevation=20)
        if 120 <= azimuth <= 240
    ]
    estimated = horizon.estimate(_map(points))
    assert estimated.never > 0
    assert estimated.elevation_at(0) == horizon.NEVER
    assert estimated.elevation_at(180) is not None


def test_estimate_ignores_the_noise_floor() -> None:
    """Values far below the brightest cell are not production."""
    points = [(180, 5, 3)]  # 3 W against a 900 W reference
    points += [(180, 30, 900)]
    estimated = horizon.estimate(_map(points))
    # 3 W is under 3 % of 900 W, so the bucket measures at 30 degrees
    assert estimated.elevation_at(180) == 30


def test_the_median_filter_drops_a_single_outlier() -> None:
    points = _sun(horizon_elevation=20)
    points += [(180, 50, 900)]  # a lone cell high up must not lift the bucket
    estimated = horizon.estimate(_map(points))
    assert 20 <= estimated.elevation_at(180) <= 21


def test_the_file_closes_the_circle() -> None:
    estimated = horizon.estimate(_map(_sun(horizon_elevation=15)))
    text = estimated.as_text()
    lines = text.splitlines()
    assert len(lines) == 73  # 0..355 plus 360
    assert lines[0].split("\t")[0] == "0.0"
    assert lines[-1].split("\t")[0] == "360.0"
    assert lines[0].split("\t")[1] == lines[-1].split("\t")[1]
    # tab separated, one decimal
    for line in lines:
        azimuth, elevation = line.split("\t")
        float(azimuth)
        assert len(elevation.split(".")[1]) == 1


def test_an_empty_map_has_no_horizon() -> None:
    estimated = horizon.estimate(Heatmap.empty(GRID))
    assert estimated.points == []
    assert estimated.as_text() == "\n"


def test_parse_reads_the_file_format() -> None:
    values = horizon.parse("0.0\t85.0\n# a comment\n90.0\t12,5\n\n300.0  0.0\n")
    assert values[0] == 85.0
    assert values[90] == 12.5  # decimal comma tolerated
    assert values[300] == 0.0


def test_deviations_only_report_real_differences() -> None:
    estimated = horizon.estimate(_map(_sun(horizon_elevation=20)))
    given = {azimuth: 20.0 for azimuth in range(0, 360, 5)}
    given[180] = 40.0
    found = horizon.deviations(estimated, given)
    assert len(found) == 1
    assert found[0]["azimuth"] == 180
    assert found[0]["measured"] == 20.0
    assert found[0]["given"] == 40.0


def test_thin_buckets_are_those_without_evidence_below() -> None:
    """A value nobody could check at a lower elevation is "thin", not "obstacle"."""
    # production only from 30 degrees upwards: nothing was measured below it
    points = [(180, elevation, 500) for elevation in range(30, 60, 5)]
    horizon_map = horizon.estimate(_map(points))
    assert horizon_map.is_thin(180)

    # the same horizon, but the sun was seen lower and produced nothing
    points += [(180, elevation, 2) for elevation in range(0, 30, 5)]
    dense = horizon.estimate(_map(points))
    assert not dense.is_thin(180)


def test_a_higher_share_moves_the_horizon_up() -> None:
    """The threshold is the lever for the leafy season: it drops the dim low sun."""
    points = [(180, elevation, 30) for elevation in range(5, 25, 5)]
    points += [(180, elevation, 900) for elevation in range(25, 60, 5)]
    lenient = horizon.estimate(_map(points), share=0.03)
    strict = horizon.estimate(_map(points), share=0.10)
    assert lenient.elevation_at(180) < strict.elevation_at(180)
