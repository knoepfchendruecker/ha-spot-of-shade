"""Diagnostics download for a Spot of Shade config entry."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_LOCATION, DOMAIN, SAMPLE_MIN_SPACING
from .model import SpotOfShadeConfig, effective_location
from .runtime import SpotOfShadeRuntime

#: two decimals are about a kilometre - enough to reproduce a sun path, and far
#: less of an address than five
LOCATION_DECIMALS = 2


def _rounded_location(latitude: float, longitude: float) -> dict[str, float]:
    """Coordinates at diagnostic precision, not at home-address precision."""
    return {
        "latitude": round(latitude, LOCATION_DECIMALS),
        "longitude": round(longitude, LOCATION_DECIMALS),
    }


def _config_with_rounded_location(config: SpotOfShadeConfig) -> dict[str, Any]:
    """The stored config, with its own copy of the location rounded as well."""
    data = config.as_dict()
    location = data.get(CONF_LOCATION)
    if isinstance(location, Mapping):
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is not None and longitude is not None:
            data[CONF_LOCATION] = _rounded_location(latitude, longitude)
    return data


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[SpotOfShadeRuntime]
) -> dict[str, Any]:
    """Config, counters, the import history and the crop - not the pixel matrix.

    The crop and the suggestion are here because "the picture is not cut" and
    "why does it propose -90" were the first questions this integration ever had
    to answer, and both live in memory anyway. The location is diagnostic for a
    sun-path tool, but it is the owner's home: latitude and longitude are rounded
    to two decimals (about a kilometre), in both copies - the effective one and
    the one stored in the config.
    """
    runtime = entry.runtime_data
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
    # an entry without its own location still proposes bounds - from Home
    # Assistant's - so the file has to say which one was used, and it has to be
    # the same rule the suggestion used
    latitude, longitude, source = effective_location(hass, config)
    return {
        "integration_version": runtime.version,
        "config": _config_with_rounded_location(config),
        "labels": config.labels,
        "crop": crop,
        "location": {
            **_rounded_location(latitude, longitude),
            "source": source,
        },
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
