"""Sun position from astral (no Home Assistant imports).

The ``sun`` integration computes its azimuth/elevation attributes with exactly
these two astral functions, but only refreshes them every 2-4 minutes during
the day (``_PHASE_UPDATES`` in ``homeassistant/components/sun/entity.py``).
Spot of Shade therefore computes the position itself at the moment of a measurement,
which is the same number with an exact timestamp - and it is the only way to
place historical samples.
"""

from __future__ import annotations

from datetime import UTC, datetime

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
