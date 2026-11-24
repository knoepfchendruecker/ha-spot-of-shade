"""Diagnostics download for a WattMap config entry."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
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
    return {
        "integration_version": runtime.version,
        "config": runtime.config.as_dict(),
        "grid": data.heatmap.summary(),
        "stats": data.stats.to_dict(),
        "window": runtime.window_info,
        "suggestion": runtime.suggestion,
        "progress": runtime.progress,
        "import_running": runtime.import_running,
        "data_version": data.version,
        "domain": DOMAIN,
    }
