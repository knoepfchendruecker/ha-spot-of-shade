"""Sun position from astral (no Home Assistant imports).

The ``sun`` integration computes its azimuth/elevation attributes with exactly
these two astral functions, but only refreshes them every 2-4 minutes during
the day (``_PHASE_UPDATES`` in ``homeassistant/components/sun/entity.py``).
Spot of Shade therefore computes the position itself at the moment of a measurement,
which is the same number with an exact timestamp - and it is the only way to
place historical samples.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from math import asin, atan2, cos, degrees, hypot, pi, radians, sin

import astral
import astral.sun

DEFAULT_ELEVATION = 0.0


class SunPositioner:
    """Compute azimuth and elevation for a fixed observer."""

    def __init__(
        self,
        latitude: float,
        longitude: float,
        elevation: float | None = DEFAULT_ELEVATION,
    ) -> None:
        self._observer = astral.Observer(
            latitude=latitude,
            longitude=longitude,
            elevation=DEFAULT_ELEVATION if elevation is None else elevation,
        )

    @property
    def observer(self) -> astral.Observer:
        return self._observer

    def at(self, when: datetime) -> tuple[float, float]:
        """Return (azimuth, elevation) in degrees for a point in time."""
        point = when if when.tzinfo is not None else when.replace(tzinfo=UTC)
        point = point.astimezone(UTC)
        # azimuth() and elevation() each compute the whole solar position; one
        # call gives both numbers. elevation() is 90 - zenith with refraction.
        zenith, azimuth = astral.sun.zenith_and_azimuth(self._observer, point)
        return azimuth, 90.0 - zenith

    def path(
        self, start: datetime, end: datetime, step_minutes: int = 5
    ) -> list[list[float]]:
        """The sun's azimuth/elevation over a period, one point per step.

        The card draws the day's arc from this. Points below the horizon stay
        in the list; the card clips them to its own window.
        """
        step = timedelta(minutes=step_minutes)
        # iterate in UTC: adding to an aware local datetime walks wall-clock
        # readings, which invents an hour at the spring transition and drops one
        # in autumn
        point = start.astimezone(UTC)
        finish = end.astimezone(UTC)
        points: list[list[float]] = []
        while point < finish:
            azimuth, elevation = self.at(point)
            points.append([round(azimuth, 1), round(elevation, 1)])
            point += step
        return points

    def azimuth_profile(self, day: date) -> list[float | None]:
        """Elevation of the sun above the horizon for each whole azimuth.

        Index 0 is north, index 359 is one degree west of it. The value comes
        from the solar declination and the observer's latitude, not from
        sampling: a one-minute series can skip whole azimuth slots near the
        zenith, and a slot the sun did reach must not look like "never".

        A slot stays ``None`` when the sun never reaches that azimuth above the
        horizon on that day: the honest answer in a polar night and outside the
        arc at mid-latitudes. Near a zenith transit the azimuth is undefined;
        the formula still gives the elevation of the two transits for the slots
        it reaches.
        """
        declination = radians(
            astral.sun.sun_declination(
                (astral.sun.julianday(day) - 2451545.0) / 36525.0
            )
        )
        latitude = radians(self._observer.latitude)
        sin_latitude = sin(latitude)
        cos_latitude = cos(latitude)
        sin_declination = sin(declination)
        profile: list[float | None] = [None] * 360
        for azimuth in range(360):
            a = sin_latitude
            b = cos_latitude * cos(radians(azimuth))
            radius = hypot(a, b)
            if radius == 0 or abs(sin_declination) > radius:
                continue
            base = asin(sin_declination / radius)
            for elevation in (base - atan2(b, a), pi - base - atan2(b, a)):
                if not -pi / 2 <= elevation <= pi / 2:
                    continue
                value = degrees(elevation)
                current = profile[azimuth]
                if value >= 0 and (current is None or value > current):
                    profile[azimuth] = round(value, 1)
        return profile
