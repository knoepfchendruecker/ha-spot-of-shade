"""Tests for the configuration model."""

from __future__ import annotations

import pytest

from wattmap.const import (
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
)
from wattmap.model import WattMapConfig


def test_defaults() -> None:
    config = WattMapConfig.from_dict({CONF_POWER_SENSOR: "sensor.pv"})
    assert config.name == "WattMap"
    assert config.grid.azimuth_min == 0
    assert config.grid.azimuth_span == 360
    assert config.grid.elevation_min == -5
    assert config.grid.bin_size == 1
    assert config.grid.size == 34_560
    assert config.max_power == 0
    assert config.scale == 1
    assert config.sample_interval == 60
    assert config.latitude is None


def test_round_trip() -> None:
    data = {
        CONF_NAME: "Ost",
        CONF_POWER_SENSOR: "sensor.pv_ost",
        CONF_MAX_POWER: 800,
        CONF_AZIMUTH_MIN: 40,
        CONF_AZIMUTH_MAX: 200,
        CONF_ELEVATION_MIN: -12,
        CONF_BIN_SIZE: 3,
        CONF_SCALE: 2,
        CONF_SAMPLE_INTERVAL: 120,
        CONF_LOCATION: {"latitude": 52.5, "longitude": 13.4, "radius": 100},
    }
    config = WattMapConfig.from_dict(data)
    assert config.grid.azimuth_span == 160
    assert config.grid.columns == 54
    assert config.latitude == 52.5
    assert config.longitude == 13.4

    again = WattMapConfig.from_dict(config.as_dict())
    assert again == config
    assert again.as_dict()[CONF_LOCATION] == {
        "latitude": 52.5,
        "longitude": 13.4,
    }


def test_wrapping_bounds() -> None:
    config = WattMapConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_AZIMUTH_MIN: 300,
            CONF_AZIMUTH_MAX: 60,
        }
    )
    assert config.grid.azimuth_span == 120
    assert config.grid.columns == 120


def test_values_are_clamped() -> None:
    config = WattMapConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_SCALE: 42,
            CONF_SAMPLE_INTERVAL: 1,
            CONF_MAX_POWER: -10,
        }
    )
    assert config.scale == 5
    assert config.sample_interval == 10
    assert config.max_power == 0


def test_invalid_bounds_raise() -> None:
    with pytest.raises(ValueError):
        WattMapConfig.from_dict(
            {
                CONF_POWER_SENSOR: "sensor.pv",
                CONF_AZIMUTH_MIN: 400,
            }
        )
    with pytest.raises(ValueError):
        WattMapConfig.from_dict(
            {
                CONF_POWER_SENSOR: "sensor.pv",
                CONF_BIN_SIZE: 7,
            }
        )
