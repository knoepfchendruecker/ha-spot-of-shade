"""Diagnostic sensor: what the heatmap currently contains."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, MANUFACTURER, SAMPLE_MIN_SPACING
from .runtime import WattMapRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[WattMapRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([WattMapStatusSensor(entry.runtime_data)])


class WattMapStatusSensor(SensorEntity):
    """Number of filled cells plus the details behind it."""

    _attr_has_entity_name = True
    _attr_translation_key = "status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chart-scatter-plot"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "empty",
        "recording",
        "importing",
        "sensor_missing",
        "sensor_unavailable",
    ]

    def __init__(self, runtime: WattMapRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{runtime.entry.entry_id}_status"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, runtime.entry.entry_id)},
            "name": runtime.config.name,
            "manufacturer": MANUFACTURER,
            "model": "PV heatmap",
        }
        self._unsub: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._runtime.add_listener(self._async_refresh)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @callback
    def _async_refresh(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        """A readable state - the numbers live in the attributes."""
        runtime = self._runtime
        health = runtime.sensor_health()
        if health == "missing":
            return "sensor_missing"
        if health == "unavailable":
            return "sensor_unavailable"
        if runtime.import_running:
            return "importing"
        if runtime.data.heatmap.filled_cells == 0:
            return "empty"
        return "recording"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self._runtime.data
        grid = data.grid
        attributes: dict[str, Any] = {
            "version": self._runtime.version,
            "source_sensor": self._runtime.config.power_sensor,
            "grid": {
                "azimuth_min": grid.azimuth_min,
                "azimuth_span": grid.azimuth_span,
                "elevation_min": grid.elevation_min,
                "elevation_max": grid.elevation_max,
                "bin_size": grid.bin_size,
                "columns": grid.columns,
                "rows": grid.rows,
            },
            "cells": grid.size,
            "filled_cells": data.heatmap.filled_cells,
            "samples": data.heatmap.sample_count,
            "reference_watt": None
            if data.heatmap.reference < 0
            else data.heatmap.reference,
            "last_sample": data.stats.get("last_sample"),
            "bin_size": grid.bin_size,
            "scale": self._runtime.config.scale,
            "heartbeat": SAMPLE_MIN_SPACING,
            "analysis": data.stats.get("analysis"),
            "last_import": data.stats.get("last_import"),
        }
        if self._runtime.progress:
            attributes["import_progress"] = self._runtime.progress
        return attributes
