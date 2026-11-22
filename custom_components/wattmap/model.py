"""The user facing configuration of one WattMap instance."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BIN_SIZE,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_SAMPLE_INTERVAL,
    CONF_SCALE,
    DEFAULT_AZIMUTH_MAX,
    DEFAULT_AZIMUTH_MIN,
    DEFAULT_BIN_SIZE,
    DEFAULT_ELEVATION_MIN,
    DEFAULT_MAX_POWER,
    DEFAULT_SAMPLE_INTERVAL,
    DEFAULT_SCALE,
    ELEVATION_TOP,
    MAX_SAMPLE_INTERVAL,
    MAX_SCALE,
    MIN_SAMPLE_INTERVAL,
    MIN_SCALE,
)
from .heatmap import Grid, MAX_BIN_SIZE, MIN_BIN_SIZE


@dataclass(frozen=True)
class WattMapConfig:
    """Everything the runtime needs, parsed and validated once."""

    name: str
    power_sensor: str
    max_power: int
    latitude: float | None
    longitude: float | None
    grid: Grid
    scale: int
    sample_interval: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WattMapConfig:
        location = data.get(CONF_LOCATION) or {}
        if location and not isinstance(location, Mapping):
            raise ValueError("location must be a mapping")
        latitude = location.get("latitude") if location else None
        longitude = location.get("longitude") if location else None
        grid = Grid.from_bounds(
            azimuth_min=int(data.get(CONF_AZIMUTH_MIN, DEFAULT_AZIMUTH_MIN)),
            azimuth_max=int(data.get(CONF_AZIMUTH_MAX, DEFAULT_AZIMUTH_MAX)),
            elevation_min=int(data.get(CONF_ELEVATION_MIN, DEFAULT_ELEVATION_MIN)),
            bin_size=int(data.get(CONF_BIN_SIZE, DEFAULT_BIN_SIZE)),
            elevation_max=ELEVATION_TOP,
        )
        return cls(
            name=str(data.get(CONF_NAME) or "WattMap"),
            power_sensor=str(data[CONF_POWER_SENSOR]),
            max_power=max(0, int(data.get(CONF_MAX_POWER, DEFAULT_MAX_POWER) or 0)),
            latitude=None if latitude is None else float(latitude),
            longitude=None if longitude is None else float(longitude),
            grid=grid,
            scale=min(MAX_SCALE, max(MIN_SCALE, int(data.get(CONF_SCALE, DEFAULT_SCALE)))),
            sample_interval=min(
                MAX_SAMPLE_INTERVAL,
                max(
                    MIN_SAMPLE_INTERVAL,
                    int(data.get(CONF_SAMPLE_INTERVAL, DEFAULT_SAMPLE_INTERVAL)),
                ),
            ),
        )

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            CONF_NAME: self.name,
            CONF_POWER_SENSOR: self.power_sensor,
            CONF_MAX_POWER: self.max_power,
            CONF_AZIMUTH_MIN: self.grid.azimuth_min,
            CONF_AZIMUTH_MAX: self.grid.azimuth_max,
            CONF_ELEVATION_MIN: self.grid.elevation_min,
            CONF_BIN_SIZE: self.grid.bin_size,
            CONF_SCALE: self.scale,
            CONF_SAMPLE_INTERVAL: self.sample_interval,
        }
        if self.latitude is not None and self.longitude is not None:
            data[CONF_LOCATION] = {
                "latitude": self.latitude,
                "longitude": self.longitude,
            }
        return data

    @staticmethod
    def validate_bin_size(value: int) -> int:
        if not MIN_BIN_SIZE <= value <= MAX_BIN_SIZE:
            raise ValueError(f"bin size must be {MIN_BIN_SIZE}..{MAX_BIN_SIZE}")
        return value
