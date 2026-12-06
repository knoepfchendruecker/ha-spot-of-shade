"""Sun position from astral (no Home Assistant imports).

The ``sun`` integration computes its azimuth/elevation attributes with exactly
these two astral functions, but only refreshes them every 2-4 minutes during
the day (``_PHASE_UPDATES`` in ``homeassistant/components/sun/entity.py``).
Spot of Shade therefore computes the position itself at the moment of a measurement,
which is the same number with an exact timestamp - and it is the only way to
place historical samples.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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
        return (
            astral.sun.azimuth(self._observer, point),
            astral.sun.elevation(self._observer, point),
        )

    def path(
        self, start: datetime, end: datetime, step_minutes: int = 5
    ) -> list[list[float]]:
        """The sun's azimuth/elevation over a period, one point per step.

        The card draws the day's arc from this. Points below the horizon stay
        in the list; the card clips them to its own window.
        """
        step = timedelta(minutes=step_minutes)
        point = start
        points: list[list[float]] = []
        while point < end:
            azimuth, elevation = self.at(point)
            points.append([round(azimuth, 1), round(elevation, 1)])
            point += step
        return points

    def azimuth_profile(
        self, start: datetime, end: datetime, step_minutes: int = 1
    ) -> list[float | None]:
        """Elevation of the sun above the horizon for each whole azimuth.

        Index 0 is north, index 359 is one degree west of it. A slot stays
        ``None`` when the sun never reaches that azimuth above the horizon on
        that day, which is the honest answer in a polar night and outside the
        arc at mid-latitudes. Two samples in the same slot keep the higher
        elevation; one-minute steps fill every slot of the arc.
        """
        step = timedelta(minutes=step_minutes)
        point = start
        profile: list[float | None] = [None] * 360
        while point < end:
            azimuth, elevation = self.at(point)
            if elevation >= 0:
                slot = round(azimuth) % 360
                value = round(elevation, 1)
                current = profile[slot]
                if current is None or value > current:
                    profile[slot] = value
            point += step
        return profile
