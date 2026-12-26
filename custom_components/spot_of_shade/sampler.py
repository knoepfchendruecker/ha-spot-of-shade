"""Turning state updates into measurements."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State
from homeassistant.util import dt as dt_util

from .const import SAMPLE_MIN_SPACING
from .values import power_to_watts, unit_is_supported

_LOGGER = logging.getLogger(__name__)

UNUSABLE_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN}


class Sampler:
    """Decide which state updates become measurements.

    Timestamps with different jobs live here, which is why they are in one
    object with names instead of loose attributes on the runtime:

    * ``last_stamp`` - the ``last_changed`` of the value that was handled last, so
      a plateau is not recorded twice - ``last_changed`` advances only when the
      value changes, while an attribute-only update must not count,
    * ``last_sample_stamp`` - the measurement time (``last_changed``) of the last
      accepted measurement, which enforces the minimum spacing,
    * ``last_sample_at`` - the wall clock of the last accepted measurement,
    * ``last_seen`` - the wall clock of the last report, even one with an
      unusable value, which feeds the stale-sensor repair,
    * the measurement time itself is the state's own timestamp, never "now": a
      delayed or restored value must not be attributed to the current sun.

    ``clock`` is injectable so tests do not have to fight the wall clock.

    Liveness follows ``state.last_reported``, not ``last_updated``: a plateau
    (same value, same attributes) still means the integration is talking, while
    a dead one stops reporting altogether.  The flip side is deliberate - an
    entity that re-renders a constant value from another source (template, group)
    reports on every source update, so a dead upstream stays invisible here.
    """

    def __init__(
        self,
        *,
        sensor: str,
        max_power: int,
        sun: Callable[[datetime], tuple[float, float]],
        add: Callable[..., bool],
        on_over_limit: Callable[[float], None] | None = None,
        clock: Callable[[], datetime] = dt_util.utcnow,
        interval: timedelta = timedelta(seconds=SAMPLE_MIN_SPACING),
    ) -> None:
        self.sensor = sensor
        self.max_power = max_power
        self._sun = sun
        self._add = add
        self.on_over_limit = on_over_limit
        self._clock = clock
        self._interval = interval
        self.last_stamp: datetime | None = None
        self.last_sample_at: datetime | None = None
        self.last_sample_stamp: datetime | None = None
        self.last_position: tuple[float, float] | None = None
        #: the unit that made the sensor unusable, None while conversion works
        self.unsupported_unit: str | None = None
        self._reported_units: set[str] = set()
        self.last_seen: datetime | None = None
        self._last_reported: datetime | None = None

    def seed(self, state: State | None, when: datetime | None) -> None:
        """Start the staleness clock at entry setup.

        The value that already sits in the entity is marked as handled: only the
        next real change becomes a measurement. A restored or republished value
        carries a fresh ``last_updated`` at startup, and recording it would put
        an old value at the current sun.
        """
        self.last_seen = None if when is None else dt_util.as_utc(when)
        self._last_reported = None if state is None else state.last_reported
        self.last_stamp = None if state is None else state.last_changed

    def skip(self, state: State | None) -> None:
        """Mark the current value as handled, e.g. after a reset.

        A reset empties the heatmap; the value standing in the entity now must
        not become its first measurement for the same reason as at setup. The
        spacing clock starts fresh as well: a reset map must not drop a real
        change just because it arrives within a minute of a pre-reset sample.
        """
        self.last_stamp = None if state is None else state.last_changed
        self.last_sample_stamp = None
        self.last_sample_at = None

    def sample(self, state: State | None) -> bool:
        """Record one measurement from the state, True if the heatmap changed."""
        if state is None:
            self.unsupported_unit = None
            return False
        now = self._clock()
        # The sensor is alive when Home Assistant *received* something new, even
        # if the value repeats or is unusable for the heatmap (wrong unit, not a
        # number, unavailable at the moment). A dead integration stops reporting
        # altogether, which is what the stale check must catch.
        reported = state.last_reported
        new_report = reported != self._last_reported
        if new_report:
            self._last_reported = reported
            self.last_seen = now
        if state.state in UNUSABLE_STATES:
            # missing/unavailable is reported by the missing/stale issues; the
            # unit flag must not keep its old repair issue alive next to them
            self.unsupported_unit = None
            return False
        watt = power_to_watts(state, self._reported_units)
        if watt is None:
            unit = state.attributes.get("unit_of_measurement")
            # only a unit problem is worth a repair issue; a non-numeric state is
            # covered by the stale check
            self.unsupported_unit = None if unit_is_supported(unit) else str(unit)
            return False
        self.unsupported_unit = None

        # last_changed is the value's own timestamp: it survives an attribute-only
        # update, which must not turn a plateau into a measurement. last_updated
        # would advance for those too.
        stamp = state.last_changed
        if (
            self.max_power
            and watt > self.max_power
            and self.on_over_limit is not None
            and (new_report or stamp != self.last_stamp)
        ):
            self.on_over_limit(watt)
        if stamp == self.last_stamp:
            return False
        moment = dt_util.as_utc(stamp)
        # The one-minute spacing belongs to the measurement time, not to the
        # moment the callback happens to run: a value closer to the last accepted
        # measurement is consumed now and must not be picked up by a later
        # heartbeat with its old sun position.
        if self.last_sample_stamp is not None:
            distance = (moment - self.last_sample_stamp).total_seconds()
            if distance < self._interval.total_seconds():
                self.last_stamp = stamp
                return False
        self.last_stamp = stamp
        if self.max_power and watt > self.max_power:
            return False

        azimuth, elevation = self._sun(moment)
        if self._add(azimuth, elevation, watt, at=moment):
            self.last_sample_at = now
            self.last_sample_stamp = moment
            # the window check in the runtime needs the place the sample went
            self.last_position = (azimuth, elevation)
            return True
        return False
