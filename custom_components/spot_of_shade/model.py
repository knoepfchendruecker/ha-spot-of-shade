"""The user facing configuration of one Spot of Shade instance."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BIN_SIZE,
    CONF_CROP,
    CONF_CROP_AZIMUTH_MAX,
    CONF_CROP_AZIMUTH_MIN,
    CONF_CROP_ELEVATION_MAX,
    CONF_CROP_ELEVATION_MIN,
    CONF_ELEVATION_MIN,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_SCALE,
    CONF_STALE_AFTER,
    CROP_AUTO,
    CROP_MANUAL,
    CROP_OFF,
    CROP_SUN,
    DEFAULT_AZIMUTH_MAX,
    DEFAULT_AZIMUTH_MIN,
    DEFAULT_BIN_SIZE,
    DEFAULT_CROP,
    DEFAULT_CROP_AZIMUTH_MAX,
    DEFAULT_CROP_AZIMUTH_MIN,
    DEFAULT_ELEVATION_MIN,
    DEFAULT_LABELS,
    DEFAULT_MAX_POWER,
    DEFAULT_SCALE,
    DEFAULT_STALE_AFTER,
    ELEVATION_TOP,
    LABELS_BEARINGS,
    LABELS_DEGREES,
    LABELS_NONE,
    MAX_SCALE,
    MIN_SCALE,
    STALE_AFTER_CHOICES,
)
from .heatmap import MAX_BIN_SIZE, MIN_BIN_SIZE, Grid
from .png import encodable_scale

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def effective_location(
    hass: HomeAssistant, config: SpotOfShadeConfig
) -> tuple[float, float, str]:
    """The coordinates the sun path is computed for, and where they came from.

    One rule for the observer, the bounds suggestion, the horizon export and the
    diagnostics: an entry without its own pair falls back to Home Assistant's, and
    a file that names the location has to name the same one the maths used.
    """
    if config.latitude is not None and config.longitude is not None:
        return config.latitude, config.longitude, "entry"
    return hass.config.latitude, hass.config.longitude, "home"


def stale_after_hours(value: Any) -> int:
    """The offered thresholds only; anything else falls back to the default.

    One rule for the stored data, the flow default and the flow's submit: a
    foreign value (an older entry, a hand-edited file, a stray form value) must
    neither fail the setup nor silently become a different threshold.
    """
    try:
        hours = int(value)
    except (TypeError, ValueError):
        return DEFAULT_STALE_AFTER
    return hours if hours in STALE_AFTER_CHOICES else DEFAULT_STALE_AFTER


@dataclass(frozen=True)
class SpotOfShadeConfig:
    """Everything the runtime needs, parsed and validated once."""

    name: str
    power_sensor: str
    max_power: int
    stale_after: int
    latitude: float | None
    longitude: float | None
    grid: Grid
    scale: int
    labels: str
    crop: str
    crop_azimuth_min: int
    crop_azimuth_max: int
    crop_elevation_min: int
    crop_elevation_max: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SpotOfShadeConfig:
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
        crop = str(data.get(CONF_CROP, DEFAULT_CROP))
        if crop not in (CROP_AUTO, CROP_OFF, CROP_MANUAL, CROP_SUN):
            crop = DEFAULT_CROP
        labels = str(data.get(CONF_LABELS, DEFAULT_LABELS))
        if labels not in (LABELS_NONE, LABELS_DEGREES, LABELS_BEARINGS):
            # an unknown value must not keep the entry from loading
            labels = DEFAULT_LABELS
        # how long a silent sensor may stay silent; the stored value is one of
        # the offered thresholds, everything else falls back instead of failing
        stale_after = stale_after_hours(data.get(CONF_STALE_AFTER))
        return cls(
            name=str(data.get(CONF_NAME) or "Spot of Shade"),
            labels=labels,
            crop=crop,
            stale_after=stale_after,
            crop_azimuth_min=int(
                data.get(CONF_CROP_AZIMUTH_MIN, DEFAULT_CROP_AZIMUTH_MIN)
            ),
            crop_azimuth_max=int(
                data.get(CONF_CROP_AZIMUTH_MAX, DEFAULT_CROP_AZIMUTH_MAX)
            ),
            crop_elevation_min=int(
                data.get(CONF_CROP_ELEVATION_MIN, grid.elevation_min)
            ),
            crop_elevation_max=int(
                data.get(CONF_CROP_ELEVATION_MAX, grid.elevation_max)
            ),
            power_sensor=str(data[CONF_POWER_SENSOR]),
            max_power=max(0, int(data.get(CONF_MAX_POWER, DEFAULT_MAX_POWER) or 0)),
            latitude=None if latitude is None else float(latitude),
            longitude=None if longitude is None else float(longitude),
            grid=grid,
            scale=min(
                min(
                    MAX_SCALE,
                    max(MIN_SCALE, int(data.get(CONF_SCALE, DEFAULT_SCALE))),
                ),
                # a hand-edited factor must still produce a picture the writer
                # accepts; a factor the flow derives is always below this
                encodable_scale(grid.columns, grid.rows, labels),
            ),
        )

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            CONF_NAME: self.name,
            CONF_POWER_SENSOR: self.power_sensor,
            CONF_MAX_POWER: self.max_power,
            CONF_STALE_AFTER: self.stale_after,
            CONF_AZIMUTH_MIN: self.grid.azimuth_min,
            CONF_AZIMUTH_MAX: self.grid.azimuth_max,
            CONF_ELEVATION_MIN: self.grid.elevation_min,
            CONF_BIN_SIZE: self.grid.bin_size,
            CONF_SCALE: self.scale,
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
