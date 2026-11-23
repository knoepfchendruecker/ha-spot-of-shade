"""A horizon estimated from what the panels actually produced.

A horizon file says, per azimuth, how high an obstacle stands: below that
elevation the sun is shaded.  WattMap has the data to estimate it - but only in
the form the measurements happen to have, so the result is an *apparent* horizon,
not a survey:

* cells carry the maximum ever seen, so a shadow that only appears in winter is
  hidden by the summer value.  The estimate therefore errs towards "too little
  obstacle", which makes a forecast too optimistic rather than too pessimistic.
* the lowest producing cell is where the panels *started* to work, which is the
  real horizon plus the inverter's cut-in.  At 3 % of the brightest cell that is
  a couple of degrees.
* nothing here knows about partial shading (a handrail, one row of modules); it
  reports the lowest elevation that ever produced.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .heatmap import NO_VALUE, Heatmap

#: azimuth resolution of the result; finer than this the cells are too sparse
STEP = 5
#: a cell counts as "producing" from this share of the brightest cell upwards
THRESHOLD_SHARE = 0.03
#: a horizon this high means "never unshaded" - above the sun's own maximum
NEVER = 90.0
#: how many buckets on each side the median filter looks at
SMOOTHING = 2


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


def _lowest_producing(heatmap: Heatmap, threshold: int, step: int) -> dict[int, float]:
    """Lowest elevation with production per azimuth bucket."""
    grid = heatmap.grid
    lowest: dict[int, float] = {}
    for index, value in enumerate(heatmap.maxima):
        if value == NO_VALUE or value < threshold:
            continue
        azimuth, elevation = grid.coordinates(index)
        bucket = int(azimuth // step) * step
        current = lowest.get(bucket)
        if current is None or elevation < current:
            lowest[bucket] = elevation
    return lowest


def _smooth(lowest: Mapping[int, float], step: int, window: int) -> dict[int, float]:
    """Median over the neighbours, so one outlier cell cannot fake an obstacle.

    Only buckets that measured something take part: an unmeasured neighbour must
    not drag the median towards the "never" value.
    """
    smoothed: dict[int, float] = {}
    for azimuth in lowest:
        neighbours = [
            lowest[azimuth + offset * step]
            for offset in range(-window, window + 1)
            if azimuth + offset * step in lowest
        ]
        neighbours.sort()
        smoothed[azimuth] = neighbours[len(neighbours) // 2]
    return smoothed


def estimate(
    heatmap: Heatmap,
    *,
    step: int = STEP,
    share: float = THRESHOLD_SHARE,
    window: int = SMOOTHING,
) -> Horizon:
    """Estimate the apparent horizon from the stored maxima."""
    reference = heatmap.reference
    if reference <= 0:
        # nothing measured at all: no horizon can be claimed
        return Horizon()
    threshold = max(1, int(reference * share))
    lowest = _smooth(_lowest_producing(heatmap, threshold, step), step, window)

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
            points.append(Point(azimuth=azimuth, elevation=round(elevation, 1)))
    # the file closes the circle: 360 is the same azimuth as 0
    points.append(
        Point(azimuth=360, elevation=points[0].elevation, measured=points[0].measured)
    )
    return Horizon(points=points, measured=measured, never=never)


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
            azimuth = int(round(float(parts[0]))) % 360
            elevation = float(parts[1])
        except ValueError:
            continue
        values[azimuth] = elevation
    return values


def deviations(
    ours: Horizon, theirs: Mapping[int, float], *, tolerance: float = 3.0
) -> list[dict[str, object]]:
    """Where our estimate and another horizon disagree by more than tolerance."""
    found: list[dict[str, object]] = []
    for point in ours.points:
        if point.azimuth == 360:
            continue
        other = theirs.get(point.azimuth)
        if other is None:
            continue
        if abs(other - point.elevation) > tolerance:
            found.append(
                {
                    "azimuth": point.azimuth,
                    "measured": point.elevation,
                    "given": round(other, 1),
                }
            )
    return found


def buckets_without_data(horizon: Horizon) -> Iterable[int]:
    return (point.azimuth for point in horizon.points if not point.measured)
