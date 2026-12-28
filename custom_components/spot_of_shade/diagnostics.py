"""Diagnostics download for a Spot of Shade config entry."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_ELEVATION_MIN,
    CONF_IMAGE_SCALE,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_STALE_AFTER,
    DIAGNOSTIC_LOCATION_DECIMALS,
    DOMAIN,
    SAMPLE_MIN_SPACING,
)
from .model import SpotOfShadeConfig
from .runtime import SpotOfShadeRuntime


def _rounded_location(latitude: float, longitude: float) -> dict[str, float]:
    """Coordinates at diagnostic precision, not at home-address precision."""
    return {
        "latitude": round(latitude, DIAGNOSTIC_LOCATION_DECIMALS),
        "longitude": round(longitude, DIAGNOSTIC_LOCATION_DECIMALS),
    }


def _config_with_rounded_location(config: SpotOfShadeConfig) -> dict[str, Any]:
    """The historical diagnostics config shape, with location rounded.

    The presentation and crop settings are published as their own top-level
    fields below, so this projection deliberately stays the pre-existing
    ten-key config object even though the model's full ``as_dict()`` also
    carries them.
    """
    return {
        CONF_NAME: config.name,
        CONF_POWER_SENSOR: config.power_sensor,
        CONF_MAX_POWER: config.max_power,
        CONF_STALE_AFTER: config.stale_after,
        CONF_AZIMUTH_MIN: config.grid.azimuth_min,
        CONF_AZIMUTH_MAX: config.grid.azimuth_max,
        CONF_ELEVATION_MIN: config.grid.elevation_min,
        CONF_CELL_SIZE: config.grid.cell_size,
        CONF_IMAGE_SCALE: config.image_scale,
        CONF_LOCATION: _rounded_location(config.latitude, config.longitude),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[SpotOfShadeRuntime]
) -> dict[str, Any]:
    """Config, counters, the import history and the crop - not the stored cells.

    The crop and the suggestion are here because "the picture is not cut" and
    "why does it propose -90" were the first questions this integration ever had
    to answer, and both live in memory anyway. The location is diagnostic for a
    sun-path tool, but it is the owner's home: latitude and longitude are rounded
    to two decimals (about a kilometre) in both copies, the config and the
    top-level location field.
    """
    runtime = getattr(entry, "runtime_data", None)
    if runtime is None:
        # A setup error before the runtime exists (missing location, invalid
        # config) must still yield a downloadable diagnostics file.
        return {
            "integration_version": "unknown",
            "entry_state": str(entry.state),
            "error": "runtime_unavailable",
            "domain": DOMAIN,
        }
    data = runtime.data
    # "the picture is cut to 100-250" needs the lever as well as the result, and
    # the crop mode lives in the options - nowhere else in this file reveals it
    config = runtime.config
    crop = {
        "mode": config.crop,
        "azimuth_min": config.crop_azimuth_min,
        "azimuth_max": config.crop_azimuth_max,
        "elevation_min": config.crop_elevation_min,
        "elevation_max": config.crop_elevation_max,
    }
    return {
        "integration_version": runtime.version,
        "config": _config_with_rounded_location(config),
        "labels": config.labels,
        "crop": crop,
        "location": _rounded_location(config.latitude, config.longitude),
        "grid": data.heatmap.summary(),
        "stats": data.stats.to_dict(),
        "window": runtime.window_info,
        "extent": runtime.extent_info,
        "suggestion": runtime.suggestion,
        "progress": runtime.progress,
        "import_running": runtime.import_running,
        "unsupported_unit": runtime.sampler.unsupported_unit,
        "data_version": data.version,
        "heartbeat": SAMPLE_MIN_SPACING,
        "domain": DOMAIN,
    }
