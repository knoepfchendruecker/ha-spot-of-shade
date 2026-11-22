"""The heatmap image entity."""

from __future__ import annotations

import logging

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, MANUFACTURER
from .heatmap import Heatmap
from .png import encode_gray
from .runtime import WattMapRuntime

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[WattMapRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([WattMapHeatmapImage(entry.runtime_data)])


def _device_info(runtime: WattMapRuntime) -> dict[str, object]:
    return {
        "identifiers": {(DOMAIN, runtime.entry.entry_id)},
        "name": runtime.config.name,
        "manufacturer": MANUFACTURER,
        "model": "PV heatmap",
    }


class WattMapHeatmapImage(ImageEntity):
    """Grey-scale heatmap of power over sun position."""

    _attr_content_type = "image/png"
    _attr_has_entity_name = True
    _attr_translation_key = "heatmap"

    def __init__(self, runtime: WattMapRuntime) -> None:
        super().__init__(runtime.hass)
        self._runtime = runtime
        self._attr_unique_id = f"{runtime.entry.entry_id}_heatmap"
        self._attr_device_info = _device_info(runtime)
        self._cached: tuple[int, int, bytes] | None = None
        self._last_version = -1
        self._unsub: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        self._last_version = self._runtime.data.version
        self._attr_image_last_updated = dt_util.utcnow()
        self._unsub = self._runtime.add_listener(self._async_refresh)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @callback
    def _async_refresh(self) -> None:
        """Only touch the image when its pixels changed.

        Progress notifications (an import reporting its chunks) must not rotate
        the token and throw the browser cache away.
        """
        version = self._runtime.data.version
        if version != self._last_version:
            self._last_version = version
            self._attr_image_last_updated = dt_util.utcnow()
            self.async_update_token()
            self._cached = None
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Render (or return the cached) PNG."""
        version = self._runtime.data.version
        scale = self._runtime.config.scale
        if self._cached is not None:
            cached_version, cached_scale, payload = self._cached
            if cached_version == version and cached_scale == scale:
                return payload

        snapshot = self._snapshot()
        payload = await self.hass.async_add_executor_job(
            _render, snapshot, scale
        )
        self._cached = (version, scale, payload)
        return payload

    def _snapshot(self) -> Heatmap:
        """Copy the arrays so the render can run in the executor."""
        heatmap = self._runtime.data.heatmap
        return Heatmap.from_arrays(
            heatmap.grid, list(heatmap.maxima), list(heatmap.counts)
        )


def _render(heatmap: Heatmap, scale: int) -> bytes:
    pixels = heatmap.brightness()
    return encode_gray(heatmap.grid.columns, heatmap.grid.rows, pixels, scale)
