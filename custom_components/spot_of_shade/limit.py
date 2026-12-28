"""One persistent warning for live measurements above the configured limit.

A sensor that reports a spike gets one WARNING log line and one persistent
notification; repeated values during the next day refresh the same episode
instead of flooding the user.  The warning dismisses itself when the sensor
stays below the limit for a day.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .heatmap import round_watt

_LOGGER = logging.getLogger(__name__)

#: how long a live over-limit value keeps its persistent warning alive
LIMIT_WARNING_QUIET = timedelta(hours=24)


class LimitWarning:
    """The over-limit episode notification of one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        name: str,
        power_sensor: str,
        max_power: int,
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._name = name
        self._power_sensor = power_sensor
        self._max_power = max_power
        self._active = False
        self._last_violation: datetime | None = None
        self._task: asyncio.Task[None] | None = None
        self._closed = False

    @property
    def task(self) -> asyncio.Task[None] | None:
        """The background task that is creating the warning, if any."""
        return self._task

    def _notification_id(self) -> str:
        return f"{DOMAIN}_{self._entry.entry_id}_limit"

    def close(self) -> None:
        """Refuse new warnings as soon as the runtime is unloading."""
        self._closed = True

    @callback
    def exceeded(self, watt: float) -> None:
        """Start or refresh the warning for a live over-limit value."""
        if self._closed:
            return
        self._last_violation = dt_util.utcnow()
        if self._active:
            return
        self._active = True
        _LOGGER.warning(
            "Power sensor %s reported %.1f W above max_power %d W; values above "
            "the limit are discarded",
            self._power_sensor,
            watt,
            self._max_power,
        )
        self._task = self._entry.async_create_background_task(
            self._hass,
            self._async_show(watt),
            name=f"{DOMAIN} limit warning",
        )

    async def _async_show(self, watt: float) -> None:
        from homeassistant.components import persistent_notification

        from . import messages

        placeholders = {
            "name": self._name,
            "entity": self._power_sensor,
            "limit": str(self._max_power),
            "value": str(round_watt(watt)),
        }
        try:
            title = await messages.title(
                self._hass, "value_over_limit", **placeholders
            )
            body = await messages.message(
                self._hass, "value_over_limit", **placeholders
            )
            if self._closed:
                return
            persistent_notification.async_create(
                self._hass,
                body,
                title=title,
                notification_id=self._notification_id(),
            )
        except Exception:
            if not self._closed:
                # The episode must not look active without a notification: a
                # later over-limit value starts a new attempt.
                self._active = False
            _LOGGER.warning(
                "Could not create the Spot of Shade limit notification",
                exc_info=True,
            )

    @callback
    def check(self) -> None:
        """Dismiss the warning once the sensor was quiet for a whole day."""
        if not self._active or self._last_violation is None:
            return
        if dt_util.utcnow() - self._last_violation < LIMIT_WARNING_QUIET:
            return
        from homeassistant.components import persistent_notification

        self._active = False
        persistent_notification.async_dismiss(
            self._hass, self._notification_id()
        )

    async def async_close(self) -> None:
        """Cancel a pending warning task and dismiss the active notification."""
        self._closed = True
        if self._task is not None:
            # the warning task is not a fire-and-forget coroutine: it must not
            # create a notification after this runtime is gone
            task = self._task
            self._task = None
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if self._active:
            from homeassistant.components import persistent_notification

            persistent_notification.async_dismiss(
                self._hass, self._notification_id()
            )
            self._active = False
