"""Tests for the configuration model."""

from __future__ import annotations

import pytest
from spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BIN_SIZE,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_SCALE,
)
from spot_of_shade.model import SpotOfShadeConfig


def test_defaults() -> None:
    config = SpotOfShadeConfig.from_dict({CONF_POWER_SENSOR: "sensor.pv"})
    assert config.name == "Spot of Shade"
    assert config.grid.azimuth_min == 0
    assert config.grid.azimuth_span == 360
    # a new service starts with the full range: a battery reports at night
    assert config.grid.elevation_min == -90
    assert config.grid.bin_size == 1
    assert config.grid.size == 65_160  # 360 x (180 + 1) rows
    assert config.max_power == 0
    assert config.scale == 1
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
        CONF_LOCATION: {"latitude": 52.5, "longitude": 13.4, "radius": 100},
    }
    config = SpotOfShadeConfig.from_dict(data)
    assert config.grid.azimuth_span == 160
    assert config.grid.columns == 54
    assert config.latitude == 52.5
    assert config.longitude == 13.4

    again = SpotOfShadeConfig.from_dict(config.as_dict())
    assert again == config
    assert again.as_dict()[CONF_LOCATION] == {
        "latitude": 52.5,
        "longitude": 13.4,
    }


def test_wrapping_bounds() -> None:
    config = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_AZIMUTH_MIN: 300,
            CONF_AZIMUTH_MAX: 60,
        }
    )
    assert config.grid.azimuth_span == 120
    assert config.grid.columns == 120


def test_values_are_clamped() -> None:
    config = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_SCALE: 42,
            CONF_MAX_POWER: -10,
        }
    )
    # the cap is 20, but a 360 column grid cannot be encoded beyond 11x
    assert config.scale == 11
    assert config.max_power == 0

    # a coarse grid may use the full cap
    coarse = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_SCALE: 42,
            CONF_BIN_SIZE: 5,
        }
    )
    assert coarse.scale == 20


def test_invalid_bounds_raise() -> None:
    with pytest.raises(ValueError):
        SpotOfShadeConfig.from_dict(
            {
                CONF_POWER_SENSOR: "sensor.pv",
                CONF_AZIMUTH_MIN: 400,
            }
        )
    with pytest.raises(ValueError):
        SpotOfShadeConfig.from_dict(
            {
                CONF_POWER_SENSOR: "sensor.pv",
                CONF_BIN_SIZE: 7,
            }
        )


def test_from_dict_refuses_a_location_that_is_not_a_mapping() -> None:
    with pytest.raises(ValueError):
        SpotOfShadeConfig.from_dict(
            {CONF_POWER_SENSOR: "sensor.pv", CONF_LOCATION: "here"}
        )


def test_unknown_crop_and_labels_fall_back() -> None:
    from spot_of_shade.const import CONF_CROP, CONF_LABELS, DEFAULT_CROP, DEFAULT_LABELS

    config = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_CROP: "weird",
            CONF_LABELS: "weird",
        }
    )
    assert config.crop == DEFAULT_CROP
    assert config.labels == DEFAULT_LABELS


def test_validate_bin_size_checks_the_range() -> None:
    from spot_of_shade.heatmap import MAX_BIN_SIZE, MIN_BIN_SIZE

    assert SpotOfShadeConfig.validate_bin_size(MIN_BIN_SIZE) == MIN_BIN_SIZE
    assert SpotOfShadeConfig.validate_bin_size(MAX_BIN_SIZE) == MAX_BIN_SIZE
    with pytest.raises(ValueError):
        SpotOfShadeConfig.validate_bin_size(MIN_BIN_SIZE - 1)
