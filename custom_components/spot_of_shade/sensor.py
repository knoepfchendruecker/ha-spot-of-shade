"""Diagnostic sensor: what the heatmap currently contains."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SAMPLE_MIN_SPACING, SensorHealth
from .entity import device_info, unique_id
from .runtime import SpotOfShadeRuntime

PARALLEL_UPDATES = 0


def _as_dict(record: Any) -> dict[str, Any] | None:
    """Publish a record the way it was published as a plain dict before."""
    return None if record is None else record.to_dict()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[SpotOfShadeRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([SpotOfShadeStatusSensor(entry.runtime_data)])


class SpotOfShadeStatusSensor(SensorEntity):
    """Number of filled cells plus the details behind it."""

    _attr_has_entity_name = True
    _attr_translation_key = "status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, runtime: SpotOfShadeRuntime) -> None:
        self._runtime = runtime
        self._attr_options = [
            "empty",
            "recording",
            "importing",
            "sensor_missing",
            "sensor_unavailable",
        ]
        self._attr_unique_id = unique_id(runtime.entry.entry_id, "status")
        self._attr_device_info = device_info(
            runtime.entry.entry_id, runtime.config.name
        )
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
        if health is SensorHealth.MISSING:
            return "sensor_missing"
        if health is SensorHealth.UNAVAILABLE:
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
            "entry_id": self._runtime.entry.entry_id,
            "source_sensor": self._runtime.config.power_sensor,
            "max_power": self._runtime.config.max_power,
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
            "last_sample": _as_dict(data.stats.last_sample),
            "bin_size": grid.bin_size,
            "scale": self._runtime.config.scale,
            "heartbeat": SAMPLE_MIN_SPACING,
            "analysis": data.stats.analysis,
            "last_import": _as_dict(data.stats.last_import),
            "suggestion": self._runtime.suggestion,
            "window": self._runtime.window_info,
        }
        if self._runtime.progress:
            attributes["import_progress"] = self._runtime.progress
        return attributes
