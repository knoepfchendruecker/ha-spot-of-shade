"""Setup, status sensor, live sampling and basic image rendering."""

from __future__ import annotations

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from support import (
    ENTRY_DATA,
    NOON,
    _entity_id,
    _power,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_MAX_POWER,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


async def test_setup_creates_entities(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED

    image_id = _entity_id(hass, "image", "testentry_heatmap")
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert image_id is not None
    assert sensor_id is not None

    image_state = hass.states.get(image_id)
    assert image_state is not None
    assert image_state.attributes["entity_picture"].startswith(
        f"/api/image_proxy/{image_id}?token="
    )

    status = hass.states.get(sensor_id)
    assert status is not None
    assert status.state == "empty"
    assert status.attributes["grid"]["columns"] == 360
    assert status.attributes["grid"]["rows"] == 96
    assert status.attributes["stats"] == {
        "filled_cells": 0,
        "samples": 0,
        "reference_watt": None,
        "last_sample": None,
    }
    integration = await async_get_integration(hass, DOMAIN)
    # the status mirrors the manifest, so a version bump must not break this test
    assert status.attributes["version"] == integration.version


async def test_status_sensor_exposes_the_discard_limit(hass: HomeAssistant) -> None:
    """The card marks a live value above the limit as not recorded."""
    await _setup_entry(hass, {**ENTRY_DATA, CONF_MAX_POWER: 500})
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    status = hass.states.get(sensor_id) if sensor_id else None
    assert status is not None
    assert status.attributes["max_power"] == 500


async def test_sampling_records_maximum(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    # the value standing at setup is not a measurement; a later change is
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "420", _power(420))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 420

    freezer.tick(timedelta(seconds=61))
    hass.states.async_set("sensor.pv", "260", _power(260))
    await hass.async_block_till_done()
    # a minute of sun travel may reach the neighbouring cell, but the maximum
    # of the first cell must survive
    assert runtime.data.heatmap.reference == 420
    assert runtime.data.heatmap.sample_count == 2

    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert hass.states.get(sensor_id).state == "recording"


async def test_sampling_skips_values_faster_than_the_geometry(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "300", _power(300))
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set("sensor.pv", "310", _power(310))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.sample_count == 1


async def test_status_reports_a_missing_sensor(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    hass.states.async_remove("sensor.pv")
    entry.runtime_data.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(sensor_id).state == "sensor_missing"


async def test_max_power_discards_outliers(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 300
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "900", _power(900))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 0

    freezer.tick(timedelta(seconds=61))
    hass.states.async_set("sensor.pv", "250", _power(250))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1


async def test_kilowatt_sensor_is_converted(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "1.2", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done()
    assert runtime.data.heatmap.reference == 1200


async def test_image_renders_png(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.image import _render

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "800", _power(800))
    await hass.async_block_till_done()

    payload = await hass.async_add_executor_job(_render, runtime.data.heatmap, 1)
    assert payload.startswith(b"\x89PNG\r\n\x1a\n")
    assert b"IHDR" in payload

    scaled = await hass.async_add_executor_job(_render, runtime.data.heatmap, 3)
    assert scaled != payload
