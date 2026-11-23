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
    """Config, counters and the import history - but not the pixel matrix."""
    runtime = entry.runtime_data
    data = runtime.data
    return {
        "integration_version": runtime.version,
        "config": runtime.config.as_dict(),
        "grid": data.heatmap.summary(),
        "stats": data.stats.to_dict(),
        "progress": runtime.progress,
        "import_running": runtime.import_running,
        "data_version": data.version,
        "domain": DOMAIN,
    }
