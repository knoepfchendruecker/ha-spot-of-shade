"""Estimating a horizon from what the panels produced."""

from __future__ import annotations

from spot_of_shade import horizon
from spot_of_shade.heatmap import NO_VALUE, Grid, Heatmap

GRID = Grid(
    azimuth_min=0, azimuth_span=360, elevation_min=0, elevation_max=90, cell_size=1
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
        # a fake clear-sky profile: higher sun, more power, 100 W right at the
        # edge - an unshaded panel still delivers a fifth of its peak there
        for elevation in range(int(horizon_elevation), 60, step):
            watt = 100 + int((elevation - horizon_elevation) * 10)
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
    # 3 W is under the noise floor of 2 % of 900 W, so the bucket measures at 30
    assert estimated.elevation_at(180) == 30


def test_the_median_filter_drops_a_single_outlier() -> None:
    """One cloudless gap at low elevation must not pull a bucket down."""
    points = _sun(horizon_elevation=20)
    points += [(180, 5, 900)]  # a lone producing cell far below the horizon
    estimated = horizon.estimate(_map(points))
    # without the filter this bucket would read 5; the neighbours keep it at 20
    assert estimated.elevation_at(180) >= 19


def test_the_horizon_is_the_cells_lower_bound() -> None:
    """A producing cell [20, 25) means the sun got above 20, not above 22."""
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=0, elevation_max=90, cell_size=5
    )
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    for elevation in range(20, 60, 5):
        index = grid.cell(180, elevation)
        assert index is not None
        heatmap.maxima[index] = 500
        heatmap.counts[index] = 1
    estimated = horizon.estimate(heatmap)
    assert estimated.elevation_at(180) == 20.0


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
    given = dict.fromkeys(range(0, 360, 5), 20.0)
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
    # the same elevation band, once in full sun and once in half shade
    points = [(120, elevation, 900) for elevation in range(5, 60, 5)]
    points += [(180, elevation, 200) for elevation in range(5, 60, 5)]
    lenient = horizon.estimate(_map(points), share=0.03)
    strict = horizon.estimate(_map(points), share=0.25)
    # 200 W against 900 W in the same band: production at 3 %, shade at 25 %
    assert lenient.elevation_at(180) == 5
    assert strict.elevation_at(180) == horizon.NEVER


def test_every_band_is_measured_against_itself() -> None:
    """Clear sky at 10 degrees is a third of clear sky at noon.

    A share of the whole map's best cell would lift the low rows out of reach -
    the reason the east of the first real run flipped to "never" at 25 %.
    """
    points = [(180, elevation, 150) for elevation in range(5, 25, 5)]
    points += [(180, elevation, 900) for elevation in range(25, 60, 5)]
    # the peak floor is pinned here, not taken from the default: this test is
    # about the band rule, and 150 W is 17 % of the map's best cell
    estimated = horizon.estimate(_map(points), share=0.25, peak=0.10)
    # 150 is 25 % of its own band, so it counts
    assert estimated.elevation_at(180) == 5


def test_one_stuck_spike_does_not_lift_its_band() -> None:
    """A maxima never decays, so one outlier would raise the bar forever."""
    points = [(azimuth, 30, 900) for azimuth in range(100, 220, 5)]
    points += [(140, 30, 5000)]  # a single stuck spike in the same band
    estimated = horizon.estimate(_map(points), share=0.25)
    # the band's reference stays near 900, so the ordinary cells still count
    assert estimated.elevation_at(120) == 30


def test_a_horizon_never_goes_below_the_horizon() -> None:
    """A panel produces a little below 0 degrees; the file must not say -1."""
    grid = Grid(
        azimuth_min=0, azimuth_span=360, elevation_min=-10, elevation_max=90,
            cell_size=1
    )
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    for elevation in range(-4, 30, 2):
        index = grid.cell(180, elevation)
        assert index is not None
        heatmap.maxima[index] = 500
        heatmap.counts[index] = 1
    estimated = horizon.estimate(heatmap)
    assert estimated.elevation_at(180) == 0.0


def test_two_directions_out_of_the_suns_reach_do_not_disagree() -> None:
    """90 vs 85 at north means the same thing; it is not a deviation."""
    # a south-facing balcony: nothing produces in the north
    points = [
        (azimuth, elevation, watt)
        for azimuth, elevation, watt in _sun(horizon_elevation=20)
        if 90 <= azimuth <= 270
    ]
    estimated = horizon.estimate(_map(points))
    assert estimated.elevation_at(0) == horizon.NEVER

    # the same horizon, except that the north says 85 instead of "never"
    theirs = {
        point.azimuth: point.elevation
        for point in estimated.points
        if point.azimuth != 360
    }
    for azimuth in (0, 5, 10):
        theirs[azimuth] = 85.0
    # both are out of the sun's reach there - no deviation worth reporting
    assert horizon.deviations(estimated, theirs, ignore_above=64.0) == []
    # without the sun's top the two spellings of "never" would be compared
    assert horizon.deviations(estimated, theirs) != []


def test_a_spike_in_a_narrow_band_becomes_the_reference() -> None:
    """The documented limit: the percentile needs cells to sort.

    Five cells are below the 95th percentile's reach, so the spike is the band
    and the ordinary cells fall out - a real notch that only a reset can undo.
    """
    points = [(azimuth, 30, 900) for azimuth in range(100, 125, 5)]
    points += [(110, 30, 5000)]
    estimated = horizon.estimate(_map(points), share=0.25)
    assert estimated.elevation_at(100) == horizon.NEVER


def test_a_spike_does_not_raise_the_floor_for_other_bands() -> None:
    """The floor came from the map's raw maximum, which is the spike's home."""
    points = [(azimuth, 10, 150) for azimuth in range(100, 142, 2)]
    points += [(azimuth, 60, 900) for azimuth in range(100, 142, 2)]
    points += [(120, 60, 5000)]  # a stuck spike, in the bright band
    estimated = horizon.estimate(_map(points), share=0.25, peak=0.10)
    # 150 W is far above 25 % of its own band; a ceiling tied to the raw 5000 W
    # would reject it, and that is the spike leaking into another band
    assert estimated.elevation_at(120) == 10


def test_a_direction_without_data_is_thin_not_an_obstacle() -> None:
    """A grid that does not cover north says nothing about it."""
    # 90 degrees was measured and stayed under the noise floor: that is evidence
    estimated = horizon.estimate(_map([(180, 30, 500), (90, 10, 5)]))
    assert estimated.elevation_at(90) == horizon.NEVER
    assert not estimated.is_thin(90)
    # 250 degrees was never measured at all: "never" there is not a survey
    assert estimated.elevation_at(250) == horizon.NEVER
    assert estimated.is_thin(250)
    deviation = horizon.deviations(estimated, {250: 0.0})[0]
    assert deviation["reason"] == "thin"


def test_a_cell_exactly_on_the_threshold_counts() -> None:
    """7 % of 100 W is 7.000000000000001, and 7 W must still count."""
    points = [(azimuth, 30, 100) for azimuth in range(100, 160, 5)]
    points += [(250, 30, 7)]
    # peak=0: the absolute floor would reject 7 % of the peak by design, and this
    # test is about the floating point, not about the floor
    estimated = horizon.estimate(_map(points), share=0.07, peak=0.0)
    assert estimated.elevation_at(250) == 30


def test_parse_ignores_a_non_finite_elevation() -> None:
    """1e309 is infinity; round() would overflow and abort the whole file."""
    text = "0\t1e309\n5\tnan\n10\t12.5\n"
    assert horizon.parse(text) == {10: 12.5}


def test_back_light_is_not_direct_sun() -> None:
    """A bifacial panel produces a few percent from the back at low sun.

    In a band an obstacle shades completely, the band's own best cell *is* that
    back light, so the relative test alone cannot reject it - which is how the
    east came out at 0-7 degrees against a wall of 63-85.
    """
    points = [(180, elevation, 400) for elevation in range(30, 60, 5)]
    points += [(azimuth, 3, 30) for azimuth in range(100, 140, 5)]
    relative_only = horizon.estimate(_map(points), share=0.25, peak=0.0)
    assert relative_only.elevation_at(120) == 3
    with_floor = horizon.estimate(_map(points), share=0.25, peak=0.10)
    assert with_floor.elevation_at(120) == horizon.NEVER


def test_unshaded_low_sun_clears_the_peak_floor() -> None:
    """The floor must not reject what the elevation band was introduced to save."""
    points = [(180, elevation, 1000) for elevation in range(30, 60, 5)]
    points += [(azimuth, 8, 250) for azimuth in range(100, 140, 5)]  # 25 % of peak
    estimated = horizon.estimate(_map(points), share=0.25, peak=0.10)
    assert estimated.elevation_at(120) == 8


def test_the_default_peak_floor_keeps_a_cell_at_fifteen_percent() -> None:
    """10 % is the shipped default on purpose: a real gap cell must survive.

    A cell at 15 % of the anchor is the western gap light here. A global floor at
    20 % rejects it - the calibration that was briefly proposed did exactly that
    before the seasons showed the floor cannot tell rear-side light from the gap -
    so this
    test pins that the default keeps it, and what the stricter value would cost.
    """
    points = [(azimuth, 60, 1000) for azimuth in range(200, 260, 5)]
    points += [(azimuth, 8, 150) for azimuth in range(100, 140, 5)]

    default = horizon.estimate(_map(points))
    assert default.elevation_at(120) == 8

    stricter = horizon.estimate(_map(points), peak=0.20)
    assert stricter.elevation_at(120) == horizon.NEVER


def test_the_reason_says_which_way_the_curves_differ() -> None:
    """`obstacle` said nothing: production under a wall and a phantom wall differ."""
    points = [(180, 10, 2), (180, 30, 500)]  # seen low, produced from 30
    estimated = horizon.estimate(_map(points))
    under = horizon.deviations(estimated, {180: 45.0})[0]
    over = horizon.deviations(estimated, {180: 10.0})[0]
    assert under["reason"] == "below"  # we see production under their obstacle
    assert over["reason"] == "above"  # we claim a wall they do not have


def test_a_gap_under_an_obstacle_is_reported_as_a_notch() -> None:
    """The sun under the trees: bright at 5, shadow at 10-25, bright again above.

    A horizon file carries one elevation per azimuth, so it has to write the
    lowest - and the summary has to say that production is not monotone.
    """
    points = [(280, 5, 600)]
    points += [(280, elevation, 20) for elevation in range(10, 30, 5)]
    points += [(280, elevation, 600) for elevation in range(30, 60, 5)]
    estimated = horizon.estimate(_map(points))
    assert estimated.elevation_at(280) == 5
    assert estimated.is_notched(280)
    assert not estimated.is_notched(180)


def test_a_plain_horizon_is_not_a_notch() -> None:
    """Shadow below, sun above: the ordinary case must not be flagged."""
    estimated = horizon.estimate(_map(_sun(horizon_elevation=25)))
    assert not estimated.is_notched(180)


def test_a_spike_in_a_narrow_top_band_does_not_raise_the_peak_floor() -> None:
    """A band at the top of the arc holds few cells, so its percentile is the max.

    Without the second percentile the anchor would be that spike, and the floor
    would blank bands it never touched - the same hazard one level up.
    """
    points = [
        (azimuth, elevation, 400)
        for elevation in range(20, 41)
        for azimuth in range(100, 142, 2)
    ]
    points += [(azimuth, 45, 500) for azimuth in range(100, 119, 2)]
    points += [(110, 45, 5000)]  # a spike in a ten-cell band
    estimated = horizon.estimate(_map(points), share=0.25)
    # 400 W against a 40 W anchor (not 500 W from the spike)
    assert estimated.elevation_at(120) == 20


def test_a_cell_straddling_a_bucket_edge_counts_from_its_centre() -> None:
    """At 2 degree cells a cell from 4 to 6 degrees belongs to the 5 degree bucket."""
    grid = Grid(
        azimuth_min=0,
        azimuth_span=360,
        elevation_min=0,
        elevation_max=90,
        cell_size=2,
    )
    index = grid.cell(4, 20)
    assert index is not None
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    heatmap.maxima[index] = 625
    heatmap.counts[index] = 1
    estimated = horizon.estimate(heatmap, share=0.25, peak=0.10)
    assert estimated.elevation_at(5) == 20.0


def test_parse_rounds_half_degrees_like_the_grid() -> None:
    """A compare file must land in the bucket the heatmap bins the angle into."""
    assert horizon.parse("180.5\t10\n") == {181: 10}
