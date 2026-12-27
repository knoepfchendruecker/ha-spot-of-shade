"""Power-sensor health and repair issues of one Spot of Shade entry.

The status sensor reads ``sensor_health()`` from here, and the repair registry
carries the three issue kinds: missing sensor, unsupported unit, and a source
that has been silent beyond the entry's own stale threshold.  Health checks
run on the heartbeat and immediately when a state event changes health or
the unsupported unit.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    ISSUE_SENSOR_MISSING,
    ISSUE_SENSOR_STALE,
    ISSUE_UNSUPPORTED_UNIT,
    SensorHealth,
)
from .data import SpotOfShadeData
from .model import SpotOfShadeConfig
from .sampler import Sampler

_LOGGER = logging.getLogger(__name__)


class HealthMonitor:
    """Health transitions and repair issues of one power sensor."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        config: SpotOfShadeConfig,
        *,
        sampler: Sampler,
        data: SpotOfShadeData,
        notify: Callable[[], None],
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._config = config
        self._sampler = sampler
        self._data = data
        self._notify = notify
        #: the one-shot listener that waits for the end of the bootstrap
        self._start_unsub: CALLBACK_TYPE | None = None
        self._issues: set[str] = set()
        #: the unit the unsupported_unit issue was raised for, so a change updates
        #: the issue instead of leaving the first unit on display
        self._unsupported_unit: str | None = None
        self._health = SensorHealth.OK

    @callback
    def sensor_health(self) -> SensorHealth:
        """What the configured power sensor currently is."""
        state = self._hass.states.get(self._config.power_sensor)
        if state is None:
            return SensorHealth.MISSING
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return SensorHealth.UNAVAILABLE
        return SensorHealth.OK

    @callback
    def needs_check(self) -> bool:
        """Whether a state event changed health or the unsupported unit."""
        return (
            self.sensor_health() != self._health
            or self._sampler.unsupported_unit != self._unsupported_unit
        )

    @callback
    def start(self) -> None:
        """Check immediately, or wait for the bootstrap to finish first."""
        if self._hass.state is CoreState.running:
            self.check()
        else:
            # The rest of the bootstrap is still loading integrations (MQTT
            # discovery among them). A source that only appears later would raise
            # a repair the next heartbeat deletes again, so wait for the start.
            self._start_unsub = self._hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._handle_started
            )

    @callback
    def _handle_started(self, _event: Event) -> None:
        """The bootstrap is done; now a missing source is really missing."""
        self._start_unsub = None
        if self._entry.state is not ConfigEntryState.LOADED:
            # the entry failed or was unloaded while starting; issues raised here
            # would belong to a runtime nobody unloads any more
            return
        self.check()

    def cancel_start_listener(self) -> None:
        """Stop waiting for the bootstrap start event."""
        if self._start_unsub is not None:
            self._start_unsub()
            self._start_unsub = None

    def _log_health(self, health: SensorHealth) -> None:
        """One line when the sensor is lost, one when it is back.

        Only on the transition: the heartbeat runs every minute, and the status
        sensor already carries the state between the two lines.
        """
        if health is SensorHealth.OK:
            _LOGGER.info(
                "Power sensor %s is available again", self._config.power_sensor
            )
        elif health is SensorHealth.MISSING:
            _LOGGER.info("Power sensor %s is missing", self._config.power_sensor)
        else:
            _LOGGER.info(
                "Power sensor %s is unavailable", self._config.power_sensor
            )

    @callback
    def check(self) -> None:
        """Health and repair issues run on the heartbeat and on health changes.

        The expensive part (sampling) stays in the sample path; a state event
        that only changes health (unavailable, missing, new unsupported unit)
        checks here so the status sensor and repair issues update immediately
        instead of waiting for the next 60 s heartbeat.
        """
        if self._hass.state is not CoreState.running:
            # bootstrap (and `starting`): other integrations are still loading
            # their entities; `is_running` would already be true there
            return
        health = self.sensor_health()
        if health != self._health:
            # the status sensor derives its state from this, so tell the entities
            # even when no measurement arrives
            self._log_health(health)
            self._health = health
            self._notify()
        self._async_set_issue(
            ISSUE_SENSOR_MISSING, health is SensorHealth.MISSING
        )
        unit = self._sampler.unsupported_unit
        if unit != self._unsupported_unit:
            # the issue id stays, the placeholder changes: delete and re-raise
            self._async_set_issue(ISSUE_UNSUPPORTED_UNIT, False)
            self._unsupported_unit = unit
        self._async_set_issue(
            ISSUE_UNSUPPORTED_UNIT, unit is not None, unit=unit or "-"
        )
        # Health of the *sensor*, not of the heatmap: a reset must not hide a
        # sensor that has been silent for days, and a sensor that never produced
        # an accepted sample must still be reported.
        seen = self._sampler.last_seen or self._data.last_sample_at
        hours = self._config.stale_after
        stale = (
            hours > 0
            and seen is not None
            and dt_util.utcnow() - seen > timedelta(hours=hours)
        )
        # A quiet source is often normal - an idle battery, a dark spell - so this
        # is a warning, and how long is acceptable is the entry's own choice.
        self._async_set_issue(
            ISSUE_SENSOR_STALE,
            stale,
            severity=ir.IssueSeverity.WARNING,
            hours=str(hours),
        )

    @callback
    def _async_set_issue(
        self,
        key: str,
        active: bool,
        *,
        severity: ir.IssueSeverity = ir.IssueSeverity.ERROR,
        **extra: str,
    ) -> None:
        issue_id = f"{key}_{self._entry.entry_id}"
        if active and issue_id not in self._issues:
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=severity,
                translation_key=key,
                translation_placeholders={
                    "name": self._config.name,
                    "entity": self._config.power_sensor,
                    **extra,
                },
            )
            self._issues.add(issue_id)
        elif not active and issue_id in self._issues:
            ir.async_delete_issue(self._hass, DOMAIN, issue_id)
            self._issues.discard(issue_id)

    @callback
    def clear(self) -> None:
        """Delete the issues of this entry when the runtime unloads."""
        for issue_id in list(self._issues):
            ir.async_delete_issue(self._hass, DOMAIN, issue_id)
        self._issues.clear()
