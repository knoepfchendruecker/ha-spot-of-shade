"""Diagnostics download for a WattMap config entry."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .model import effective_location
from .runtime import WattMapRuntime


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[WattMapRuntime]
) -> dict[str, Any]:
    """Config, counters, the import history and the crop - not the pixel matrix.

    The crop and the suggestion are here because "the picture is not cut" and
    "why does it propose -90" were the first questions this integration ever had
    to answer, and both live in memory anyway. The location is diagnostic for a
    sun-path tool, but it is the owner's home: don't paste this file into a public
    issue unchanged.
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
        "config": config.as_dict(),
        "crop": crop,
        "location": {
            "latitude": latitude,
            "longitude": longitude,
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
        "domain": DOMAIN,
    }
