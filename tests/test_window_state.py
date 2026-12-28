"""Tests for the derived window state of one entry."""

from __future__ import annotations

from spot_of_shade.bounds import Window
from spot_of_shade.const import (
    CONF_CELL_SIZE,
    CONF_CROP,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
    CONF_POWER_SENSOR,
)
from spot_of_shade.heatmap import Heatmap
from spot_of_shade.model import SpotOfShadeConfig
from spot_of_shade.window import WindowState


def _config(**extra: object) -> SpotOfShadeConfig:
    data = {
        CONF_POWER_SENSOR: "sensor.pv",
        CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32},
        CONF_CELL_SIZE: 5,
        CONF_ELEVATION_MIN: -90,
        **extra,
    }
    return SpotOfShadeConfig.from_dict(data)


def test_refresh_derives_unknown_then_cropped_state() -> None:
    config = _config()
    state = WindowState(config)
    heatmap = Heatmap.empty(config.grid)
    assert state.suggestion is None
    assert state.window == Window()
    assert state.window_info is None

    assert state.refresh(heatmap) is False
    assert state.window == Window()
    assert state.suggestion is not None
    assert state.suggestion["kind"] == "unknown"
    assert state.window_info is not None and state.window_info["cropped"] is False

    index = config.grid.cell(100, 20)
    assert index is not None
    heatmap.maxima[index] = 500
    heatmap.counts[index] = 1

    assert state.refresh(heatmap) is True
    assert state.window != Window()
    assert state.suggestion["kind"] == "pv"
    assert state.window_info["cropped"] is True


def test_should_follow_notices_a_rising_reference() -> None:
    """A higher reference raises the threshold and can shrink the crop."""
    config = SpotOfShadeConfig.from_dict(
        {
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_LOCATION: {"latitude": 0.0, "longitude": 0.0},
            CONF_CELL_SIZE: 1,
            CONF_ELEVATION_MIN: -5,
            CONF_CROP: "auto",
        }
    )
    heatmap = Heatmap.empty(config.grid)
    for azimuth in range(0, 360, 10):
        for elevation in (-5, 30):
            index = config.grid.cell(azimuth, elevation)
            assert index is not None
            heatmap.maxima[index] = 100
            heatmap.counts[index] = 1
    state = WindowState(config)
    state.refresh(heatmap)
    assert state.window.rows == (0, 95)

    index = config.grid.cell(180, 30)
    assert index is not None
    heatmap.maxima[index] = 10000
    assert state.should_follow(heatmap, 180, 30) is True
    state.refresh(heatmap)
    assert state.window.rows == (4, 95)


def test_should_follow_only_applies_to_auto_crop() -> None:
    config = _config()
    heatmap = Heatmap.empty(config.grid)
    index = config.grid.cell(100, 20)
    assert index is not None
    heatmap.maxima[index] = 500
    heatmap.counts[index] = 1

    assert WindowState(config).should_follow(heatmap, 100, 20) is True
    off = WindowState(_config(**{CONF_CROP: "off"}))
    assert off.should_follow(heatmap, 100, 20) is False
