"""Sun observer and measurement cadence analysis derived from the recorder."""

from __future__ import annotations

import functools
import logging

from homeassistant.core import HomeAssistant

from .const import ANALYSIS_DAYS, ANALYSIS_MAX_CHUNK
from .model import WattMapConfig
from .recorder import async_collect_timestamps
from .sampling import SamplingAnalysis, analyze
from .sunpos import SunPositioner

_LOGGER = logging.getLogger(__name__)


def analysis_days(hass: HomeAssistant) -> int:
    """Days worth of history the cadence analysis may look at.

    Never more than the recorder keeps: the text tells the user which window was
    measured, so the number has to be the truth.
    """
    from .recorder import purge_keep_days  # noqa: PLC0415

    keep = purge_keep_days(hass)
    if keep is None or keep <= 0:
        return ANALYSIS_DAYS
    return max(1, min(ANALYSIS_DAYS, keep))


def build_sun_positioner(
    hass: HomeAssistant, config: WattMapConfig
) -> SunPositioner:
    """Observer for the configured GPS position, else Home Assistant's."""
    latitude = config.latitude
    longitude = config.longitude
    if latitude is None or longitude is None:
        latitude = hass.config.latitude
        longitude = hass.config.longitude
    return SunPositioner(latitude, longitude, hass.config.elevation)


async def async_analyze(
    hass: HomeAssistant, config: WattMapConfig, days: int | None = None
) -> SamplingAnalysis | None:
    """Measure the sensor cadence and recommend a bin size.

    Returns None when there is nothing to analyse (no recorder, no history).
    """
    window = days if days and days > 0 else analysis_days(hass)
    try:
        stamps = await async_collect_timestamps(
            hass,
            config.power_sensor,
            days=window,
            max_rows=ANALYSIS_MAX_CHUNK,
        )
    except Exception:  # noqa: BLE001 - recorder problems must not break a flow
        _LOGGER.debug("Reading history for the cadence analysis failed", exc_info=True)
        return None
    if not stamps:
        return None
    sun = build_sun_positioner(hass, config)
    return await hass.async_add_executor_job(
        functools.partial(analyze, stamps, sun.at, config.grid)
    )
