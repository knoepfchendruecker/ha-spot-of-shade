"""A horizon estimated from what the panels actually produced.

A horizon file says, per azimuth, how high an obstacle stands: below that
elevation the sun is shaded.  WattMap has the data to estimate it - but only in
the form the measurements happen to have, so the result is an *apparent* horizon,
not a survey:

* an obstacle's angular height does not change with the season, but the data
  does: a cell keeps its best moment, so shading that only happens sometimes -
  leaves in summer, a railing over part of the array, one cloudless gap - leaves
  a producing cell behind.  The estimate therefore leans towards "too little
  obstacle", and a curve cannot express "leaves from May to October" anyway.
* the lowest producing cell is where the panels *started* to work, which is the
  real horizon plus the inverter's cut-in.  A cell has to reach a share of the
  brightest cell *in its own elevation band*: clear sky at 10 degrees is about a
  third of clear sky at noon, so one global share either lets the diffuse floor
  through at low elevations or lifts unshaded cells out of reach there.
* the other direction is possible too: a dark winter can keep the lowest cells
  under that cut-in, so the estimate reports an obstacle where there was only
  weather.  ``thin`` marks the buckets where the claim rests on no evidence.
* nothing here knows about partial shading (a handrail, one row of modules); it
  reports the lowest elevation that ever produced.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from statistics import median

from .heatmap import NO_VALUE, Heatmap

#: azimuth resolution of the result; finer than this the cells are too sparse
STEP = 5
#: a cell counts as "producing" from this share of the brightest cell **in its
#: own elevation band** upwards. The band is what removes the elevation from the
#: question: diffuse sky light alone is 10-20 % of the local clear sky, so a
#: share above that measures direct sunlight, and it does so at every height.
THRESHOLD_SHARE = 0.25
#: an absolute floor stays anyway: a band that carries nothing but noise would
#: otherwise be its own reference and declare production. Share of the median band
#: reference.
NOISE_SHARE = 0.02
#: and a second, much higher absolute floor: a share of the array's own best cell.
#: A bifacial panel with the sun just above the horizon produces a few percent of
#: its rating from the back, and in a band that an obstacle shades completely the
#: band's own reference *is* that back light - so the relative test alone cannot
#: reject it.
#: A global floor cannot separate the two cases it faces here. Back light comes
#: from behind the panel: on this balcony the east at sunrise, where the cells at
#: 1-7 degrees are reached only from October to March. The west at 270-290 degrees
#: and 1-5 degrees is reached from March to September, and the light there is real
#: - the gap under the trees. Measured against the panorama: 10 % keeps the west
#: at 4-7 degrees and lets the eastern back light through; 20 % lifts the west to
#: 22-31 and turns eastern buckets into "never". 10 % keeps the real light; a
#: floor limited to the sector behind the array would be the real fix, but that
#: needs the panel's orientation, which the integration does not know.
PEAK_SHARE = 0.10
#: a horizon this high means "never unshaded" - above the sun's own maximum
NEVER = 90.0
#: how many buckets on each side the median filter looks at
SMOOTHING = 2
#: a bucket is "thin" when no measurement exists this far below its horizon -
#: or when it was never measured at all. The value then means "nothing was seen
#: down there", not "something blocks it"
THIN_MARGIN = 3.0
#: a cell exactly on the threshold counts. A share given in percent lands a hair
#: above the intended product (7 / 100 is 0.07000000000000001), and that must not
#: turn a cell of exactly 7 W into "not producing"
POWER_EPSILON = 1e-6


@dataclass(frozen=True, slots=True)
class Point:
    """One azimuth of the horizon."""

    azimuth: int
    elevation: float
    #: False when no bucket in the neighbourhood produced anything
    measured: bool = True


@dataclass(frozen=True, slots=True)
class Horizon:
    points: list[Point] = field(default_factory=list)
    #: buckets that carry production
    measured: int = 0
    #: buckets where nothing ever produced (always shaded, or the sun never goes)
    never: int = 0
    #: buckets whose value rests on no measurement below it, or on none at all -
    #: an obstacle or the weather, the data cannot say
    thin: frozenset[int] = frozenset()
    #: buckets where production dips into shadow above its own horizon: one value
    #: per azimuth cannot carry that, and the file writes the lowest one
    notched: frozenset[int] = frozenset()

    def is_thin(self, azimuth: int) -> bool:
        return azimuth % 360 in self.thin

    def is_notched(self, azimuth: int) -> bool:
        return azimuth % 360 in self.notched

    def elevation_at(self, azimuth: int) -> float | None:
        for point in self.points:
            if point.azimuth == azimuth:
                return point.elevation
        return None

    def as_text(self) -> str:
        """The file format: ``azimuth<TAB>elevation`` per 5 degrees, 0 to 360."""
        return "\n".join(
            f"{point.azimuth}.0\t{point.elevation:.1f}" for point in self.points
        ) + "\n"


def _band_thresholds(heatmap: Heatmap, share: float, peak: float) -> list[float]:
    """Per elevation band: the value a cell must reach to count as producing.

    The reference is the band's best cell, without its top five percent: a spike
    stays in the maxima forever - they are monotone - and one would otherwise
    lift a whole band out of reach. In a narrow band the percentile collapses to
    the maximum, where a spike cannot be told apart from the signal. Nothing
    below ``NOISE_SHARE`` of the median band reference counts as production,
    whichever band it sits in - and nothing below ``peak`` of the array's own best
    cell does either, which is what keeps back light out.
    """
    grid = heatmap.grid
    rows: list[list[int]] = [[] for _ in range(grid.rows)]
    for index, value in enumerate(heatmap.maxima):
        if value == NO_VALUE or heatmap.counts[index] <= 0:
            continue
        rows[index // grid.columns].append(value)
    best: list[int] = []
    for values in rows:
        if not values:
            best.append(0)
            continue
        values.sort(reverse=True)
        # nearest rank of the 95th percentile: in a band with the usual hundreds
        # of cells the brightest few do not set the bar, a stuck spike among them
        # cannot raise it for the whole band
        best.append(values[min(len(values) - 1, len(values) // 20)])
    measured = [value for value in best if value]
    if not measured:
        return []
    # the floor is a share of a *typical* band, not of the map's brightest cell:
    # that one is a raw maximum, so a single spike would raise the bar for bands
    # it never touched
    floor = max(1.0, median(measured) * NOISE_SHARE)
    # the anchor for the absolute floor gets the same percentile treatment: the
    # bands near the top of the sun's arc hold only a few cells each, where the
    # rule above collapses to the maximum - a spike sitting there would otherwise
    # raise the floor for the whole map, which is what the percentile prevents
    # one level down
    ordered = sorted(measured, reverse=True)
    ceiling = ordered[min(len(ordered) - 1, len(ordered) // 20)] * peak
    return [
        max(floor, ceiling, value * share) if value else max(floor, ceiling)
        for value in best
    ]


def _scan(
    heatmap: Heatmap, thresholds: list[float], step: int
) -> tuple[dict[int, float], dict[int, float], set[int]]:
    """Per bucket: lowest producing elevation, lowest measured, and notches.

    A notch is a measured cell that stayed under the threshold *between* two
    producing cells of the same bucket: production rises, drops into shadow and
    comes back. The sun shining under a tree from one particular angle looks like
    that, and a horizon file - one elevation per azimuth - cannot express it.
    """
    grid = heatmap.grid
    producing: dict[int, float] = {}
    seen: dict[int, float] = {}
    dark_above: set[int] = set()
    notched: set[int] = set()
    for index, value in enumerate(heatmap.maxima):
        if heatmap.counts[index] <= 0:
            continue  # the sun was never here in the recorded period
        azimuth, _centre = grid.coordinates(index)
        bucket = int(azimuth // step) * step
        # the horizon is where the sun got above: the cell's lower bound, not the
        # centre `coordinates()` reports (that one is for regridding)
        elevation = min(
            grid.elevation_min
            + (index // grid.columns) * grid.bin_size,
            grid.elevation_max,
        )
        if elevation < seen.get(bucket, 999.0):
            seen[bucket] = elevation
        if (
            value == NO_VALUE
            or value + POWER_EPSILON < thresholds[index // grid.columns]
        ):
            # rows ascend, so a dark cell above a producing one is shadow there
            if bucket in producing and elevation > producing[bucket]:
                dark_above.add(bucket)
            continue
        if bucket in dark_above:
            notched.add(bucket)
        if elevation < producing.get(bucket, 999.0):
            producing[bucket] = elevation
    return producing, seen, notched


def _smooth(lowest: Mapping[int, float], step: int, window: int) -> dict[int, float]:
    """Median over the neighbours, so one outlier cell cannot fake an obstacle.

    Only buckets that measured something take part: an unmeasured neighbour must
    not drag the median towards the "never" value.
    """
    smoothed: dict[int, float] = {}
    for azimuth in lowest:
        neighbours = [
            lowest[(azimuth + offset * step) % 360]
            for offset in range(-window, window + 1)
            if (azimuth + offset * step) % 360 in lowest
        ]
        neighbours.sort()
        smoothed[azimuth] = neighbours[len(neighbours) // 2]
    return smoothed


def estimate(
    heatmap: Heatmap,
    *,
    step: int = STEP,
    share: float = THRESHOLD_SHARE,
    peak: float = PEAK_SHARE,
    window: int = SMOOTHING,
) -> Horizon:
    """Estimate the apparent horizon from the stored maxima."""
    reference = heatmap.reference
    if reference <= 0:
        # nothing measured at all: no horizon can be claimed
        return Horizon()
    producing, seen, notched = _scan(
        heatmap, _band_thresholds(heatmap, share, peak), step
    )
    lowest = _smooth(producing, step, window)
    thin: set[int] = set()
    for azimuth in range(0, 360, step):
        elevation = lowest.get(azimuth)
        if elevation is None:
            if azimuth not in seen:
                # a grid that does not cover this direction says nothing about
                # it, and "never" would read as a surveyed obstacle
                thin.add(azimuth)
            continue
        if seen.get(azimuth, 999.0) > elevation - THIN_MARGIN:
            thin.add(azimuth)

    points: list[Point] = []
    measured = 0
    never = 0
    for azimuth in range(0, 360, step):
        elevation = lowest.get(azimuth)
        if elevation is None:
            never += 1
            points.append(Point(azimuth=azimuth, elevation=NEVER, measured=False))
        else:
            measured += 1
            # a panel produces a little below the geometric horizon (diffuse light,
            # tilt); a negative horizon would say "the obstacle stands below the
            # sky", which no forecast can use
            points.append(
                Point(azimuth=azimuth, elevation=round(max(0.0, elevation), 1))
            )
    # the file closes the circle: 360 is the same azimuth as 0
    points.append(
        Point(azimuth=360, elevation=points[0].elevation, measured=points[0].measured)
    )
    return Horizon(
        points=points,
        measured=measured,
        never=never,
        thin=frozenset(thin),
        notched=frozenset(notched),
    )


def parse(text: str) -> dict[int, float]:
    """Read a horizon file: one ``azimuth<tab>elevation`` pair per line."""
    values: dict[int, float] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";")):
            continue
        parts = stripped.replace(",", ".").split()
        if len(parts) < 2:
            continue
        try:
            azimuth = round(float(parts[0])) % 360
            elevation = float(parts[1])
        except (ValueError, OverflowError):
            continue
        if not isfinite(elevation):
            continue
        values[azimuth] = elevation
    return values


def deviations(
    ours: Horizon,
    theirs: Mapping[int, float],
    *,
    tolerance: float = 3.0,
    ignore_above: float | None = None,
) -> list[dict[str, object]]:
    """Where our estimate and another horizon disagree by more than tolerance.

    ``ignore_above`` is the sun's own maximum elevation: where both horizons sit
    above it, neither can shade anything, and the difference between 85 and 90
    would only be noise about how the "never" is spelled.
    """
    found: list[dict[str, object]] = []
    for point in ours.points:
        if point.azimuth == 360:
            continue
        other = theirs.get(point.azimuth)
        if other is None:
            continue
        if (
            ignore_above is not None
            and point.elevation >= ignore_above
            and other >= ignore_above
        ):
            continue
        if abs(other - point.elevation) > tolerance:
            if ours.is_thin(point.azimuth):
                # nothing was measured below our value, so it may be weather
                reason = "thin"
            elif point.elevation < other:
                # we saw production where the given horizon says an obstacle stands:
                # back light, or a gap under something
                reason = "below"
            else:
                # we claim an obstacle where the given horizon says the sky is open
                reason = "above"
            found.append(
                {
                    "azimuth": point.azimuth,
                    "measured": point.elevation,
                    "given": round(other, 1),
                    "reason": reason,
                }
            )
    return found
