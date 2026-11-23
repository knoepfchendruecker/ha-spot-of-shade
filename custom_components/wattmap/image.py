"""The heatmap image entity."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import DOMAIN, IMAGE_THROTTLE, MANUFACTURER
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
        self._last_rotate = None
        self._flush_handle: CALLBACK_TYPE | None = None
        self._unsub: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        self._last_version = self._runtime.data.pixel_version
        self._attr_image_last_updated = dt_util.utcnow()
        self._unsub = self._runtime.add_listener(self._async_refresh)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        if self._flush_handle is not None:
            self._flush_handle()
            self._flush_handle = None

    @callback
    def _async_refresh(self) -> None:
        """Only touch the image when its pixels changed, and at most every 30 s.

        A running import changes the data many times per second; rotating the
        token for every change would make the browser refetch the PNG all the
        time (the visible flicker) and burn CPU for nothing.
        """
        version = self._runtime.data.pixel_version
        if version == self._last_version:
            self.async_write_ha_state()
            return

        now = dt_util.utcnow()
        if (
            self._last_rotate is not None
            and now - self._last_rotate < timedelta(seconds=IMAGE_THROTTLE)
        ):
            self._schedule_flush(now)
            self.async_write_ha_state()
            return

        self._publish(version, now)

    @callback
    def _async_flush(self, _now) -> None:
        self._flush_handle = None
        self._async_refresh()

    @callback
    def _schedule_flush(self, now) -> None:
        if self._flush_handle is not None:
            return
        remaining = IMAGE_THROTTLE - (now - self._last_rotate).total_seconds()
        self._flush_handle = async_call_later(
            self.hass, max(1.0, remaining), self._async_flush
        )

    @callback
    def _publish(self, version: int, now) -> None:
        self._last_version = version
        self._last_rotate = now
        self._attr_image_last_updated = now
        self.async_update_token()
        self._cached = None
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Render (or return the cached) PNG."""
        version = self._runtime.data.pixel_version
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
