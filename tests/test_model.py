"""Tests for the configuration model."""

from __future__ import annotations

import pytest
from spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_CROP,
    CONF_CROP_AZIMUTH_MAX,
    CONF_CROP_AZIMUTH_MIN,
    CONF_CROP_ELEVATION_MAX,
    CONF_CROP_ELEVATION_MIN,
    CONF_ELEVATION_MIN,
    CONF_IMAGE_SCALE,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
)
from spot_of_shade.model import SpotOfShadeConfig

LOCATION = {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}}


def test_defaults() -> None:
    config = SpotOfShadeConfig.from_dict(
        {CONF_POWER_SENSOR: "sensor.pv", **LOCATION}
    )
    assert config.name == "Spot of Shade"
    assert config.grid.azimuth_min == 0
    assert config.grid.azimuth_span == 360
    # a new service starts with the full range: a battery reports at night
    assert config.grid.elevation_min == -90
    assert config.grid.cell_size == 1
    assert config.grid.size == 65_160  # 360 x (180 + 1) rows
    assert config.max_power == 0
    assert config.image_scale == 1
    assert config.latitude == 52.46
    assert config.longitude == 13.32


def test_missing_location_raises() -> None:
    with pytest.raises(ValueError, match="location is required"):
        SpotOfShadeConfig.from_dict({CONF_POWER_SENSOR: "sensor.pv"})
    with pytest.raises(ValueError, match="latitude and longitude"):
        SpotOfShadeConfig.from_dict(
            {CONF_POWER_SENSOR: "sensor.pv", CONF_LOCATION: {"latitude": 52.46}}
        )


def test_round_trip() -> None:
    data = {
        CONF_NAME: "Ost",
        CONF_POWER_SENSOR: "sensor.pv_ost",
        CONF_MAX_POWER: 800,
        CONF_AZIMUTH_MIN: 40,
        CONF_AZIMUTH_MAX: 200,
        CONF_ELEVATION_MIN: -12,
        CONF_CELL_SIZE: 3,
        CONF_IMAGE_SCALE: 2,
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


def test_location_is_rounded_to_five_decimals() -> None:
    data = {
        CONF_POWER_SENSOR: "sensor.pv",
        CONF_LOCATION: {"latitude": 52.51234, "longitude": 13.45678},
    }
    config = SpotOfShadeConfig.from_dict(data)
    assert config.latitude == 52.51234
    assert config.longitude == 13.45678
    assert config.as_dict()[CONF_LOCATION] == {
        "latitude": 52.51234,
        "longitude": 13.45678,
    }
    rounded = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_LOCATION: {"latitude": 52.51234567, "longitude": 13.45678912},
        }
    )
    assert rounded.latitude == 52.51235
    assert rounded.longitude == 13.45679


def test_wrapping_bounds() -> None:
    config = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_AZIMUTH_MIN: 300,
            CONF_AZIMUTH_MAX: 60,
            **LOCATION,
        }
    )
    assert config.grid.azimuth_span == 120
    assert config.grid.columns == 120


def test_values_are_clamped() -> None:
    config = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_IMAGE_SCALE: 42,
            CONF_MAX_POWER: -10,
            **LOCATION,
        }
    )
    # the cap is 20, but a 360 column grid cannot be encoded beyond 11x
    assert config.image_scale == 11
    assert config.max_power == 0

    # a coarse grid may use the full cap
    coarse = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_IMAGE_SCALE: 42,
            CONF_CELL_SIZE: 5,
            **LOCATION,
        }
    )
    assert coarse.image_scale == 20


def test_invalid_bounds_raise() -> None:
    with pytest.raises(ValueError):
        SpotOfShadeConfig.from_dict(
            {
                CONF_POWER_SENSOR: "sensor.pv",
                CONF_AZIMUTH_MIN: 400,
                **LOCATION,
            }
        )
    with pytest.raises(ValueError):
        SpotOfShadeConfig.from_dict(
            {
                CONF_POWER_SENSOR: "sensor.pv",
                CONF_CELL_SIZE: 7,
                **LOCATION,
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
            **LOCATION,
        }
    )
    assert config.crop == DEFAULT_CROP
    assert config.labels == DEFAULT_LABELS


def test_validate_cell_size_checks_the_range() -> None:
    from spot_of_shade.heatmap import MAX_CELL_SIZE, MIN_CELL_SIZE

    assert SpotOfShadeConfig.validate_cell_size(MIN_CELL_SIZE) == MIN_CELL_SIZE
    assert SpotOfShadeConfig.validate_cell_size(MAX_CELL_SIZE) == MAX_CELL_SIZE
    with pytest.raises(ValueError):
        SpotOfShadeConfig.validate_cell_size(MIN_CELL_SIZE - 1)


def test_round_trip_keeps_presentation_and_crop_options() -> None:
    data = {
        CONF_POWER_SENSOR: "sensor.pv",
        **LOCATION,
        CONF_LABELS: "bearings",
        CONF_CROP: "manual",
        CONF_CROP_AZIMUTH_MIN: 100,
        CONF_CROP_AZIMUTH_MAX: 250,
        CONF_CROP_ELEVATION_MIN: -12,
        CONF_CROP_ELEVATION_MAX: 60,
    }
    config = SpotOfShadeConfig.from_dict(data)
    again = SpotOfShadeConfig.from_dict(config.as_dict())
    assert again == config
    assert config.as_dict()[CONF_LABELS] == "bearings"
    assert config.as_dict()[CONF_CROP] == "manual"
    assert config.as_dict()[CONF_CROP_AZIMUTH_MIN] == 100
    assert config.as_dict()[CONF_CROP_AZIMUTH_MAX] == 250
    assert config.as_dict()[CONF_CROP_ELEVATION_MIN] == -12
    assert config.as_dict()[CONF_CROP_ELEVATION_MAX] == 60
