"""Integration tests against the Home Assistant test harness.

Run with the harness installed (see README):

    .venv-ha/bin/python -m pytest tests/test_integration.py
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockUser,
)

from custom_components.spot_of_shade import font
from custom_components.spot_of_shade.const import (
    ATTR_ENTRY_ID,
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BAND_SHARE,
    CONF_CELL_SIZE,
    CONF_CONFIRM,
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
    CONF_PEAK_FLOOR,
    CONF_POWER_SENSOR,
    CONF_SPREAD_GAPS,
    CONF_SPREAD_HOURS,
    CONF_STALE_AFTER,
    DOMAIN,
)
from custom_components.spot_of_shade.stats import ImportRecord

pytest_plugins = ["pytest_homeassistant_custom_component"]

ENTRY_DATA = {
    CONF_NAME: "Ost",
    CONF_POWER_SENSOR: "sensor.pv",
    CONF_MAX_POWER: 0,
    CONF_AZIMUTH_MIN: 0,
    CONF_AZIMUTH_MAX: 360,
    CONF_ELEVATION_MIN: -5,
    CONF_CELL_SIZE: 1,
    CONF_IMAGE_SCALE: 1,
    CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32},
}

# a frozen midday keeps every test that needs a real measurement independent of
# the wall clock (the harness location is San Diego, where the sun is down most
# of the day in UTC terms)
NOON = "2026-06-21 12:00:00+00:00"


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


def _power(watts: float, unit: str = "W") -> dict[str, str]:
    return {"unit_of_measurement": unit}


async def _setup_entry(
    hass: HomeAssistant, data: dict | None = None
) -> MockConfigEntry:
    assert await async_setup_component(hass, "persistent_notification", {})
    hass.states.async_set("sensor.pv", "0", _power(0))
    entry = MockConfigEntry(
        domain=DOMAIN, data=data or ENTRY_DATA, title="Ost", entry_id="testentry"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity_id(hass: HomeAssistant, domain: str, unique_id: str) -> str | None:
    registry = er.async_get(hass)
    return registry.async_get_entity_id(domain, DOMAIN, unique_id)


async def _setup_duo_entries(
    hass: HomeAssistant,
    first_data: dict | None = None,
    second_data: dict | None = None,
) -> tuple[MockConfigEntry, MockConfigEntry]:
    """Two loaded services on the same home, one per direction."""
    assert await async_setup_component(hass, "persistent_notification", {})
    hass.states.async_set("sensor.pv_charge", "0", _power(0))
    hass.states.async_set("sensor.pv_discharge", "0", _power(0))
    entries = []
    for entry_id, title, sensor, extra in (
        ("chargeentry", "Laden", "sensor.pv_charge", first_data),
        ("dischargeentry", "Entladen", "sensor.pv_discharge", second_data),
    ):
        data = dict(ENTRY_DATA)
        data.update(extra or {})
        data[CONF_NAME] = title
        data[CONF_POWER_SENSOR] = sensor
        entry = MockConfigEntry(
            domain=DOMAIN, data=data, title=title, entry_id=entry_id
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        entries.append(entry)
    await hass.async_block_till_done()
    return entries[0], entries[1]


async def _setup_trio_entries(
    hass: HomeAssistant,
    extras: list[dict | None] | None = None,
) -> tuple[MockConfigEntry, MockConfigEntry, MockConfigEntry]:
    """Three loaded services on the same home for the trio card."""
    assert await async_setup_component(hass, "persistent_notification", {})
    hass.states.async_set("sensor.pv_charge", "0", _power(0))
    hass.states.async_set("sensor.pv_direct", "0", _power(0))
    hass.states.async_set("sensor.pv_discharge", "0", _power(0))
    entries = []
    for index, (entry_id, title, sensor) in enumerate(
        (
            ("chargeentry", "Laden", "sensor.pv_charge"),
            ("directentry", "Direkt", "sensor.pv_direct"),
            ("dischargeentry", "Entladen", "sensor.pv_discharge"),
        )
    ):
        data = dict(ENTRY_DATA)
        data.update((extras[index] if extras else None) or {})
        data[CONF_NAME] = title
        data[CONF_POWER_SENSOR] = sensor
        entry = MockConfigEntry(
            domain=DOMAIN, data=data, title=title, entry_id=entry_id
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        entries.append(entry)
    await hass.async_block_till_done()
    return entries[0], entries[1], entries[2]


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


def _preselected_cell_size(result: dict) -> str:
    """The value the grid selector starts with."""
    for marker in result["data_schema"].schema:
        if getattr(marker, "schema", None) == CONF_CELL_SIZE:
            default = getattr(marker, "default", None)
            return default() if callable(default) else default
    raise AssertionError("the form has no grid selector")


def _selector_default(result: dict, key: str) -> str:
    """The value a selector of this form starts with."""
    for marker in result["data_schema"].schema:
        if getattr(marker, "schema", None) == key:
            default = getattr(marker, "default", None)
            return default() if callable(default) else default
    raise AssertionError(f"the form has no {key} selector")


async def test_config_flow_creates_entry(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.pv", "0", _power(0))

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Ost",
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_MAX_POWER: 0,
        },
    )
    assert result["step_id"] == "location"
    assert _selector_default(result, CONF_LOCATION) == {
        "latitude": round(hass.config.latitude, 5),
        "longitude": round(hass.config.longitude, 5),
    }

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    # the wizard asks for the picture first: the grid is storage, not display
    assert result["step_id"] == "image"
    assert set(result["data_schema"].schema) == {CONF_LABELS, CONF_CROP}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "bearings", CONF_CROP: "sun"}
    )
    assert result["step_id"] == "resolution"
    # without recorder data the recommendation falls back to one degree
    assert result["description_placeholders"]["recommendation"] == "1°"
    # and a new service starts with it: there is no stored grid to keep
    assert _preselected_cell_size(result) == "1"
    # no data is stored yet, so the text must not talk about a stored grid
    assert "stored_cell_size" not in result["description_placeholders"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "2"}
    )
    assert result["step_id"] == "history"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )
    assert result["type"] == "create_entry"
    assert result["title"] == "Ost"
    assert result["data"][CONF_CELL_SIZE] == 2
    assert result["data"][CONF_POWER_SENSOR] == "sensor.pv"
    assert result["data"][CONF_LABELS] == "bearings"
    assert result["data"][CONF_CROP] == "sun"
    # north of the equator the full circle keeps starting at north
    assert result["data"][CONF_AZIMUTH_MIN] == 0
    assert result["data"][CONF_AZIMUTH_MAX] == 360
    assert result["data"][CONF_LOCATION] == {
        "latitude": round(hass.config.latitude, 5),
        "longitude": round(hass.config.longitude, 5),
    }


async def test_location_step_rejects_an_empty_selection(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.config_flow import SpotOfShadeConfigFlow

    flow = SpotOfShadeConfigFlow()
    flow.hass = hass
    result = await flow.async_step_location({})
    assert result["type"] == "form"
    assert result["step_id"] == "location"
    assert result["errors"] == {"base": "location_required"}

    # clearing the map in the browser submits an empty mapping; it must reach
    # the step's localized error instead of voluptuous' raw key paths
    hass.states.async_set("sensor.pv", "0", _power(0))
    started = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    step = await hass.config_entries.flow.async_configure(
        started["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert step["step_id"] == "location"
    rejected = await hass.config_entries.flow.async_configure(
        step["flow_id"], {CONF_LOCATION: {}}
    )
    assert rejected["type"] == "form"
    assert rejected["step_id"] == "location"
    assert rejected["errors"] == {"base": "location_required"}


async def test_the_sensor_step_asks_how_long_a_sensor_may_be_silent(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.pv", "0", _power(0))

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert _selector_default(result, CONF_STALE_AFTER) == "72"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Ost",
            CONF_POWER_SENSOR: "sensor.pv",
            CONF_MAX_POWER: 0,
            CONF_STALE_AFTER: "168",
        },
    )
    assert result["step_id"] == "location"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )
    assert result["type"] == "create_entry"
    # the selector submits a string; the entry stores the hours as a number
    assert result["data"][CONF_STALE_AFTER] == 168


async def test_a_new_entry_south_of_the_equator_starts_at_south(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.pv", "0", _power(0))

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Süd", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_LOCATION: {"latitude": -33.87, "longitude": 151.21}},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )
    assert result["type"] == "create_entry"
    # the full circle starts at south, so the sun's arc over north sits in the
    # middle of the picture instead of on both edges
    assert result["data"][CONF_AZIMUTH_MIN] == 180
    assert result["data"][CONF_AZIMUTH_MAX] == 180


async def test_reconfigure_keeps_a_stored_anchor(hass: HomeAssistant) -> None:
    """An entry created before the anchor rule must not be re-anchored silently."""
    entry = await _setup_entry(
        hass,
        data={
            **ENTRY_DATA,
            CONF_LOCATION: {"latitude": -33.87, "longitude": 151.21},
        },
    )
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    # the form shows what is stored, not what the hemisphere would suggest
    assert _selector_default(result, CONF_AZIMUTH_MIN) == 0
    assert _selector_default(result, CONF_AZIMUTH_MAX) == 360
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert result["description_placeholders"] == {"name": "Ost"}
    await hass.async_block_till_done()
    assert entry.data[CONF_AZIMUTH_MIN] == 0
    assert entry.data[CONF_AZIMUTH_MAX] == 360


async def test_reconfigure_anchors_a_legacy_southern_entry(
    hass: HomeAssistant,
) -> None:
    data = {
        key: value
        for key, value in ENTRY_DATA.items()
        if key not in (CONF_AZIMUTH_MIN, CONF_AZIMUTH_MAX)
    }
    data[CONF_LOCATION] = {"latitude": -33.87, "longitude": 151.21}
    entry = await _setup_entry(hass, data=data)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    # an entry without stored bounds is offered the anchor
    assert _selector_default(result, CONF_AZIMUTH_MIN) == 180
    assert _selector_default(result, CONF_AZIMUTH_MAX) == 180
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_AZIMUTH_MIN] == 180
    assert entry.data[CONF_AZIMUTH_MAX] == 180


async def test_config_flow_rejects_wrong_unit(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "kWh"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_unit"}


async def test_the_import_steps_keep_their_own_switch(hass: HomeAssistant) -> None:
    """The history step spreads hours, the CSV step fills gaps - never each other.

    A stray `spread_gaps` key in the history schema made the toggle dead: its value
    landed under the wrong key and the handler never saw it.
    """
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    history = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_history"}
    )
    keys = set(history["data_schema"].schema)
    assert CONF_SPREAD_HOURS in keys
    assert CONF_SPREAD_GAPS not in keys

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    csv_form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    keys = set(csv_form["data_schema"].schema)
    assert CONF_SPREAD_GAPS in keys
    assert CONF_SPREAD_HOURS not in keys

    # the wizard's own history step carried the same corruption
    hass.states.async_set("sensor.pv2", "0", _power(0))
    wizard = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    wizard = await hass.config_entries.flow.async_configure(
        wizard["flow_id"],
        {CONF_NAME: "Neu", CONF_POWER_SENSOR: "sensor.pv2", CONF_MAX_POWER: 0},
    )
    wizard = await hass.config_entries.flow.async_configure(wizard["flow_id"], {})
    wizard = await hass.config_entries.flow.async_configure(
        wizard["flow_id"], {CONF_LABELS: "degrees", CONF_CROP: "auto"}
    )
    wizard = await hass.config_entries.flow.async_configure(
        wizard["flow_id"], {CONF_CELL_SIZE: "2"}
    )
    assert wizard["step_id"] == "history"
    keys = set(wizard["data_schema"].schema)
    assert CONF_SPREAD_HOURS in keys
    assert CONF_SPREAD_GAPS not in keys


async def test_import_history_form_formats_last_completion(hass: HomeAssistant) -> None:
    from zoneinfo import ZoneInfo

    from custom_components.spot_of_shade.stats import ImportRecord

    entry = await _setup_entry(hass)
    previous = dt_util.DEFAULT_TIME_ZONE
    dt_util.set_default_time_zone(ZoneInfo("Europe/Berlin"))
    try:
        hass.config.language = "de"
        entry.runtime_data.data.stats.last_import = ImportRecord(
            kind="history",
            duration=1.0,
            finished="2026-12-19T09:52:06.822951+00:00",
        )
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"next_step_id": "import_history"}
        )
        assert result["description_placeholders"]["last"] == "2026-12-19, 10:52"
        assert result["description_placeholders"]["name"] == "Ost"
    finally:
        dt_util.set_default_time_zone(previous)


async def test_options_menu(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "menu"
    assert result["description_placeholders"] == {"name": "Ost"}
    assert set(result["menu_options"]) == {
        "image",
        "import_history",
        "import_csv",
        "export_csv",
        "export_horizon",
        "reset",
    }


async def test_options_dialogs_name_the_service(hass: HomeAssistant) -> None:
    """Forms carry the config entry title, and cancelling reset names it."""
    entry = await _setup_entry(hass)
    hass.config_entries.async_update_entry(entry, title="Wohnung Ost")
    await hass.async_block_till_done()

    for step in ("image", "import_history", "import_csv", "export_horizon", "reset"):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"next_step_id": step}
        )
        assert result["type"] == "form"
        assert result["description_placeholders"]["name"] == "Wohnung Ost", step

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "reset"}
    )
    cancelled = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONFIRM: False}
    )
    assert cancelled["type"] == "abort"
    assert cancelled["reason"] == "reset_cancelled"
    assert cancelled["description_placeholders"] == {"name": "Wohnung Ost"}


async def test_csv_import_derives_the_position_from_a_timestamp(
    hass: HomeAssistant, freezer
) -> None:
    """A one-column export from a time series database: timestamp and watt.

    The row times are built from "now", so the clock has to be frozen: run after
    sunset, the sun of that moment is below the grid and both rows are skipped -
    which is what this test did every evening.
    """
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "moments.csv"
    source.write_text(
        f"{start.isoformat()},420\n"
        f"{(start + timedelta(minutes=5)).isoformat()},380\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    assert heatmap.sample_count == 2
    index = runtime.grid.cell(*runtime.sun.at(start))
    assert index is not None
    assert heatmap.maxima[index] == 420
    record = runtime.data.stats.last_import
    assert record is not None
    assert record.derived_samples == 2


async def test_csv_import_can_fill_the_gaps_between_samples(
    hass: HomeAssistant,
) -> None:
    """Two hourly values: two dots, or the arc the sun covered between them."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    # daylight, so the arc has cells to fill
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "hourly.csv"
    source.write_text(
        f"{start.isoformat()},420\n"
        f"{(start + timedelta(hours=1)).isoformat()},420\n",
        encoding="utf-8",
    )

    async def run(**kwargs) -> int:
        await runtime.start_import_csv(source, **kwargs)
        await hass.async_block_till_done()
        for _ in range(100):
            if not runtime.import_running:
                break
            await hass.async_block_till_done()
        await hass.async_block_till_done()
        return runtime.data.heatmap.sample_count

    assert await run() == 2
    assert runtime.data.stats.last_import is not None
    assert runtime.data.stats.last_import.spread_cells == 0

    runtime.data.reset()
    filled = await run(spread_gaps=True)
    assert filled > 5
    record = runtime.data.stats.last_import
    assert record is not None
    # the counters must agree with what is in the heatmap: the last row is merged
    # before the record is built, and the arc is counted as itself
    assert record.raw_samples == filled
    assert record.derived_samples == 2
    assert record.spread_cells == filled - 2
    assert record.to_dict()["counts"]["csv"]["cells_written"] == filled


async def test_csv_spread_covers_a_ten_minute_arc_and_does_not_spread_zero(
    hass: HomeAssistant,
) -> None:
    """A 10-minute Chronograf-style row set on a 1 degree grid.

    The arc between 11:00 and 11:10 must cover every cell the sun crossed; the
    0 W row at 11:10 is a measured dot, not a dark arc towards 11:20.
    """
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    start = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    middle = start + timedelta(minutes=10)
    end = start + timedelta(minutes=20)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "ten-minutes.csv"
    lines = []
    moment = start
    while moment <= end:
        for minute in range(10):
            row_time = moment + timedelta(minutes=minute)
            if row_time > end:
                break
            if row_time in (start, middle, end):
                watt = 0 if row_time == middle else 500
                lines.append(f'"{row_time.isoformat()}","{watt}"')
            else:
                lines.append(f'"{row_time.isoformat()}",')
        moment += timedelta(minutes=10)
    source.write_text(
        '"time","W.mean_value"\n' + "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(
        source, spread_gaps=True, fill_only=True, reset_first=True
    )
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    expected: set[int] = set()
    sample = start
    while sample < middle:
        index = runtime.grid.cell(*runtime.sun.at(sample))
        if index is not None:
            expected.add(index)
        sample += timedelta(seconds=1)
    for point in (middle, end):
        index = runtime.grid.cell(*runtime.sun.at(point))
        assert index is not None
        expected.add(index)
    actual = {index for index, count in enumerate(heatmap.counts) if count}
    assert actual == expected


async def test_csv_direct_low_sample_does_not_block_later_higher_spread(
    hass: HomeAssistant,
) -> None:
    """A low direct 41 W sample must not freeze cell 190/53 at 41 W."""
    entry = await _setup_entry(
        hass,
        {
            **ENTRY_DATA,
            CONF_LOCATION: {"latitude": 49.0239, "longitude": 8.3908},
            CONF_ELEVATION_MIN: -90,
        },
    )
    runtime = entry.runtime_data
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "april-days.csv"
    source.write_text(
        '"2026-04-21T13:41:00+02:00","36"\n'
        '"2026-04-21T13:51:00+02:00","41"\n'
        '"2026-04-21T14:01:00+02:00","63"\n'
        '"2026-04-22T13:42:00+02:00","695"\n'
        '"2026-04-22T13:52:00+02:00","720"\n'
        '"2026-04-23T13:43:00+02:00","713"\n'
        '"2026-04-23T13:53:00+02:00","726"\n',
        encoding="utf-8",
    )

    await runtime.start_import_csv(
        source, spread_gaps=True, fill_only=True, reset_first=True
    )
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    target = runtime.grid.cell(190, 53)
    assert target is not None
    assert heatmap.maxima[target] == 713
    assert heatmap.counts[target] == 4


async def test_the_import_never_paints_below_the_horizon(
    hass: HomeAssistant,
) -> None:
    """A value spread into the twilight would stay there forever."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    # sunset at this latitude and date is around 19:25 UTC
    start = datetime(2026, 6, 21, 19, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "sunset.csv"
    source.write_text(
        f"{start.isoformat()},300\n"
        f"{(start + timedelta(minutes=90)).isoformat()},120\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source, spread_gaps=True)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    filled = [i for i, count in enumerate(heatmap.counts) if count]
    assert filled  # the 19:00 value plus its arc
    assert all(runtime.grid.coordinates(i)[1] >= 0 for i in filled)


async def test_a_csv_import_plans_sun_positions_off_the_event_loop(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The expensive sun math must not run as a synchronous loop task."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    loop_thread = threading.get_ident()
    seen: list[int] = []
    original = runtime.sun.at

    def recording(when):
        seen.append(threading.get_ident())
        return original(when)

    monkeypatch.setattr(runtime.sun, "at", recording)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "moments.csv"
    source.write_text(
        "\n".join(
            f"{start + timedelta(minutes=5 * step)},420"
            for step in range(3)
        )
        + "\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source, spread_gaps=True)
    for _ in range(500):
        if not runtime.import_running:
            break
        await asyncio.sleep(0.005)

    assert not runtime.import_running
    assert runtime.data.heatmap.sample_count > 3
    assert seen
    assert loop_thread not in seen


async def test_cancelling_an_import_does_not_wait_for_the_planner(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A cancelled import returns while its worker still plans a discarded batch."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    started = threading.Event()
    release = threading.Event()
    original = runtime.sun.at

    def gated(when):
        started.set()
        release.wait(5)
        return original(when)

    monkeypatch.setattr(runtime.sun, "at", gated)
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "cancelled.csv"
    source.write_text(f"{start.isoformat()},420\n", encoding="utf-8")

    await runtime.start_import_csv(source)
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.005)
    assert started.is_set()

    try:
        await asyncio.wait_for(runtime.imports.async_cancel(), timeout=2)
    finally:
        release.set()
        await asyncio.sleep(0.05)

    assert not runtime.import_running
    assert runtime.imports.progress == {"phase": "cancelled"}


async def test_spread_gaps_does_nothing_without_timestamps(
    hass: HomeAssistant,
) -> None:
    """The help says it is pointless there; prove it instead of assuming."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "places.csv"
    source.write_text("180,30,420\n181,31,410\n", encoding="utf-8")

    await runtime.start_import_csv(source, spread_gaps=True)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert runtime.data.heatmap.sample_count == 2
    record = runtime.data.stats.last_import
    assert record is not None and record.spread_cells == 0


async def test_csv_import_and_export(hass: HomeAssistant, tmp_path) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    source = tmp_path / "test.csv"
    source.write_text(
        "azimuth,elevation,watt\n180,30,120\n180,30,90\n190,20,300\n",
        encoding="utf-8",
    )

    await runtime.start_import_csv(source)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    assert heatmap.filled_cells == 2
    assert heatmap.reference == 300
    assert heatmap.sample_count == 3

    response = await runtime.async_export_csv()
    assert isinstance(response, tuple) and len(response) == 2
    filename, url = response
    assert filename == "ost-heatmap.csv"
    assert url.startswith("/api/spot_of_shade/export/")
    assert "token=" in url
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    payload, name = ticket.read()
    assert name == filename
    lines = payload.decode("utf-8").splitlines()
    assert lines[0] == "azimuth,elevation,watt,count"
    assert len(lines) == 3
    assert not Path(hass.config.path("spot_of_shade", "exports")).exists()


async def test_csv_downloads_use_a_simple_name_and_retire_the_old_link(
    hass: HomeAssistant, freezer
) -> None:
    """A second export keeps the simple name; the client resolves collisions."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    first_name, first_url = await runtime.async_export_csv()
    second_name, second_url = await runtime.async_export_csv()
    assert first_name == second_name == "ost-heatmap.csv"
    assert runtime.export_ticket(first_url.split("token=", 1)[1]) is None
    assert runtime.export_ticket(second_url.split("token=", 1)[1]) is not None


async def test_reset_clears_data(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.heatmap.reference == -1


async def test_regrid_on_configuration_change(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "700", _power(700))
    await hass.async_block_till_done()
    await runtime.data.async_save()

    new_data = dict(ENTRY_DATA)
    new_data[CONF_CELL_SIZE] = 3
    hass.config_entries.async_update_entry(entry, data=new_data)
    await hass.async_block_till_done()

    for _ in range(50):
        current = entry.runtime_data
        if current is not None and current.data.heatmap.grid.cell_size == 3:
            break
        await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert entry.state is ConfigEntryState.LOADED
    assert runtime.data.heatmap.grid.cell_size == 3
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 700


async def test_wrapping_bounds(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_AZIMUTH_MIN] = 300
    data[CONF_AZIMUTH_MAX] = 60
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    assert runtime.data.heatmap.grid.columns == 120

    # a sample outside the arc must not be recorded
    runtime.add_measurement(180, 30, 500)
    assert runtime.data.heatmap.filled_cells == 0

    runtime.add_measurement(10, 30, 500)  # inside, after the wrap
    assert runtime.data.heatmap.filled_cells == 1


async def test_deep_elevation_window(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_ELEVATION_MIN] = -90
    entry = await _setup_entry(hass, data)
    grid = entry.runtime_data.data.heatmap.grid
    assert grid.rows == 181
    assert grid.size == 360 * 181


async def test_repair_issue_when_sensor_disappears(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass)
    hass.states.async_remove("sensor.pv")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}")
    assert issue is not None
    # a vanished entity needs action; only the silence check is a warning
    assert issue.severity is ir.IssueSeverity.ERROR

    hass.states.async_set("sensor.pv", "100", _power(100))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}") is None


async def test_repair_issue_when_sensor_is_silent(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "200", _power(200))
    await hass.async_block_till_done()

    runtime.sampler.seed(
        hass.states.get("sensor.pv"), dt_util.utcnow() - timedelta(hours=48)
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")
    assert issue is not None
    # a quiet source is often normal; the repair is a warning, not an error
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_placeholders["hours"] == "24"


async def test_the_stale_threshold_belongs_to_the_entry(
    hass: HomeAssistant,
) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 336})
    runtime = entry.runtime_data
    state = hass.states.get("sensor.pv")
    registry = ir.async_get(hass)

    runtime.sampler.seed(state, dt_util.utcnow() - timedelta(hours=30))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None

    runtime.sampler.seed(state, dt_util.utcnow() - timedelta(hours=400))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    issue = registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders["hours"] == "336"


async def test_never_warns_about_a_silent_sensor(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 0})
    runtime = entry.runtime_data
    runtime.sampler.seed(
        hass.states.get("sensor.pv"), dt_util.utcnow() - timedelta(days=30)
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None


async def test_the_stale_issue_clears_when_the_sensor_reports(
    hass: HomeAssistant,
) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    runtime = entry.runtime_data
    state = hass.states.get("sensor.pv")
    registry = ir.async_get(hass)

    runtime.sampler.seed(state, dt_util.utcnow() - timedelta(hours=48))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")

    runtime.sampler.seed(state, dt_util.utcnow())
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None


async def test_never_removes_an_existing_stale_issue(
    hass: HomeAssistant, freezer
) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    hass.states.async_set("sensor.pv", "200", _power(200))
    await hass.async_block_till_done()
    # no further write: the state keeps NOON as last_updated, so a reload seeds
    # the same old silence again - only the threshold can keep the issue away
    freezer.tick(timedelta(hours=48))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")

    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_STALE_AFTER: 0}
    )
    await hass.async_block_till_done()
    # the reload seeded the same old silence; only the threshold keeps it quiet -
    # under any positive value the next heartbeat would raise the issue again
    assert entry.runtime_data.sampler.last_seen == datetime.fromisoformat(NOON)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()

    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}") is None


async def test_reconfigure_preselects_the_stored_silence(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 336})

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "user"
    assert _selector_default(result, CONF_STALE_AFTER) == "336"

    # a form submit that does not touch the field keeps the stored value
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_AZIMUTH_MIN: 0,
            CONF_AZIMUTH_MAX: 360,
            CONF_ELEVATION_MIN: -5,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    # the flow asks the update listener to reload; let it finish before teardown
    await hass.async_block_till_done()
    assert entry.data[CONF_STALE_AFTER] == 336


async def test_the_export_message_links_the_file_by_name(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    """A relative /api link is caught by the frontend router: the click has to go
    to an absolute url, and the link text says which file it is."""
    from custom_components.spot_of_shade import http as http_module

    monkeypatch.setattr(http_module, "get_url", lambda hass_: "https://haus.example")
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)

    export = await hass.config_entries.options.async_init(entry.entry_id)
    exported = await hass.config_entries.options.async_configure(
        export["flow_id"], {"next_step_id": "export_csv"}
    )
    assert exported["reason"] == "csv_exported"
    assert exported["description_placeholders"]["name"] == "Ost"
    download = exported["description_placeholders"]["download"]
    name = entry.runtime_data.exporter.ticket.filename
    assert download.startswith('<a href="https://haus.example/api/spot_of_shade/export/')
    assert 'target="_blank"' in download
    assert f">{name}</a>" in download
    assert "?token=" in download
    assert "path" not in exported["description_placeholders"]


async def test_options_reset_and_export(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "650", _power(650))
    await hass.async_block_till_done()

    export = await hass.config_entries.options.async_init(entry.entry_id)
    assert export["type"] == "menu"
    exported = await hass.config_entries.options.async_configure(
        export["flow_id"], {"next_step_id": "export_csv"}
    )
    assert exported["type"] == "abort"
    assert exported["reason"] == "csv_exported"
    assert exported["description_placeholders"]["name"] == "Ost"

    reset = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        reset["flow_id"], {"next_step_id": "reset"}
    )
    assert form["type"] == "form"
    assert form["description_placeholders"] == {
        "name": "Ost",
        "filled": "1",
    }
    done = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONFIRM: True}  # type: ignore[dict-item]
    )
    assert done["type"] == "abort"
    assert done["reason"] == "data_reset"
    assert done["description_placeholders"] == {"name": "Ost"}
    assert runtime.data.heatmap.filled_cells == 0


async def test_service_rejects_unknown_entry(hass: HomeAssistant) -> None:
    from homeassistant.exceptions import ServiceValidationError

    await _setup_entry(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "import_history",
            {"entry_id": "does-not-exist", "start": "2026-11-01"},
            blocking=True,
        )


async def test_initial_import_marker_is_consumed(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data["initial_import"] = {"start": "2026-11-01", "include_lts": True}
    entry = await _setup_entry(hass, data)
    await hass.async_block_till_done()

    assert "initial_import" not in entry.data
    assert entry.state is ConfigEntryState.LOADED


async def test_image_proxy_serves_the_heatmap(hass: HomeAssistant, hass_client) -> None:
    import asyncio
    import struct

    # Put the entry where it is local solar noon now: the wall clock is not
    # frozen (the proxy needs a live auth token), so the sun must be up
    # regardless of when the suite runs.
    data = dict(ENTRY_DATA)
    now = dt_util.utcnow()
    utc_hours = now.hour + now.minute / 60 + now.second / 3600
    longitude = ((13.0 - utc_hours) * 15.0 + 180.0) % 360.0 - 180.0
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": longitude}
    await _setup_entry(hass, data)
    # a real pause keeps the auth token valid and gives the state a new
    # last_changed, so the change is a measurement (not the seeded standing value)
    await asyncio.sleep(0.01)
    hass.states.async_set("sensor.pv", "820", _power(820))
    await hass.async_block_till_done()

    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None

    client = await hass_client()
    response = await client.get(f"/api/image_proxy/{image_id}")
    assert response.status == 200
    assert response.content_type == "image/png"

    payload = await response.read()
    assert payload[:8] == b"\x89PNG\r\n\x1a\n"
    (width, height) = struct.unpack(">II", payload[16:24])
    # the first live sample makes auto crop follow it: the sun arc, frame band and
    # label line, not the full 360 degree grid
    assert (width, height) == (276, 82)


async def test_reconfigure_writes_data_and_lets_the_listener_reload(
    hass: HomeAssistant, monkeypatch
) -> None:
    entry = await _setup_entry(hass)
    flow_reloads: list[str] = []

    def _spy_schedule(entry_id: str) -> None:
        flow_reloads.append(entry_id)

    monkeypatch.setattr(
        hass.config_entries, "async_schedule_reload", _spy_schedule
    )

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    assert result["description_placeholders"]["name"] == "Ost"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    assert result["description_placeholders"]["name"] == "Ost"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_AZIMUTH_MIN: 0,
            CONF_AZIMUTH_MAX: 360,
            CONF_ELEVATION_MIN: -5,
        },
    )
    assert result["step_id"] == "reconfigure_resolution"
    assert result["description_placeholders"]["name"] == "Ost"
    assert result["description_placeholders"]["stored_cell_size"] == "1"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "3"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    # the flow must not schedule a reload of its own (HA 2026.12 breaks that)
    assert flow_reloads == []

    for _ in range(50):
        runtime = entry.runtime_data
        if runtime is not None and runtime.data.heatmap.grid.cell_size == 3:
            break
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data[CONF_CELL_SIZE] == 3
    # the factor is derived: 120 columns at 3 degrees need 6x
    assert entry.runtime_data.config.image_scale == 6
    assert entry.runtime_data.data.heatmap.grid.cell_size == 3


async def test_backfilled_measurement_keeps_its_timestamp(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    old = dt_util.utcnow() - timedelta(days=400)
    runtime.add_measurement(180, 30, 300, at=old)
    assert runtime.data.stats.last_sample.at == dt_util.as_utc(old)
    assert runtime.data.stats.last_sample.to_dict()["at"] == (
        dt_util.as_utc(old).isoformat()
    )

    # a CSV import carries no timestamp and must not fake a fresh measurement
    runtime.add_measurement(181, 31, 310)
    assert runtime.data.stats.last_sample.at == dt_util.as_utc(old)

    runtime.add_measurement(182, 32, 320, at=dt_util.utcnow())
    assert runtime.data.last_sample_at > old

    # the same stamp twice: the value that arrived last is what the sensor shows
    # (>= on purpose, unchanged since the first release), the cell keeps its max
    stamp = runtime.data.last_sample_at + timedelta(seconds=1)
    runtime.add_measurement(183, 33, 330, at=stamp)
    runtime.add_measurement(183, 33, 340, at=stamp)
    assert runtime.data.stats.last_sample.watt == 340
    assert runtime.data.heatmap.reference == 340


async def test_backfill_fills_only_the_hours_without_raw_data(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def fake_raw(hass_, entity_id, start, end):
        return [
            {
                "state": "400",
                "last_changed": day.replace(hour=10, minute=5),
            },
            {
                "state": "500",
                "last_changed": day.replace(hour=11, minute=5),
            },
        ]

    async def fake_statistics(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=hour),
                "end": day.replace(hour=hour + 1),
                "max": 100 + hour,
            }
            for hour in (9, 10, 11, 12, 13)
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", fake_raw)
    monkeypatch.setattr(backfill, "async_statistics", fake_statistics)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )

    assert result["counts"]["raw"]["merged"] == 2
    # hours 9, 12, 13 - not 10 and 11
    assert result["counts"]["lts"]["cells_written"] == 3
    assert result["counts"]["lts"]["hours_written"] == 3
    assert runtime.data.heatmap.filled_cells == 5


async def test_csv_import_reads_windows_1252(hass: HomeAssistant, caplog) -> None:
    """A German Excel CSV with umlaut bytes must not fail as unreadable."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    path = Path(hass.config.path("spot_of_shade", "imports", "windows-1252.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"S\xfcd;Elevation;Watt\n180;30;420\n")

    with caplog.at_level("WARNING", logger="custom_components.spot_of_shade.backfill"):
        await runtime.start_import_csv(path)
        for _ in range(100):
            await hass.async_block_till_done()
            if not runtime.import_running:
                break

    assert "Windows-1252" in caplog.text
    index = runtime.data.heatmap.grid.cell(180, 30)
    assert index is not None
    assert runtime.data.heatmap.maxima[index] == 420


async def test_failed_csv_import_persists_what_was_merged(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    path = Path(hass.config.path("spot_of_shade", "imports", "partial.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("180,30,100\n190,20,200\n200,10,300\n", encoding="utf-8")

    original = runtime.add_measurement
    seen = {"count": 0}

    def flaky(*args, **kwargs):
        seen["count"] += 1
        if seen["count"] > 1:
            raise RuntimeError("sensor exploded")
        return original(*args, **kwargs)

    runtime.add_measurement = flaky  # type: ignore[method-assign]
    await runtime.start_import_csv(path)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert runtime.data.heatmap.filled_cells == 1

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.data.heatmap.filled_cells == 1


async def test_corrupt_storage_starts_with_an_empty_heatmap(
    hass: HomeAssistant,
) -> None:
    import json

    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(
        json.dumps(
            {
                "version": 1,
                "minor_version": 1,
                "key": "spot_of_shade.testentry",
                "data": {
                    "data": {
                        "codec": "u32u16-zlib-b64",
                        "grid": {
                            "azimuth_min": 0,
                            "azimuth_span": 360,
                            "elevation_min": -5,
                            "elevation_max": 90,
                            "cell_size": 1,
                        },
                        "payload": "definitely not zlib",
                    },
                    "stats": {},
                },
            }
        ),
        encoding="utf-8",
    )

    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data.heatmap.filled_cells == 0


async def test_progress_does_not_rotate_the_image_token(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None
    before = hass.states.get(image_id).attributes["entity_picture"]

    runtime.imports.progress = {"phase": "history", "processed": 3, "total": 10}
    runtime.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] == before

    runtime.add_measurement(120, 40, 500, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] != before


def test_backfill_hour_helpers() -> None:
    from custom_components.spot_of_shade.backfill import (
        _hour_bucket,
        _intersecting_hours,
    )

    moment = dt_util.utc_from_timestamp(1_782_000_000).replace(minute=37, second=5)
    assert _hour_bucket(moment).minute == 0
    assert _hour_bucket(moment).second == 0
    assert len(_intersecting_hours(moment, moment + timedelta(days=1))) == 25
    three_hours = moment + timedelta(hours=3)
    five_minutes = moment + timedelta(minutes=5)
    assert len(_intersecting_hours(_hour_bucket(moment), three_hours)) == 4
    assert len(_intersecting_hours(_hour_bucket(moment), five_minutes)) == 1


async def test_options_csv_import_with_bad_upload_reports_an_error(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    assert entry.runtime_data.import_running is False

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    assert form["type"] == "form"

    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"file": "00000000-0000-0000-0000-000000000000"}
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": "csv_failed"}
    assert result["step_id"] == "import_csv"


async def test_the_standing_value_is_not_a_measurement(
    hass: HomeAssistant, freezer
) -> None:
    """A restored value must not enter the map at the current sun."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    # a sensor whose last value is three hours old when the entry is set up
    hass.states.async_set("sensor.pv", "300", _power(300))
    recorded_at = dt_util.utcnow()
    freezer.tick(timedelta(hours=3))

    entry = MockConfigEntry(domain=DOMAIN, data=dict(ENTRY_DATA), title="Ost")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    runtime = entry.runtime_data
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.last_sample_at is None
    assert runtime.sampler.last_stamp == recorded_at

    # the next real change is recorded at its own timestamp, not at "now"
    freezer.tick(timedelta(seconds=1))
    changed_at = dt_util.utcnow()
    hass.states.async_set("sensor.pv", "450", _power(450))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.last_sample_at is not None
    sample = runtime.data.stats.last_sample
    assert sample is not None
    assert sample.at == changed_at


async def test_an_attribute_update_is_not_a_new_measurement(
    hass: HomeAssistant, freezer
) -> None:
    """last_updated moves for attributes too; only last_changed is a new value."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "300", _power(300))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.sample_count == 1

    freezer.tick(timedelta(seconds=61))
    # same 300 W, but the attributes change (a poll, a forecast, a unit note)
    hass.states.async_set("sensor.pv", "300", {**_power(300), "forecast": 1})
    await hass.async_block_till_done()

    assert runtime.data.heatmap.sample_count == 1


async def test_a_reset_does_not_reread_the_standing_value(
    hass: HomeAssistant, freezer
) -> None:
    """The map starts empty; a value skipped before the reset stays skipped."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    # a change inside the minimum spacing is not accepted; its timestamp must not
    # leak into the fresh map through the reset
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set("sensor.pv", "600", _power(600))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 0

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "650", _power(650))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1


async def test_image_throttle_publishes_the_final_state(
    hass: HomeAssistant, freezer
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.spot_of_shade.const import IMAGE_THROTTLE

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None
    start = hass.states.get(image_id).attributes["entity_picture"]

    runtime.add_measurement(120, 40, 100, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    first = hass.states.get(image_id).attributes["entity_picture"]
    assert first != start

    freezer.tick(timedelta(seconds=5))
    runtime.add_measurement(130, 41, 120, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] == first

    freezer.tick(timedelta(seconds=IMAGE_THROTTLE + 1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(image_id).attributes["entity_picture"] != first


async def test_an_import_shows_its_result_without_waiting_for_the_throttle(
    hass: HomeAssistant,
) -> None:
    """The 30 second throttle is for a running import, not for its result."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None

    runtime.add_measurement(120, 40, 100, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    first = hass.states.get(image_id).attributes["entity_picture"]

    # the import runs inside the throttle window the first sample opened
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "bkw-20261124-220000.csv"
    path.write_text("130,45,150\n", encoding="utf-8")
    await runtime.start_import_csv(path, cleanup=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is None
    assert hass.states.get(image_id).attributes["entity_picture"] != first


async def test_a_spread_import_leaves_measured_cells_alone(
    hass: HomeAssistant,
) -> None:
    """fill_only is on by default: a coarse arc may not raise a fine measurement."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    start = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    end = start + timedelta(hours=1)
    measured = runtime.sun.at(start + timedelta(minutes=20))
    index = runtime.grid.cell(*measured)
    assert index is not None
    runtime.add_measurement(*measured, 100, at=start + timedelta(minutes=20))

    source = Path(hass.config.path("spot_of_shade", "imports", "arc.csv"))
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        f"{start.isoformat()},500\n{end.isoformat()},500\n", encoding="utf-8"
    )
    await runtime.start_import_csv(source, spread_gaps=True)
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    heatmap = runtime.data.heatmap
    assert heatmap.maxima[index] == 100
    assert heatmap.counts[index] == 1
    record = runtime.data.stats.last_import
    assert record is not None and record.fill_only is True


async def test_download_token_expiry_and_rotation(
    hass: HomeAssistant, hass_client, freezer
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "250", _power(250))
    await hass.async_block_till_done()

    client = await hass_client()
    _, url = await runtime.async_export_csv()
    assert (await client.get(url)).status == 200

    freezer.tick(timedelta(minutes=11))
    assert (await client.get(url)).status == 401

    _, fresh = await runtime.async_export_csv()
    assert (await client.get(fresh)).status == 200
    assert (await client.get(url)).status == 401  # the old token is gone

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await client.get(fresh)).status == 404


async def test_history_import_plans_sun_positions_off_the_event_loop(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Raw rows and hourly spread arcs are planned in the executor."""
    import threading

    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    loop_thread = threading.get_ident()
    seen: list[int] = []
    original = runtime.sun.at

    def recording(when):
        seen.append(threading.get_ident())
        return original(when)

    monkeypatch.setattr(runtime.sun, "at", recording)
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def fake_raw(hass_, entity_id, start, end):
        return [
            {"state": "400", "last_changed": day.replace(hour=10, minute=5)},
            {"state": "500", "last_changed": day.replace(hour=11, minute=5)},
        ]

    async def fake_statistics(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=hour),
                "end": day.replace(hour=hour + 1),
                "max": 100 + hour,
            }
            for hour in (9, 10, 11, 12, 13)
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", fake_raw)
    monkeypatch.setattr(backfill, "async_statistics", fake_statistics)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
    )

    assert result["counts"]["raw"]["merged"] == 2
    assert result["counts"]["lts"]["hours_written"] == 3
    assert seen
    assert loop_thread not in seen


async def test_lts_spread_uses_the_hour_midpoint(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def no_raw(hass_, entity_id, start, end):
        return []

    async def two_hours(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=hour),
                "end": day.replace(hour=hour + 1),
                "max": 300 + hour,
            }
            for hour in (10, 11)
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", no_raw)
    monkeypatch.setattr(backfill, "async_statistics", two_hours)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
    )

    assert result["counts"]["lts"]["hours_written"] == 2
    # cells, not hours
    assert (
        result["counts"]["lts"]["cells_written"]
        > result["counts"]["lts"]["hours_written"]
    )
    # cells, not hours; the later higher hour rewrote an overlapping cell
    assert (
        runtime.data.heatmap.filled_cells
        < result["counts"]["lts"]["cells_written"]
    )
    # Spread cells are estimates: they must not become last_sample or keep the
    # liveness clock fresh.
    assert runtime.data.last_sample_at is None

    again = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
    )
    # the second run finds every cell filled: an estimate does not write again
    assert again["counts"]["lts"]["hours_written"] == 0
    assert again["counts"]["lts"]["cells_written"] == 0
    assert again["counts"]["lts"]["filled_skipped"] > 0
    assert runtime.data.last_sample_at is None

    # with the guard off it writes the arc again (maxima win, the counters grow)
    blind = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=True,
        fill_only=False,
    )
    assert blind["counts"]["lts"]["hours_written"] == 2
    assert blind["counts"]["lts"]["cells_written"] > 0
    assert blind["counts"]["lts"]["filled_skipped"] == 0


async def test_options_flow_aborts_when_the_entry_is_unloaded(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "abort"
    assert result["reason"] == "entry_not_loaded"
    assert result["description_placeholders"] == {"name": "Ost"}


async def test_upload_copy_is_removed_after_a_successful_import(
    hass: HomeAssistant, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    ours = tmp_path / "bkw-20261122-210000.csv"
    ours.write_text("180,30,100\n", encoding="utf-8")

    await runtime.start_import_csv(ours, cleanup=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is None
    assert not ours.exists()

    # a file the caller placed itself survives
    theirs = tmp_path / "merged_data.csv"
    theirs.write_text("190,20,200\n", encoding="utf-8")
    await runtime.start_import_csv(theirs)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert theirs.exists()


async def test_failed_import_removes_the_upload_copy(
    hass: HomeAssistant, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    ours = tmp_path / "bkw-20261122-211500-abcd1234.csv"
    ours.write_text("180,30,100\n190,20,200\n", encoding="utf-8")

    original = runtime.add_measurement
    seen = {"count": 0}

    def flaky(*args, **kwargs):
        seen["count"] += 1
        if seen["count"] > 1:
            raise RuntimeError("boom")
        return original(*args, **kwargs)

    runtime.add_measurement = flaky  # type: ignore[method-assign]
    await runtime.start_import_csv(ours, cleanup=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert not ours.exists()


async def test_cancelled_import_removes_the_upload_copy(
    hass: HomeAssistant, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    ours = tmp_path / "bkw-20261122-211600-abcd5678.csv"
    rows = "\n".join(f"{170 + i % 30},30,100" for i in range(20_000))
    ours.write_text(rows + "\n", encoding="utf-8")

    await runtime.start_import_csv(ours, cleanup=True)
    runtime.imports.task.cancel()
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert not ours.exists()


async def test_options_upload_is_cleaned_up(
    hass: HomeAssistant, monkeypatch, tmp_path
) -> None:
    entry = await _setup_entry(hass)
    from custom_components.spot_of_shade import config_flow

    copy = tmp_path / "bkw-20261122-211700-abcd9999.csv"
    copy.write_text("180,30,100\n", encoding="utf-8")

    monkeypatch.setattr(
        config_flow, "store_uploaded_file", lambda hass_, upload: copy
    )

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"file": "00000000-0000-0000-0000-000000000001"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "csv_import_started"

    runtime = entry.runtime_data
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert not copy.exists()


async def test_refused_import_keeps_the_data(hass: HomeAssistant) -> None:
    """A refused start must not clear anything, not even with reset_first."""
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    # the harness has no recorder, so validation refuses before any reset
    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_history(
            dt_util.utcnow() - timedelta(days=1), reset_first=True
        )
    assert caught.value.translation_key == "recorder_unavailable"
    assert runtime.data.heatmap.filled_cells == 1


async def test_reset_first_clears_when_the_import_really_starts(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    async def no_rows(hass_, entity_id, start, end):
        return []

    async def stats(hass_, statistic_id, start, end):
        return []

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", no_rows)
    monkeypatch.setattr(backfill, "async_statistics", stats)
    monkeypatch.setattr(recorder, "async_unit_factor", _fake_unit)

    await runtime.start_import_history(
        dt_util.utcnow() - timedelta(days=1), include_lts=False, reset_first=True
    )
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.progress is None


async def test_reconfigure_reports_the_measured_recommendation(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The stored grid must not be presented as the measured recommendation."""
    from custom_components.spot_of_shade import config_flow
    from custom_components.spot_of_shade.sampling import SamplingAnalysis

    data = dict(ENTRY_DATA)
    data[CONF_CELL_SIZE] = 3
    entry = await _setup_entry(hass, data)

    async def fake_analysis(hass_, config, days=None):
        return SamplingAnalysis(
            sample_count=100,
            total_rows=100,
            enough_data=True,
            median_interval=600,
            azimuth_jump_p95=0.6,
            azimuth_jump_max=1.0,
            coverage={1: 0.9},
            recommendation=1,
        )

    monkeypatch.setattr(config_flow, "async_analyze", fake_analysis)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["step_id"] == "reconfigure_resolution"
    placeholders = result["description_placeholders"]
    assert placeholders["recommendation"] == "1°"  # measured
    assert placeholders["stored_cell_size"] == "3"  # still what the data is stored in
    # the selector starts with the grid in use, not with the recommendation: a
    # submit that changes nothing must not regrid a running installation
    assert _preselected_cell_size(result) == "3"


async def test_reset_is_refused_while_an_import_runs(hass: HomeAssistant) -> None:
    import asyncio

    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    # a task that is still running stands in for a real import
    pending = hass.async_create_task(asyncio.sleep(30), "pretend import")
    runtime.imports.task = pending
    try:
        with pytest.raises(BackfillError) as caught:
            runtime.reset()
    finally:
        pending.cancel()
        await hass.async_block_till_done()

    assert caught.value.translation_key == "already_running"
    assert runtime.data.heatmap.filled_cells == 1


async def test_options_reset_reports_a_running_import(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    def refuse() -> bool:
        raise BackfillError("already_running")

    monkeypatch.setattr(runtime, "reset", refuse)

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "reset"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONFIRM: True}
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": "already_running"}


async def test_reset_clears_the_statistics_too(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    from custom_components.spot_of_shade.stats import CsvCounts

    runtime.data.record_import(
        ImportRecord(
            kind="csv",
            duration=1.0,
            finished="",
            csv=CsvCounts(rows_parsed=10),
        )
    )

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.stats.samples == 0
    assert runtime.data.stats.last_sample is None
    assert runtime.data.stats.last_import is None


async def test_analysis_window_follows_the_recorder(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import analysis, config_flow, recorder

    monkeypatch.setattr(config_flow, "analysis_days", lambda _hass: 3)
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    # location -> picture
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "image"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "degrees", CONF_CROP: "auto"}
    )
    assert result["step_id"] == "resolution"
    assert result["description_placeholders"]["days"] == "3"

    # and the helper itself clamps to the retention
    monkeypatch.setattr(recorder, "purge_keep_days", lambda _hass: 4)
    assert analysis.analysis_days(hass) == 4


async def test_download_serves_the_exported_file(
    hass: HomeAssistant, hass_client
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "400", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()

    filename, url = await runtime.async_export_csv()
    ticket = runtime.export_ticket(url.split("token=", 1)[1])
    assert ticket is not None
    written, name = ticket.read()
    assert name == filename

    # new data after the export must not change what the link delivers
    runtime.add_measurement(120, 40, 900, at=dt_util.utcnow())
    client = await hass_client()
    response = await client.get(url)
    assert response.status == 200
    assert await response.read() == written


async def _fake_unit(hass, entity_id) -> float:
    return 1.0


async def test_export_tickets_are_unique_per_entry(
    hass: HomeAssistant, hass_client, freezer
) -> None:
    """Same-named entries share a download name; their links stay scoped."""
    for name in ("sensor.pv_a", "sensor.pv_b"):
        hass.states.async_set(name, "0", {"unit_of_measurement": "W"})

    entries = []
    for index, sensor in enumerate(("sensor.pv_a", "sensor.pv_b")):
        data = dict(ENTRY_DATA)
        data[CONF_POWER_SENSOR] = sensor
        entry = MockConfigEntry(
            domain=DOMAIN, data=data, title="Ost", entry_id=f"entry{index}"
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        entries.append(entry)
    await hass.async_block_till_done()

    first = entries[0].runtime_data
    second = entries[1].runtime_data
    first.add_measurement(180, 30, 111, at=dt_util.utcnow())
    second.add_measurement(180, 30, 222, at=dt_util.utcnow())

    name_a, url_a = await first.async_export_csv()
    name_b, url_b = await second.async_export_csv()
    assert name_a == name_b == "ost-heatmap.csv"
    assert url_a != url_b

    client = await hass_client()
    body_a = await (await client.get(url_a)).text()
    body_b = await (await client.get(url_b)).text()
    assert "111" in body_a and "222" not in body_a
    assert "222" in body_b and "111" not in body_b


async def test_import_refuses_an_unknown_unit(hass: HomeAssistant, monkeypatch) -> None:
    from custom_components.spot_of_shade import backfill, recorder
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_remove("sensor.pv")

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)

    # the direct call into backfill resolves the unit factor in backfill's
    # namespace, so patching it there is what this test exercises
    async def unit_unknown(hass_, entity_id):
        raise BackfillError("unit_unknown", entity=entity_id)

    monkeypatch.setattr(backfill, "async_unit_factor", unit_unknown)

    with pytest.raises(BackfillError) as caught:
        await backfill.async_import_history(
            runtime, start=dt_util.utcnow() - timedelta(days=1), include_lts=False
        )
    assert caught.value.translation_key == "unit_unknown"


async def test_history_rows_before_the_chunk_are_ignored(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def carried_state(hass_, entity_id, start, end):
        # the recorder can hand back the state from before the window
        return [
            {"state": "900", "last_changed": start - timedelta(minutes=5)},
            {"state": "400", "last_changed": start + timedelta(hours=10)},
        ]

    async def stats(hass_, statistic_id, start, end):
        return []

    async def unit(hass_, entity_id):
        return 1.0

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", carried_state)
    monkeypatch.setattr(backfill, "async_statistics", stats)
    monkeypatch.setattr(backfill, "async_unit_factor", unit)

    result = await backfill.async_import_history(
        runtime, start=day, end=day + timedelta(days=1), include_lts=False
    )

    assert result["counts"]["raw"]["merged"] == 1
    assert runtime.data.heatmap.reference == 400


async def test_stale_issue_without_any_accepted_sample(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass, data={**ENTRY_DATA, CONF_STALE_AFTER: 24})
    runtime = entry.runtime_data
    # the sensor exists but delivers nothing usable
    hass.states.async_set("sensor.pv", "unavailable")
    runtime.sampler.seed(
        hass.states.get("sensor.pv"), dt_util.utcnow() - timedelta(hours=25)
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")


async def test_counter_only_changes_do_not_rotate_the_image(
    hass: HomeAssistant, freezer
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None

    runtime.add_measurement(180, 30, 800, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    before = hass.states.get(image_id).attributes["entity_picture"]

    freezer.tick(timedelta(seconds=61))
    # a lower value in an already brighter cell changes only the counter
    runtime.add_measurement(180, 30, 100, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()

    assert runtime.data.heatmap.sample_count == 2
    assert hass.states.get(image_id).attributes["entity_picture"] == before


async def test_service_requires_a_start_date(hass: HomeAssistant) -> None:
    import probatio as vol

    await _setup_entry(hass)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "import_history", {"entry_id": "testentry"}, blocking=True
        )


async def test_reconfigure_updates_the_entry_title(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "West", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    assert result["description_placeholders"]["name"] == "West"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    assert result["description_placeholders"]["name"] == "West"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_resolution"
    assert result["description_placeholders"]["name"] == "West"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "2"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert result["description_placeholders"] == {"name": "West"}

    await hass.async_block_till_done()
    assert entry.title == "West"
    assert entry.runtime_data.config.name == "West"


async def test_removing_the_entry_removes_its_storage(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    await entry.runtime_data.data.async_save()

    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    assert store_file.exists()

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not store_file.exists()


async def test_wrongly_typed_storage_is_ignored(hass: HomeAssistant) -> None:
    import json

    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(
        json.dumps(
            {
                "version": 1,
                "minor_version": 1,
                "key": "spot_of_shade.testentry",
                "data": {
                    "data": {"codec": "u32u16-zlib-b64", "grid": [], "payload": 5}
                },
            }
        ),
        encoding="utf-8",
    )

    entry = await _setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data.heatmap.filled_cells == 0


async def test_failed_start_discards_the_upload_copy(
    hass: HomeAssistant, monkeypatch, tmp_path
) -> None:
    """A copy that never became an import must not be left behind."""
    from custom_components.spot_of_shade import config_flow
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    copy = tmp_path / "bkw-20261122-220000-abcd1234.csv"
    copy.write_text("180,30,100\n", encoding="utf-8")

    monkeypatch.setattr(config_flow, "store_uploaded_file", lambda *a: copy)

    def refuse(*args, **kwargs):
        raise BackfillError("already_running")

    monkeypatch.setattr(entry.runtime_data, "start_import_csv", refuse)

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"file": "00000000-0000-0000-0000-000000000002"}
    )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "already_running"}
    assert not copy.exists()


async def test_status_reports_an_unavailable_sensor(
    hass: HomeAssistant, freezer
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    await _setup_entry(hass)
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "1", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert hass.states.get(sensor_id).state == "recording"

    hass.states.async_set("sensor.pv", "unavailable")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert hass.states.get(sensor_id).state == "sensor_unavailable"

    # and it recovers without a new measurement having to arrive
    hass.states.async_set("sensor.pv", "5", {"unit_of_measurement": "W"})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()

    assert hass.states.get(sensor_id).state == "recording"


async def test_history_import_service_is_admin_only(hass: HomeAssistant) -> None:
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    await _setup_entry(hass)
    user = await hass.auth.async_create_user("guest", group_ids=[])
    user.is_owner = False
    user.is_active = True
    assert user.is_admin is False

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "import_history",
            {"entry_id": "testentry", "start": "2026-11-01"},
            blocking=True,
            context=Context(user_id=user.id),
        )


async def test_status_keeps_the_sensor_state_during_an_import(
    hass: HomeAssistant,
) -> None:
    """Health outranks 'importing': a dead sensor must not look busy."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    sensor_id = _entity_id(hass, "sensor", "testentry_status")

    import asyncio

    pending = hass.async_create_task(asyncio.sleep(30), "pretend import")
    runtime.imports.task = pending
    hass.states.async_set("sensor.pv", "unavailable")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    assert hass.states.get(sensor_id).state == "sensor_unavailable"
    pending.cancel()
    await hass.async_block_till_done()


async def test_import_republishes_the_image_without_new_maxima(
    hass: HomeAssistant, freezer
) -> None:
    """An import must be visible even when it cannot improve a maximum."""
    import asyncio

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    image_id = _entity_id(hass, "image", "testentry_heatmap")
    assert image_id is not None

    runtime.add_measurement(180, 30, 800, at=dt_util.utcnow())
    runtime.async_notify()
    await hass.async_block_till_done()
    before = hass.states.get(image_id).attributes["entity_picture"]

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "lower.csv"
    source.write_text("180,30,100\n180,30,50\n", encoding="utf-8")

    freezer.tick(timedelta(seconds=61))
    before_count = runtime.data.heatmap.sample_count
    await runtime.start_import_csv(source)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await asyncio.sleep(0)
    await hass.async_block_till_done()

    assert runtime.data.heatmap.reference == 800  # no maximum changed
    assert runtime.data.heatmap.sample_count > before_count  # counters grew
    assert hass.states.get(image_id).attributes["entity_picture"] != before


async def test_csv_import_can_reset_first(hass: HomeAssistant, monkeypatch) -> None:
    # a slow read lets the task suspend, so reset() would see its own task -
    # exactly the ordering that broke on the real instance
    import time as time_module

    from custom_components.spot_of_shade import backfill

    original_read = backfill._read_text

    def slow_read(path):
        time_module.sleep(0.05)
        return original_read(path)

    monkeypatch.setattr(backfill, "_read_text", slow_read)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(170, 20, 900, at=dt_util.utcnow())
    assert runtime.data.heatmap.reference == 900

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "clean.csv"
    source.write_text("180,30,400\n", encoding="utf-8")

    await runtime.start_import_csv(source, reset_first=True)
    # the read runs in an executor thread, which block_till_done does not wait for
    import asyncio

    for _ in range(200):
        await asyncio.sleep(0.01)
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    assert runtime.data.heatmap.reference == 400  # the old 900 W value is gone
    assert runtime.data.heatmap.filled_cells == 1


async def test_csv_reset_first_skips_the_standing_value_on_an_empty_map(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The standing sensor value must not refill an empty map after reset_first."""
    import asyncio

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.data.heatmap.filled_cells == 0

    calls: list[bool] = []
    original = runtime.async_skip_standing_value

    def record() -> None:
        calls.append(True)
        original()

    monkeypatch.setattr(runtime, "async_skip_standing_value", record)
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "empty-reset.csv"
    source.write_text("180,30,400\n", encoding="utf-8")

    await runtime.start_import_csv(source, reset_first=True)
    for _ in range(200):
        await asyncio.sleep(0.01)
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    sensor = hass.states.get("sensor.pv")
    assert sensor is not None
    assert calls == [True]
    assert runtime.sampler.last_stamp == sensor.last_changed
    assert runtime.data.heatmap.filled_cells == 1


async def test_csv_import_with_a_missing_file_keeps_the_data(
    hass: HomeAssistant,
) -> None:
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(170, 20, 900, at=dt_util.utcnow())

    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_csv(
            Path(hass.config.path("spot_of_shade", "nope.csv")), reset_first=True
        )

    assert caught.value.translation_key == "file_missing"
    assert runtime.data.heatmap.reference == 900


async def test_two_csv_starts_cannot_share_the_import_slot(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade.errors import BackfillError
    """The stat await must not open the slot for a second start."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    path = Path(hass.config.path("spot_of_shade", "imports", "twice.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )

    release = threading.Event()
    original = Path.exists

    def gated(self):
        if self == path:
            release.wait(5)
            return True
        return original(self)

    monkeypatch.setattr(Path, "exists", gated)
    first = asyncio.create_task(runtime.start_import_csv(path))
    await asyncio.sleep(0)  # the first caller is now waiting for the stat
    second = asyncio.create_task(runtime.start_import_csv(path))
    await asyncio.sleep(0)
    release.set()

    results = await asyncio.gather(first, second, return_exceptions=True)
    refused = [
        result
        for result in results
        if isinstance(result, BackfillError)
        and result.translation_key == "already_running"
    ]
    assert len(refused) == 1

    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break


async def test_a_cancel_during_the_csv_stat_starts_nothing(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade.errors import BackfillError
    """A start that is still statting must not create a task after unload."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    path = Path(hass.config.path("spot_of_shade", "imports", "cancelled.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )

    release = threading.Event()
    original = Path.exists

    def gated(self):
        if self == path:
            release.wait(5)
            return True
        return original(self)

    monkeypatch.setattr(Path, "exists", gated)
    starting = asyncio.create_task(runtime.start_import_csv(path))
    await asyncio.sleep(0)
    await runtime.imports.async_cancel()
    release.set()

    with pytest.raises(BackfillError) as caught:
        await starting
    assert caught.value.translation_key == "entry_not_loaded"
    assert runtime.imports.task is None


async def test_unusable_csv_does_not_wipe_the_data(hass: HomeAssistant) -> None:
    """An existing but useless file must not cost the heatmap (reset_first)."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(170, 20, 900, at=dt_util.utcnow())

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    broken = directory / "header_only.csv"
    broken.write_text("azimuth,elevation,watt\n", encoding="utf-8")

    await runtime.start_import_csv(broken, reset_first=True)
    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert runtime.data.heatmap.reference == 900  # nothing was wiped
    assert runtime.data.heatmap.filled_cells == 1

    # the notification body is the exception sentence itself, not a placeholder
    note = hass.data.get("persistent_notification", {}).get("spot_of_shade_testentry")
    assert note is not None
    assert "usable line" in note["message"]


async def test_a_german_import_notification_uses_whole_seconds(
    hass: HomeAssistant,
) -> None:
    """The duration placeholder is a whole number of seconds in both languages."""
    import re

    hass.config.language = "de"
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    path = Path(hass.config.path("spot_of_shade", "imports", "german.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )
    await runtime.start_import_csv(path)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    note = hass.data.get("persistent_notification", {}).get("spot_of_shade_testentry")
    assert note is not None
    assert re.search(r"\d+ s\.", note["message"])
    assert not re.search(r"\d[.,]\d s", note["message"])


async def test_csv_import_via_the_options_flow_can_reset_first(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import config_flow

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(170, 20, 900, at=dt_util.utcnow())

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    copy = directory / "bkw-20261123-010000-abcdef12.csv"
    copy.write_text("180,30,300\n", encoding="utf-8")
    monkeypatch.setattr(config_flow, "store_uploaded_file", lambda *args: copy)

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {"file": "00000000-0000-0000-0000-000000000003", "reset_first": True},
    )
    assert result["type"] == "abort"

    for _ in range(50):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.data.heatmap.reference == 300
    assert runtime.data.heatmap.filled_cells == 1


async def test_notification_text_does_not_block_the_loop(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Reading the translation file and its existence check stay off the loop."""
    import asyncio

    from custom_components.spot_of_shade import messages

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    def guarded_exists(self):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return True  # the executor thread, as intended
        raise AssertionError("path.exists() ran on the event loop")

    monkeypatch.setattr(Path, "exists", guarded_exists)
    with patch.object(
        hass, "async_add_executor_job", wraps=hass.async_add_executor_job
    ) as executor:
        text = await messages.title(runtime.hass, "import_failed", name="X")

    assert executor.called  # the file was read off the loop
    assert "X" in text


async def test_status_suggests_bounds_from_the_sun_path(hass: HomeAssistant) -> None:
    """An empty entry already knows where the sun can be."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    await hass.async_block_till_done()

    suggestion = runtime.suggestion
    assert suggestion is not None
    assert suggestion["kind"] == "unknown"
    # the harness entry has no location of its own: Home Assistant's (San Diego)
    # latitude decides, so the arc is only required to be a real pair
    assert 0 <= suggestion["azimuth_min"] < 360
    assert 0 <= suggestion["azimuth_max"] <= 360

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["suggestion"] == suggestion
    status = hass.states.get(_entity_id(hass, "sensor", "testentry_status"))
    assert status is not None
    assert "suggestion" not in status.attributes


async def test_status_suggestion_follows_the_measurements(
    hass: HomeAssistant, freezer
) -> None:
    """Once power shows up below the horizon, the suggestion stops being a PV one."""
    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_ELEVATION_MIN] = -90  # a battery grid reaches the night
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    runtime.add_measurement(180, 20, 500, at=dt_util.utcnow())
    # -3 degrees is twilight, not night: a battery shows up deeper
    runtime.add_measurement(181, -30, 400, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()

    assert runtime.suggestion is not None
    assert runtime.suggestion["kind"] == "mixed"
    assert runtime.suggestion["elevation_min"] < 0


def _decode_gray(payload: bytes) -> tuple[int, int, bytes]:
    """Width, height and raw pixels of one of our 8-bit grey PNGs."""
    import struct
    import zlib

    width = height = 0
    idat = b""
    offset = 8
    while offset < len(payload):
        (length,) = struct.unpack(">I", payload[offset : offset + 4])
        tag = payload[offset + 4 : offset + 8]
        chunk = payload[offset + 8 : offset + 8 + length]
        if tag == b"IHDR":
            width, height = struct.unpack(">II", chunk[:8])
        elif tag == b"IDAT":
            idat += chunk
        offset += 12 + length
    raw = zlib.decompress(idat)
    stride = width + 1
    return width, height, b"".join(
        raw[row * stride + 1 : (row + 1) * stride] for row in range(height)
    )


async def test_image_has_a_frame_and_a_horizon_tick(hass: HomeAssistant) -> None:
    """The frame is what keeps a bright maximum visible on a white dashboard."""
    from custom_components.spot_of_shade import font
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import (
        FRAME_GREY,
        HORIZON_GREY,
        TICK_GREY,
        TICK_LENGTH,
        _render,
    )

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    # one measurement sits exactly on the horizon, to prove the line skips it
    runtime.add_measurement(170, 0, 500, at=dt_util.utcnow())

    scale = 3
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, scale
    )
    width, height, pixels = _decode_gray(payload)
    assert (width, height) == (
        grid.columns * scale + 2 * IMAGE_MARGIN,
        grid.rows * scale + 2 * IMAGE_MARGIN + font.label_height(scale, "degrees"),
    )

    # frame on all four sides, one pixel of it is enough
    assert pixels[0] == FRAME_GREY
    assert pixels[width - 1] == FRAME_GREY
    assert pixels[(height - 1) * width] == FRAME_GREY
    # the band is a constant number of pixels, so the ticks stay one pixel thin
    # no matter how large the scale is
    assert sum(1 for value in pixels[:width] if value != FRAME_GREY) <= (
        2 * TICK_LENGTH + 1
    )

    # the measurement itself, inside the band
    row = (30 - grid.elevation_min) // grid.cell_size
    column = (180 - grid.azimuth_min) % 360 // grid.cell_size
    flipped = grid.rows - 1 - row
    index = (IMAGE_MARGIN + flipped * scale) * width + IMAGE_MARGIN + column * scale
    assert pixels[index] == 255

    # the horizon is the only elevation mark: a dashed line at 0 degrees, plus a
    # mark in both margins so the row can be followed out of the picture
    horizon_row = grid.rows - 1 - (0 - grid.elevation_min) // grid.cell_size
    y = IMAGE_MARGIN + horizon_row * scale + scale // 2
    assert pixels[y * width] == HORIZON_GREY
    assert pixels[y * width + width - 1] == HORIZON_GREY

    # no other elevation marks: the side band is frame everywhere else
    band = [pixels[row * width] for row in range(height)]
    assert sum(1 for value in band if value == HORIZON_GREY) == 1
    assert set(band) <= {FRAME_GREY, HORIZON_GREY}

    # the line is dashed, so it cannot be read as a measurement ...
    inside = pixels[
        y * width + IMAGE_MARGIN : y * width + IMAGE_MARGIN + grid.columns * scale
    ]
    painted = sum(1 for value in inside if value == HORIZON_GREY)
    assert 0 < painted < len(inside)
    # ... and it never covers one: the cell on the horizon keeps its value
    horizon_column = (170 - grid.azimuth_min) % 360 // grid.cell_size
    assert inside[horizon_column * scale + scale // 2] == 255

    # azimuth tick in the bottom margin
    tick_column = (30 - grid.azimuth_min) % 360 // grid.cell_size
    x = IMAGE_MARGIN + tick_column * scale + scale // 2
    assert pixels[(IMAGE_MARGIN + grid.rows * scale) * width + x] == TICK_GREY


async def test_image_labels_change_with_the_mode(hass: HomeAssistant) -> None:
    """No labels saves the line, degrees and compass letters render differently."""
    from custom_components.spot_of_shade import font
    from custom_components.spot_of_shade.image import _render

    berlin = dict(ENTRY_DATA)
    berlin[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data=berlin)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    heatmap = runtime.data.heatmap

    none = await hass.async_add_executor_job(_render, heatmap, 4, "none", "de")
    degrees = await hass.async_add_executor_job(_render, heatmap, 4, "degrees", "de")
    german = await hass.async_add_executor_job(_render, heatmap, 4, "bearings", "de")
    english = await hass.async_add_executor_job(_render, heatmap, 4, "bearings", "en")

    width_none, height_none, _ = _decode_gray(none)
    width_deg, height_deg, _ = _decode_gray(degrees)
    assert width_none == width_deg
    # the label line is the only difference in height
    assert height_deg - height_none == font.label_height(4, "degrees")

    assert degrees != german  # numbers vs letters
    assert german != english  # O vs E for east is the one letter that differs


async def test_setup_requires_a_stored_location(hass: HomeAssistant) -> None:
    """A service without stored coordinates is not silently tied to HA's home."""
    from homeassistant.exceptions import ConfigEntryError

    from custom_components.spot_of_shade import async_setup_entry

    data = {key: value for key, value in ENTRY_DATA.items() if key != CONF_LOCATION}
    entry = MockConfigEntry(
        domain=DOMAIN, data=data, title="Ost", entry_id="no-location"
    )
    entry.add_to_hass(hass)
    with pytest.raises(ConfigEntryError) as caught:
        await async_setup_entry(hass, entry)
    assert caught.value.translation_key == "location_missing"
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state == ConfigEntryState.SETUP_ERROR


async def test_image_honours_the_crop_window(hass: HomeAssistant) -> None:
    """A cropped render is smaller, and its ticks move with the window."""
    from custom_components.spot_of_shade import bounds, font
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import (
        FRAME_GREY,
        TICK_GREY,
        _render,
        view_for,
    )

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    window = bounds.manual_window(
        azimuth_min=120, azimuth_max=240, elevation_min=0, elevation_max=60, grid=grid
    )
    scale = 2
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, scale, "degrees", "de", window
    )
    width, height, pixels = _decode_gray(payload)
    view = view_for(grid, window)
    assert (width, height) == (
        view.columns * scale + 2 * IMAGE_MARGIN,
        view.rows * scale + 2 * IMAGE_MARGIN + font.label_height(scale, "degrees"),
    )
    assert view.columns < grid.columns
    assert view.rows < grid.rows

    # the first tick at or inside the window sits where the window starts
    bottom = IMAGE_MARGIN + view.rows * scale
    tick_columns = [
        x
        for x in range(width)
        if pixels[bottom * width + x] == TICK_GREY
    ]
    assert tick_columns  # at least one 30 degree tick is inside
    assert min(tick_columns) >= IMAGE_MARGIN
    # the frame still closes on all sides
    assert pixels[0] == FRAME_GREY
    assert pixels[-1] == FRAME_GREY


async def test_image_labels_both_sides_of_a_wrapping_window(
    hass: HomeAssistant,
) -> None:
    """A window over the seam puts 270 degrees left of 0; both need a label."""
    from custom_components.spot_of_shade import bounds, font
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import TICK_GREY, _render, view_for

    # a southern entry anchors the grid at south, so 242..112 is one straight run
    entry = await _setup_entry(
        hass,
        data={
            **ENTRY_DATA,
            CONF_LOCATION: {"latitude": -33.87, "longitude": 151.21},
            CONF_AZIMUTH_MIN: 180,
            CONF_AZIMUTH_MAX: 180,
        },
    )
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(0, 60, 500, at=dt_util.utcnow())

    window = bounds.manual_window(
        azimuth_min=242,
        azimuth_max=112,
        elevation_min=-4,
        elevation_max=84,
        grid=grid,
    )
    view = view_for(grid, window)
    assert view.columns < grid.columns

    scale = 4
    for mode in ("degrees", "bearings"):
        payload = await hass.async_add_executor_job(
            _render, runtime.data.heatmap, scale, mode, "de", window
        )
        width, _, pixels = _decode_gray(payload)
        top = IMAGE_MARGIN + view.rows * scale
        first_row = top + IMAGE_MARGIN + font.LABEL_PAD
        rows = font.text_height(font.label_scale(scale))
        left = right = 0
        for row in range(first_row, first_row + rows):
            line = pixels[row * width : (row + 1) * width]
            left += sum(1 for value in line[: width // 2] if value == TICK_GREY)
            right += sum(1 for value in line[width // 2 :] if value == TICK_GREY)
        assert left > 0, f"the labels left of the seam are missing ({mode})"
        assert right > 0, mode


async def test_options_step_can_set_the_crop(hass: HomeAssistant) -> None:
    """The manual window is stored in the entry and reaches the runtime."""
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    assert form["step_id"] == "image"
    placeholders = form["description_placeholders"]
    assert placeholders["name"] == "Ost"
    assert placeholders["size"]
    assert placeholders["bearings"] == ", ".join(
        font.bearings(hass.config.language)
    )
    assert set(form["data_schema"].schema) >= {
        CONF_CROP,
        CONF_CROP_AZIMUTH_MIN,
        CONF_CROP_AZIMUTH_MAX,
        CONF_CROP_ELEVATION_MIN,
        CONF_CROP_ELEVATION_MAX,
    }

    await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            CONF_LABELS: "degrees",
            CONF_CROP: "manual",
            CONF_CROP_AZIMUTH_MIN: 120,
            CONF_CROP_AZIMUTH_MAX: 240,
            CONF_CROP_ELEVATION_MIN: 0,
            CONF_CROP_ELEVATION_MAX: 60,
        },
    )
    await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert runtime.config.crop == "manual"
    assert runtime.window.columns is not None
    assert runtime.window.rows is not None


async def test_cropped_view_uses_its_own_white_point(hass: HomeAssistant) -> None:
    """A bright cell outside the window must not wash out the visible data."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.image import _render

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    runtime.add_measurement(180, 30, 900, at=dt_util.utcnow())  # outside
    runtime.add_measurement(100, 20, 100, at=dt_util.utcnow())  # inside

    window = bounds.manual_window(
        azimuth_min=90, azimuth_max=110, elevation_min=10, elevation_max=30, grid=grid
    )
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, 1, "none", "de", window
    )
    _width, _height, pixels = _decode_gray(payload)

    # the 100 W cell is the brightest thing in this window, so it is white
    assert max(pixels) == 255


async def test_window_without_any_tick_still_shows_the_axis(
    hass: HomeAssistant,
) -> None:
    """A crop that avoids every 30 degree mark would otherwise lose its scale."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import IMAGE_MARGIN
    from custom_components.spot_of_shade.image import TICK_GREY, _render, view_for

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    window = bounds.manual_window(
        azimuth_min=121, azimuth_max=149, elevation_min=0, elevation_max=40, grid=grid
    )
    payload = await hass.async_add_executor_job(
        _render, runtime.data.heatmap, 2, "degrees", "de", window
    )
    width, _height, pixels = _decode_gray(payload)
    view = view_for(grid, window)
    bottom = IMAGE_MARGIN + view.rows * 2
    assert TICK_GREY in pixels[bottom * width : (bottom + 2) * width]


async def test_options_step_accepts_the_sun_crop(hass: HomeAssistant) -> None:
    """`sun` is a first-class value, not just a label in the selector."""
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            CONF_LABELS: "degrees",
            CONF_CROP: "sun",
            CONF_CROP_AZIMUTH_MIN: 0,
            CONF_CROP_AZIMUTH_MAX: 360,
            CONF_CROP_ELEVATION_MIN: -5,
            CONF_CROP_ELEVATION_MAX: 90,
        },
    )
    await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert runtime.config.crop == "sun"
    # the harness home is mid-latitude, so the sun window crops the top
    assert runtime.window.rows is not None


async def test_resolution_size_drops_the_label_line_when_it_is_off(
    hass: HomeAssistant,
) -> None:
    """The step after the picture must promise the size that will really render."""
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    # location -> picture
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "none", CONF_CROP: "auto"}
    )
    assert result["step_id"] == "resolution"


async def test_status_reports_the_window_it_renders(hass: HomeAssistant) -> None:
    """The crop must be checkable from the outside, not only by looking at the PNG."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    await hass.async_block_till_done()

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    payload = await async_get_config_entry_diagnostics(hass, entry)
    window = payload["window"]
    assert window["cropped"] is False  # no data yet, nothing to crop
    assert window["columns"] == runtime.data.grid.columns
    assert window["rows"] == runtime.data.grid.rows

    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()
    runtime.async_notify()  # the attributes are written on notify, not on refresh
    await hass.async_block_till_done()

    payload = await async_get_config_entry_diagnostics(hass, entry)
    window = payload["window"]
    assert window["cropped"] is True
    assert window["columns"] < runtime.data.grid.columns
    assert window["azimuth_min"] > 0
    status = hass.states.get(_entity_id(hass, "sensor", "testentry_status"))
    assert status is not None
    assert "window" not in status.attributes


async def test_export_horizon_returns_a_download(
    hass: HomeAssistant,
) -> None:
    """The service turns the measurements into a download and reports the shape."""
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    for elevation in range(15, 60, 5):
        runtime.add_measurement(180, elevation, 500, at=dt_util.utcnow())

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert set(result) == {
        "url",
        "filename",
        "measured_sections",
        "empty_sections",
        "thin_sections",
    }
    assert "/api/spot_of_shade/export/" in result["url"]
    assert result["filename"] == "ost-horizon.txt"
    assert result["measured_sections"] == 1
    assert result["empty_sections"] == 71
    assert result["thin_sections"] == 72

    ticket = runtime.export_ticket(result["url"].split("token=", 1)[1])
    assert ticket is not None
    payload, name = ticket.read()
    assert name == "ost-horizon.txt"
    lines = payload.decode("utf-8").splitlines()
    assert len(lines) == 73  # 0..355 plus 360
    azimuth, elevation = lines[0].split("\t")
    assert azimuth == "0.0" and float(elevation) == 90.0
    assert not Path(hass.config.path("spot_of_shade", "exports")).exists()


async def test_export_horizon_default_share_is_the_band_share(
    hass: HomeAssistant,
) -> None:
    """The schema injects the default before the handler, so it must be right.

    200 W against 900 W in the same elevation band is diffuse at 25 % and
    production at 3 %. If both calls returned the same curve, the handler's
    fallback would be decoration and every caller without `band_share` would
    silently get the onset curve - the one whose onset sits 10-20 degrees below
    the geometric horizon.
    """
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    now = dt_util.utcnow()
    runtime.add_measurement(120, 30, 900, at=now)
    runtime.add_measurement(180, 30, 200, at=now)

    def elevation_at(url: str, azimuth: int) -> float:
        ticket = runtime.export_ticket(url.split("token=", 1)[1])
        assert ticket is not None
        payload, _name = ticket.read()
        lines = payload.decode("utf-8").splitlines()
        return float(lines[azimuth // 5].split("\t")[1])

    default = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert elevation_at(default["url"], 180) == 90.0  # never: shade at 25 %

    loose = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id, "band_share": 3},
        blocking=True,
        return_response=True,
    )
    assert elevation_at(loose["url"], 180) == 30.0  # production at 3 %


async def test_a_percent_share_is_rejected_before_it_delivers_an_empty_curve(
    hass: HomeAssistant,
) -> None:
    """share=3 would not raise on its own: it would write "never" everywhere.

    The service schema bounds the value, but a direct caller reaches the runtime
    without it, and an all-90 horizon is the worst thing to hand a forecast.
    """
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    with pytest.raises(ValueError):
        await runtime.async_export_horizon(share=3)


async def test_a_percent_peak_is_rejected_before_it_blanks_the_curve(
    hass: HomeAssistant,
) -> None:
    """peak=100 is a fraction of 100, not 100 %: the same trap as `share`."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())

    with pytest.raises(ValueError):
        await runtime.async_export_horizon(peak=100)


async def test_diagnostics_carry_the_crop_and_no_pixels(
    hass: HomeAssistant, hass_client
) -> None:
    """One file has to answer "why does the picture look like that".

    It must also stay serialisable - HA turns a value it cannot encode into a 500
    instead of a download - and it must not ship the pixel matrix.
    """
    import json

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    # diagnostics first, the way a real instance loads it (default_config at
    # boot); either order registers, but this mirrors production
    assert await async_setup_component(hass, "diagnostics", {})
    entry = await _setup_entry(hass, {**ENTRY_DATA, CONF_LABELS: "bearings"})
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert set(payload) >= {
        "integration_version",
        "config",
        "grid",
        "stats",
        "suggestion",
        "window",
        "data_version",
        "domain",
    }
    assert payload["labels"] == "bearings"
    assert payload["suggestion"] is not None
    # the suggestion's inputs: "why mixed", "why this floor", "why cropped"
    assert payload["extent"]["is_pv"] is True
    assert payload["extent"]["used_cells"] == 1
    # a dict is not enough: with one PV measurement the window has to *crop*
    assert payload["window"]["cropped"] is True
    assert payload["crop"]["mode"] == "auto"
    assert payload["location"] == {
        "latitude": 52.46,
        "longitude": 13.32,
    }
    assert payload["grid"]["samples"] == 1

    text = json.dumps(payload)
    assert '"maxima"' not in text and '"counts"' not in text
    # and the structural guard: a leaked matrix is hundreds of kilobytes, the
    # real file one or two
    assert len(text) < 50_000

    # the real path: the download the button triggers, through the view that
    # serialises the payload (an unencodable value becomes a 500 here)
    client = await hass_client()
    response = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert response.status == 200
    body = await response.json()
    assert body["data"]["domain"] == "spot_of_shade"  # the entry payload, wrapped by HA
    assert body["data"]["window"]["cropped"] is True

    # and no device handler: per device it would serve the same file again
    platform = hass.data["diagnostics"].platforms["spot_of_shade"]
    assert platform.device_diagnostics is None


async def test_diagnostics_report_the_stored_location_without_a_source(
    hass: HomeAssistant,
) -> None:
    """Diagnostics use the service's copy, not whatever HA's home is now."""
    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    assert await async_setup_component(hass, "diagnostics", {})
    entry = await _setup_entry(hass)
    hass.config.latitude = 10.0
    hass.config.longitude = 20.0
    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["location"] == {"latitude": 52.46, "longitude": 13.32}
    assert "source" not in payload["location"]
    assert entry.runtime_data.sun.observer.latitude == 52.46
    assert entry.runtime_data.sun.observer.longitude == 13.32
    assert payload["suggestion"] is not None
    # the label matches the stored latitude, not the changed home location
    from custom_components.spot_of_shade import bounds

    arc = bounds.sun_arc(52.46)
    assert arc is not None
    assert payload["suggestion"]["azimuth_min"] == arc.azimuth_min
    assert payload["suggestion"]["azimuth_max"] == arc.azimuth_max


async def test_export_horizon_needs_measurements(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_HORIZON,
            {ATTR_ENTRY_ID: entry.entry_id},
            blocking=True,
            return_response=True,
        )


async def test_export_horizon_on_an_all_zero_map_offers_a_valid_curve(
    hass: HomeAssistant,
) -> None:
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 0, at=dt_util.utcnow())
    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["measured_sections"] == 0
    assert result["empty_sections"] == 72
    assert result["thin_sections"] == 71
    ticket = runtime.export_ticket(result["url"].split("token=", 1)[1])
    assert ticket is not None
    payload, _name = ticket.read()
    lines = payload.decode("utf-8").splitlines()
    assert len(lines) == 73
    assert all(line.split("\t")[1] == "90.0" for line in lines)


async def test_export_horizon_is_admin_only(hass: HomeAssistant) -> None:
    """Exports expose the heatmap, so they get the same gate as the imports."""
    from homeassistant.exceptions import Unauthorized

    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    await _setup_entry(hass)
    user = await hass.auth.async_create_user("guest", group_ids=[])
    user.is_owner = False
    user.is_active = True
    assert user.is_admin is False

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_HORIZON,
            {ATTR_ENTRY_ID: "testentry"},
            blocking=True,
            context=Context(user_id=user.id),
        )


async def test_a_second_import_is_refused_while_the_unit_is_checked(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The slot has to be taken before the first await, not after it.

    A history import validates the sensor unit first, which awaits the statistics
    metadata. Without the flag, a second call finds no task during that await and
    starts a second import next to the first.
    """
    import asyncio

    from custom_components.spot_of_shade import backfill, recorder
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    gate = asyncio.Event()

    async def slow_unit(hass_, entity_id):
        await gate.wait()
        return 1.0

    async def no_import(*args, **kwargs):
        return {}

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(recorder, "async_unit_factor", slow_unit)
    monkeypatch.setattr(backfill, "async_import_history", no_import)

    first = asyncio.create_task(
        runtime.start_import_history(dt_util.utcnow() - timedelta(days=1))
    )
    await asyncio.sleep(0)
    assert runtime.import_running is True

    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_history(dt_util.utcnow() - timedelta(days=1))
    assert caught.value.translation_key == "already_running"

    source = Path(hass.config.path("spot_of_shade", "imports", "while-starting.csv"))
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("180,30,100\n", encoding="utf-8")
    with pytest.raises(BackfillError) as caught:
        await runtime.start_import_csv(source)
    assert caught.value.translation_key == "already_running"

    gate.set()
    await first
    task = runtime.imports.task
    assert task is not None
    await task
    assert runtime.import_running is False


async def test_the_statistics_metadata_unit_is_validated(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The fallback unit comes from the statistics and is checked like any other."""
    from homeassistant.components import recorder as recorder_module

    from custom_components.spot_of_shade import recorder
    from custom_components.spot_of_shade.errors import BackfillError

    await _setup_entry(hass)
    hass.states.async_remove("sensor.pv")

    class FakeInstance:
        async def async_add_executor_job(self, func, *args):
            return "MW"

    monkeypatch.setattr(recorder_module, "get_instance", lambda hass_: FakeInstance())

    with pytest.raises(BackfillError) as caught:
        await recorder.async_unit_factor(hass, "sensor.pv")
    assert caught.value.translation_key == "unit_unknown"


async def test_statistics_import_uses_the_metadata_unit_after_a_unit_change(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Old long-term statistics stay in their metadata unit, not the live unit."""
    from homeassistant.components import recorder as recorder_module

    from custom_components.spot_of_shade import backfill, recorder

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set(
        "sensor.pv", "1.2", {"unit_of_measurement": "kW", "state_class": "measurement"}
    )
    runtime.data.reset()
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def no_raw(hass_, entity_id, start, end):
        return []

    async def two_hours(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=10),
                "end": day.replace(hour=11),
                "max": 500,
            }
        ]

    class FakeInstance:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    monkeypatch.setattr(recorder_module, "get_instance", lambda hass_: FakeInstance())
    monkeypatch.setattr(recorder, "_query_statistic_unit", lambda hass_, entity_id: "W")
    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", no_raw)
    monkeypatch.setattr(backfill, "async_statistics", two_hours)

    await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )
    assert runtime.data.heatmap.reference == 500


@pytest.mark.parametrize(
    "payload",
    [
        [],
        5,
        {"codec": "u32u16-zlib-b64", "grid": [], "payload": "AAAA"},
        {"codec": "u32u16-zlib-b64", "grid": None, "payload": "AAAA"},
    ],
)
async def test_a_malformed_store_payload_starts_empty(
    hass: HomeAssistant, hass_storage, payload
) -> None:
    """A shape the codec does not expect must not abort the whole setup."""
    import json

    store_key = "spot_of_shade.testentry"
    stored = {
        "version": 1,
        "minor_version": 1,
        "key": store_key,
        "data": {"data": payload, "stats": {"samples": 1}},
    }
    hass_storage[store_key] = stored
    store_file = Path(hass.config.path(".storage", store_key))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    original = json.dumps(stored).encode()
    store_file.write_bytes(original)

    try:
        entry = await _setup_entry(hass)
        assert entry.state is ConfigEntryState.LOADED
        assert entry.runtime_data.data.heatmap.filled_cells == 0
        assert entry.runtime_data.data.stats.samples == 0
        backups = sorted(
            store_file.parent.glob(f"{store_key}.unreadable.*")
        )
        assert len(backups) == 1
        assert backups[0].read_bytes() == original
    finally:
        for backup in store_file.parent.glob(f"{store_key}.unreadable.*"):
            backup.unlink(missing_ok=True)
        store_file.unlink(missing_ok=True)


async def test_a_token_reads_the_file_it_was_issued_for(
    hass: HomeAssistant,
) -> None:
    """Validating and reading must use the same ticket.

    A second export between the two steps would otherwise make the old url serve
    the newer file.
    """
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    first_name, first_url = await runtime.async_export_csv()
    token = first_url.split("token=")[1]
    ticket = runtime.export_ticket(token)
    assert ticket is not None

    await runtime.async_export_csv()  # replaces the outstanding ticket
    assert runtime.export_ticket(token) is None  # the url is retired

    download = ticket.read()
    payload, name = download
    # the ticket still serves the bytes it was issued for, not the newer export
    assert name == ticket.filename == first_name
    assert payload.decode("utf-8").startswith("azimuth,elevation,watt,count")


async def test_a_csv_reset_does_not_reread_the_standing_value(
    hass: HomeAssistant, freezer
) -> None:
    """reset_first empties the data layer; the standing value must stay out."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    # refused by the minimum spacing, so the sampler still marks the 500 W value;
    # after the reset the standing 600 W must not slip into the fresh map
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set("sensor.pv", "600", _power(600))
    await hass.async_block_till_done()

    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    import_dir = Path(hass.config.path("spot_of_shade", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "reset.csv"
    source.write_text(f"{start.isoformat()},420\n", encoding="utf-8")

    await runtime.start_import_csv(source, reset_first=True)
    await hass.async_block_till_done()
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()

    index = runtime.grid.cell(*runtime.sun.at(start))
    assert index is not None
    assert runtime.data.heatmap.maxima[index] == 420

    # past the spacing, the heartbeat would take the standing 600 W if the import
    # reset had not marked it
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert runtime.data.heatmap.maxima[index] == 420


async def test_an_expired_ticket_releases_its_payload(
    hass: HomeAssistant, freezer
) -> None:
    """The bytes go away when the link can no longer be used."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    _, url = await runtime.async_export_csv()
    token = url.split("token=")[1]
    assert runtime.export_ticket(token) is not None

    freezer.tick(timedelta(minutes=11))
    assert runtime.export_ticket(token) is None
    assert runtime.exporter.ticket is None


async def test_a_failed_upload_copy_leaves_no_half_file(
    monkeypatch, tmp_path
) -> None:
    """A copy that dies after creating the target must not leave it behind."""
    from custom_components.spot_of_shade import backfill

    source = tmp_path / "in.csv"
    source.write_text("a,b\n", encoding="utf-8")
    attempted: list[Path] = []

    def broken(_source, target):
        attempted.append(Path(target))
        Path(target).write_text("half", encoding="utf-8")
        raise OSError("disk full")

    monkeypatch.setattr("shutil.copyfile", broken)
    with pytest.raises(OSError):
        backfill._copy_upload(source)
    assert attempted and all(not target.exists() for target in attempted)


async def test_raw_data_keeps_the_statistics_out_of_its_hour(
    hass: HomeAssistant, monkeypatch
) -> None:
    """An hour with raw data stays raw even when that value is out of bounds.

    Otherwise the hourly statistics fill the same hour a second time, and a 0 W
    value can be painted into the twilight the raw data never reached.
    """
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46, "longitude": 13.32}
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def night_raw(hass_, entity_id, start, end):
        # 00:30 UTC in June: the sun is far below the lower bound of the grid
        return [{"state": "0", "last_changed": day.replace(hour=0, minute=30)}]

    async def night_statistic(hass_, statistic_id, start, end):
        return [
            {
                "start": day.replace(hour=0),
                "end": day.replace(hour=1),
                "max": 60,
            }
        ]

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", night_raw)
    monkeypatch.setattr(backfill, "async_statistics", night_statistic)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )

    # the raw value was seen and rejected, but its hour stays raw
    assert result["counts"]["raw"]["outside"] == 1
    assert result["counts"]["lts"]["hours_written"] == 0
    assert result["counts"]["lts"]["cells_written"] == 0


async def test_an_ancient_start_is_clamped(hass: HomeAssistant, monkeypatch) -> None:
    """A typo like 1900 would queue tens of thousands of recorder queries."""
    from custom_components.spot_of_shade import recorder

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    start, _end = recorder.validate_import_window(
        hass, datetime(1900, 1, 1, tzinfo=dt_util.UTC)
    )
    assert start > dt_util.utcnow() - timedelta(days=recorder.MAX_HISTORY_DAYS + 1)


async def test_a_measurement_outside_the_window_widens_the_crop(
    hass: HomeAssistant, freezer
) -> None:
    """crop: auto derives its window from the data, so it must follow the data."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    # a picture cropped to the cells around north, where no sun ever stands
    runtime.window_state.window = bounds.Window(columns=(0, 5), rows=None)
    assert runtime.window.columns == (0, 5)

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()

    assert runtime.window.columns != (0, 5)
    position = runtime.sampler.last_position
    assert position is not None
    index = runtime.grid.cell(*position)
    assert index is not None
    _row, column = divmod(index, runtime.grid.columns)
    assert runtime.window.columns is None or (
        runtime.window.columns[0] <= column <= runtime.window.columns[1]
    )

    assert runtime.window_info is not None and runtime.window_info["cropped"] is True
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert sensor_id is not None
    status = hass.states.get(sensor_id)
    assert status is not None
    assert "window" not in status.attributes


async def test_a_dim_sample_outside_the_window_is_not_refreshed(
    hass: HomeAssistant, freezer
) -> None:
    """measure() ignores dim cells, so a refresh would repeat the same no-op."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    runtime.window_state.window = bounds.Window(columns=(0, 5), rows=None)
    runtime.add_measurement(180, 60, 5000, at=dt_util.utcnow())  # the reference

    calls: list[int] = []
    runtime.async_refresh_suggestion = lambda: calls.append(1)

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "1", _power(1))
    await hass.async_block_till_done()
    # the sample reached the sampler, so the missing refresh is the USED_SHARE gate
    assert runtime.data.heatmap.filled_cells == 2
    assert calls == []  # 1 W is below 2 % of 5000, so it cannot move the extent


async def test_auto_crop_follows_a_fresh_live_entry(
    hass: HomeAssistant, freezer
) -> None:
    """A new entry starts on the full grid; the first real sample crops it."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    assert runtime.window == bounds.Window()  # empty map, no extent yet

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "800", _power(800))
    await hass.async_block_till_done()

    assert runtime.window != bounds.Window()
    assert runtime.window.rows is not None


async def test_a_sample_inside_the_extent_does_not_refresh_a_full_window(
    hass: HomeAssistant, freezer
) -> None:
    """While the window is full, only a sample outside the extent can move it."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    assert runtime.add_measurement(90, 10, 800, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()
    runtime.window_state.window = bounds.Window()  # a full circle keeps the full window

    assert (
        runtime.window_state.should_follow(runtime.data.heatmap, 90, 10) is False
    )  # inside the extent

    # the sample is already in the map, as in the live path, but outside the extent
    assert runtime.add_measurement(200, 30, 700, at=dt_util.utcnow())
    assert runtime.window_state.should_follow(runtime.data.heatmap, 200, 30) is True


async def test_zero_watt_samples_do_not_refresh_the_crop(
    hass: HomeAssistant, freezer
) -> None:
    """0 W is a measurement, but it gives measure() no extent to crop to."""
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    calls: list[int] = []
    runtime.async_refresh_suggestion = lambda: calls.append(1)

    # 0 -> 0 is a report, not a state change; go through unavailable so the first
    # accepted value is a real 0 W measurement
    hass.states.async_set("sensor.pv", "unavailable")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "0", _power(0))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 1
    assert calls == []


async def test_unloading_while_the_unit_is_resolved_starts_nothing(
    hass: HomeAssistant, monkeypatch
) -> None:
    """No reset, no task and no store write may follow an unload."""
    import asyncio

    from custom_components.spot_of_shade import recorder
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    gate = asyncio.Event()

    async def slow_unit(hass_, entity_id):
        await gate.wait()
        return 1.0

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(recorder, "async_unit_factor", slow_unit)

    started = asyncio.create_task(
        runtime.start_import_history(dt_util.utcnow() - timedelta(days=1))
    )
    await asyncio.sleep(0)
    assert runtime.import_running is True

    assert await hass.config_entries.async_unload(entry.entry_id)
    gate.set()
    with pytest.raises(BackfillError) as caught:
        await started
    assert caught.value.translation_key == "entry_not_loaded"
    assert runtime.imports.task is None


async def test_an_unsupported_unit_is_reported_as_a_repair_issue(
    hass: HomeAssistant, freezer
) -> None:
    """A sensor stuck on MW looks alive but records nothing; say so."""
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    registry = ir.async_get(hass)
    issue_id = f"unsupported_unit_{entry.entry_id}"

    hass.states.async_set("sensor.pv", "1.2", _power(1.2, "MW"))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is not None

    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_a_closed_importer_reports_the_entry_id(hass: HomeAssistant) -> None:
    """The service error's translation needs the entry, not a bare key."""
    from custom_components.spot_of_shade.const import (
        SERVICE_IMPORT_HISTORY,
    )

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.imports._closed = True

    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_IMPORT_HISTORY,
            {
                ATTR_ENTRY_ID: entry.entry_id,
                "start": (dt_util.utcnow() - timedelta(days=1)).date().isoformat(),
            },
            blocking=True,
        )
    assert caught.value.translation_key == "entry_not_loaded"
    assert caught.value.translation_placeholders["entry_id"] == entry.entry_id


async def test_an_import_step_aborts_when_the_entry_disappears(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A form error cannot be shown for an entry that is no longer loaded."""
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    async def gone(*args, **kwargs):
        raise BackfillError("entry_not_loaded", entry_id=entry.entry_id)

    monkeypatch.setattr(runtime, "start_import_history", gone)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    started = await hass.config_entries.options.async_configure(
        form["flow_id"], {"next_step_id": "import_history"}
    )
    result = await hass.config_entries.options.async_configure(
        started["flow_id"], {"start": "2026-01-01"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "entry_not_loaded"


async def test_an_unsupported_unit_issue_follows_the_unit(
    hass: HomeAssistant, freezer
) -> None:
    """A second unusable unit must replace the first on the repair card."""
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    registry = ir.async_get(hass)
    issue_id = f"unsupported_unit_{entry.entry_id}"

    hass.states.async_set("sensor.pv", "1", _power(1, "MW"))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_placeholders["unit"] == "MW"

    hass.states.async_set("sensor.pv", "1", _power(1, "BTU"))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_placeholders["unit"] == "BTU"

    # a missing sensor is reported by the missing issue, not by this one
    hass.states.async_set("sensor.pv", "unavailable", _power(0))
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_a_rounded_sample_at_the_threshold_is_shown(
    hass: HomeAssistant, freezer
) -> None:
    """The crop gate has to use the rounded maximum measure() sees."""
    from custom_components.spot_of_shade import bounds
    from custom_components.spot_of_shade.const import CROP_AUTO

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = CROP_AUTO
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    runtime.window_state.window = bounds.Window(columns=(0, 5), rows=None)
    runtime.add_measurement(180, 60, 5000, at=dt_util.utcnow())  # threshold 100

    calls: list[int] = []
    runtime.async_refresh_suggestion = lambda: calls.append(1)

    # 99.6 is stored as 100, which reaches the 2 % threshold of 5000
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "99.6", _power(99.6))
    await hass.async_block_till_done()
    assert calls


async def test_only_the_import_query_asks_for_attributes(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The attribute join is needed per row for the unit, not for the cadence."""
    from homeassistant.components import recorder as recorder_module
    from homeassistant.components.recorder import history as history_module

    from custom_components.spot_of_shade import recorder

    seen: list[bool] = []

    def fake_states(
        hass_, start, end, entity_id, *, no_attributes, include_start_time_state
    ):
        seen.append(no_attributes)
        return {}

    class FakeInstance:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    monkeypatch.setattr(recorder_module, "get_instance", lambda hass_: FakeInstance())
    monkeypatch.setattr(history_module, "state_changes_during_period", fake_states)
    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)

    now = dt_util.utcnow()
    await recorder.async_collect_timestamps(
        hass, "sensor.pv", days=1, max_rows=100
    )
    assert seen == [True]  # cadence analysis: timestamps only

    await recorder.async_raw_states(hass, "sensor.pv", now - timedelta(days=1), now)
    assert seen[-1] is False  # import: attributes for the per-row unit


async def test_the_export_service_returns_an_absolute_url(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A script that uses the response should not have to know the base url."""
    from custom_components.spot_of_shade import http as http_module
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    monkeypatch.setattr(http_module, "get_url", lambda hass_: "https://haus.example/")
    entry = await _setup_entry(hass)

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["url"].startswith("https://haus.example/api/spot_of_shade/export/")
    assert "?token=" in result["url"]
    assert result == {
        "filename": "ost-heatmap.csv",
        "url": result["url"],
    }


async def test_the_entry_is_registered_as_a_service(hass: HomeAssistant) -> None:
    """The dialog calls it a service; the registry should not say "device"."""
    from homeassistant.helpers import device_registry as dr

    entry = await _setup_entry(hass)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None
    assert device.entry_type is dr.DeviceEntryType.SERVICE


async def test_services_exist_before_any_entry_is_loaded(hass: HomeAssistant) -> None:
    """An automation may call a service while no entry is loaded.

    Registering them per entry made them disappear with the entry; the handlers
    validate the entry they are given instead.
    """
    from custom_components.spot_of_shade.const import (
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
        SERVICE_IMPORT_HISTORY,
    )

    assert await async_setup_component(hass, DOMAIN, {})
    assert set(hass.services.async_services()[DOMAIN]) == {
        SERVICE_IMPORT_HISTORY,
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
    }


async def test_invalid_stored_config_raises_a_setup_error(
    hass: HomeAssistant,
) -> None:
    """A broken entry must be reported as a setup error, not as a quiet False."""
    from homeassistant.exceptions import ConfigEntryError

    from custom_components.spot_of_shade import async_setup_entry

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_NAME: "Ost", CONF_LOCATION: ENTRY_DATA[CONF_LOCATION]},
        title="Ost",
        entry_id="broken",
    )
    entry.add_to_hass(hass)
    with pytest.raises(ConfigEntryError) as caught:
        await async_setup_entry(hass, entry)
    assert caught.value.translation_key == "invalid_config"

    # and through HA's machinery the entry ends in SETUP_ERROR, not in a retry
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_log_says_when_the_sensor_is_lost_and_comes_back(
    hass: HomeAssistant, caplog
) -> None:
    """One info line per transition, not one per heartbeat."""
    import logging

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass)
    logger = "custom_components.spot_of_shade.health"

    def lines() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.name == logger]

    with caplog.at_level(logging.INFO, logger=logger):
        hass.states.async_set("sensor.pv", "unavailable")
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done()
        assert lines() == ["Power sensor sensor.pv is unavailable"]

        # a heartbeat without a change must not repeat the line
        caplog.clear()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
        await hass.async_block_till_done()
        assert lines() == []

        hass.states.async_remove("sensor.pv")
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=183))
        await hass.async_block_till_done()
        assert lines() == ["Power sensor sensor.pv is missing"]

        caplog.clear()
        hass.states.async_set("sensor.pv", "0", _power(0))
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=244))
        await hass.async_block_till_done()
        assert lines() == ["Power sensor sensor.pv is available again"]

    assert entry.runtime_data.sensor_health().value == "ok"


async def test_diagnostics_round_the_location(hass: HomeAssistant) -> None:
    """Both copies of the coordinates are rounded: the address is diagnostic only."""
    import json

    from custom_components.spot_of_shade.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    assert await async_setup_component(hass, "diagnostics", {})
    data = dict(ENTRY_DATA)
    data[CONF_LOCATION] = {"latitude": 52.46371, "longitude": 13.32149}
    entry = await _setup_entry(hass, data)

    payload = await async_get_config_entry_diagnostics(hass, entry)
    assert payload["location"] == {
        "latitude": 52.46,
        "longitude": 13.32,
    }
    assert payload["config"][CONF_LOCATION] == {
        "latitude": 52.46,
        "longitude": 13.32,
    }
    text = json.dumps(payload)
    assert "52.46371" not in text
    assert "13.32149" not in text


async def test_non_finite_cell_size_is_a_setup_error(hass: HomeAssistant) -> None:
    """JSON can carry Infinity; the conversion must not escape as OverflowError."""
    from homeassistant.exceptions import ConfigEntryError

    from custom_components.spot_of_shade import async_setup_entry

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**ENTRY_DATA, CONF_CELL_SIZE: float("inf")},
        title="Ost",
        entry_id="inf",
    )
    entry.add_to_hass(hass)
    with pytest.raises(ConfigEntryError):
        await async_setup_entry(hass, entry)


async def test_a_service_is_refused_while_the_entry_failed_to_set_up(
    hass: HomeAssistant,
) -> None:
    """runtime_data survives a failed setup; the service must not use it."""
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="broken-setup"
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.spot_of_shade.runtime.SpotOfShadeRuntime.async_setup",
        side_effect=RuntimeError("boom"),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert hasattr(entry, "runtime_data")
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_CSV,
            {ATTR_ENTRY_ID: entry.entry_id},
            blocking=True,
        )
    assert caught.value.translation_key == "entry_not_loaded"


async def test_a_second_entry_may_share_the_power_sensor(hass: HomeAssistant) -> None:
    """An entry is a view: another grid, crop or scale on the same sensor is fine.

    This instance uses two forecast entries on one sensor on purpose.
    """
    await _setup_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Zweit", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "location"


async def test_options_export_horizon_offers_the_form_and_a_download(
    hass: HomeAssistant, hass_client
) -> None:
    """The menu entry shows the sliders and delivers a text download, no file."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    for elevation in range(15, 60, 5):
        runtime.add_measurement(180, elevation, 500, at=dt_util.utcnow())

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] == "menu"
    assert "export_horizon" in flow["menu_options"]
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "export_horizon"}
    )
    assert form["type"] == "form"
    assert "path" not in (form.get("description_placeholders") or {})
    schema = form["data_schema"].schema
    keys = {str(getattr(key, "schema", key)) for key in schema}
    assert {CONF_BAND_SHARE, CONF_PEAK_FLOOR} <= keys

    done = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {CONF_BAND_SHARE: 25.0, CONF_PEAK_FLOOR: 10.0},
    )
    assert done["type"] == "abort"
    assert done["reason"] == "horizon_exported"
    assert set(done["description_placeholders"]) == {
        "name",
        "measured",
        "empty",
        "thin",
        "download",
    }
    assert done["description_placeholders"]["name"] == "Ost"
    assert done["description_placeholders"]["measured"] == "1"
    assert done["description_placeholders"]["empty"] == "71"
    assert done["description_placeholders"]["thin"] == "72"
    ticket = runtime.exporter.ticket
    assert ticket is not None
    payload, filename = ticket.read()
    assert filename == "ost-horizon.txt"

    # the abort carries a download link, and the view serves the text file
    import re
    from urllib.parse import urlparse

    download = done["description_placeholders"]["download"]
    match = re.search(r'href="([^"]+)"', download)
    assert match is not None and 'target="_blank"' in download
    parsed = urlparse(match.group(1))
    client = await hass_client()
    response = await client.get(f"{parsed.path}?{parsed.query}")
    assert response.status == 200
    assert response.content_type == "text/plain"
    assert await response.read() == payload
    assert not Path(hass.config.path("spot_of_shade", "exports")).exists()


async def test_export_horizon_returns_an_absolute_url(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The action promises a link a notification can carry, like the CSV export."""
    from custom_components.spot_of_shade import http as http_module
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_HORIZON

    monkeypatch.setattr(http_module, "get_url", lambda hass_: "https://haus.example/")
    entry = await _setup_entry(hass)
    for elevation in range(15, 60, 5):
        entry.runtime_data.add_measurement(180, elevation, 500, at=dt_util.utcnow())

    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["url"].startswith("https://haus.example/api/spot_of_shade/export/")
    assert "?token=" in result["url"]
    assert result["filename"] == "ost-horizon.txt"


async def test_options_export_horizon_reports_an_empty_map(
    hass: HomeAssistant,
) -> None:
    """The form stays open with the translated error, no link and no file."""
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "export_horizon"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {CONF_BAND_SHARE: 3.0, CONF_PEAK_FLOOR: 5.0},
    )
    assert result["type"] == "form"
    assert result["step_id"] == "export_horizon"
    assert result["errors"] == {"base": "horizon_empty"}
    assert entry.runtime_data.exporter.ticket is None


async def test_options_export_horizon_rejects_out_of_range_thresholds(
    hass: HomeAssistant,
) -> None:
    """A submission outside the slider ranges is refused before the handler."""
    from homeassistant.data_entry_flow import InvalidData

    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "export_horizon"}
    )
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            form["flow_id"],
            {CONF_BAND_SHARE: 100.0, CONF_PEAK_FLOOR: 10.0},
        )
    assert entry.runtime_data.exporter.ticket is None


async def test_export_csv_is_admin_only(hass: HomeAssistant) -> None:
    """Exports expose the heatmap, so they get the same gate as the imports."""
    from homeassistant.exceptions import Unauthorized

    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    await _setup_entry(hass)
    user = await hass.auth.async_create_user("guest", group_ids=[])
    user.is_owner = False
    user.is_active = True
    assert user.is_admin is False

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_EXPORT_CSV,
            {ATTR_ENTRY_ID: "testentry"},
            blocking=True,
            context=Context(user_id=user.id),
        )


async def test_a_new_export_retires_the_previous_link(
    hass: HomeAssistant, hass_client
) -> None:
    """One ticket per service: a newer export makes the old URL stop working."""
    from urllib.parse import urlparse

    from custom_components.spot_of_shade.const import (
        SERVICE_EXPORT_CSV,
        SERVICE_EXPORT_HORIZON,
    )

    entry = await _setup_entry(hass)
    entry.runtime_data.add_measurement(180, 30, 500, at=dt_util.utcnow())
    csv = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    horizon = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_HORIZON,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )

    client = await hass_client()
    old = urlparse(csv["url"])
    assert (await client.get(f"{old.path}?{old.query}")).status == 401
    new = urlparse(horizon["url"])
    response = await client.get(f"{new.path}?{new.query}")
    assert response.status == 200
    assert response.content_type == "text/plain"


async def test_a_generated_download_name_is_safe_for_the_header(
    hass: HomeAssistant, hass_client
) -> None:
    """A service name with quotes or a newline must not break the header."""
    from urllib.parse import urlparse

    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV

    data = {**ENTRY_DATA, CONF_NAME: 'a"b\nc'}
    entry = await _setup_entry(hass, data)
    entry.runtime_data.add_measurement(180, 30, 500, at=dt_util.utcnow())
    result = await hass.services.async_call(
        DOMAIN,
        SERVICE_EXPORT_CSV,
        {ATTR_ENTRY_ID: entry.entry_id},
        blocking=True,
        return_response=True,
    )
    filename = entry.runtime_data.exporter.ticket.filename
    assert '"' not in filename and '\n' not in filename
    parsed = urlparse(result["url"])
    client = await hass_client()
    response = await client.get(f"{parsed.path}?{parsed.query}")
    assert response.status == 200
    assert 'filename="' in response.headers["Content-Disposition"]
    assert '\n' not in response.headers["Content-Disposition"]


async def test_a_missing_sensor_is_only_reported_after_home_assistant_started(
    hass: HomeAssistant, caplog
) -> None:
    """The bootstrap still loads other integrations; that is not a missing sensor."""
    import logging

    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState
    from homeassistant.helpers import issue_registry as ir

    # `starting` is the state while the bootstrap loads the other integrations;
    # `is_running` is already true there, which is why the gate asks for running
    hass.set_state(CoreState.starting)
    assert hass.is_running is True
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, title="Ost", entry_id="boot"
    )
    entry.add_to_hass(hass)

    logger = "custom_components.spot_of_shade.health"
    with caplog.at_level(logging.INFO, logger=logger):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        registry = ir.async_get(hass)
        issue_id = f"sensor_missing_{entry.entry_id}"
        assert registry.async_get_issue(DOMAIN, issue_id) is None
        assert "is missing" not in caplog.text

        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()

        assert registry.async_get_issue(DOMAIN, issue_id) is not None
        assert "is missing" in caplog.text


async def test_the_version_lookup_failure_is_ignored(
    hass: HomeAssistant, monkeypatch
) -> None:
    async def boom(hass_, domain):
        raise RuntimeError("registry down")

    monkeypatch.setattr("custom_components.spot_of_shade.async_get_integration", boom)
    entry = await _setup_entry(hass)
    assert entry.runtime_data.version == "unknown"


async def test_an_invalid_initial_import_is_dropped(
    hass: HomeAssistant, caplog
) -> None:
    from custom_components.spot_of_shade.const import CONF_INITIAL_IMPORT

    data = dict(ENTRY_DATA)
    data[CONF_INITIAL_IMPORT] = {"start": "not a date"}
    with caplog.at_level("WARNING", logger="custom_components.spot_of_shade"):
        entry = await _setup_entry(hass, data)
    assert CONF_INITIAL_IMPORT not in entry.data
    assert "Ignoring invalid initial import" in caplog.text
    assert entry.runtime_data.import_running is False


async def test_removing_an_entry_removes_its_store(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade import async_remove_entry

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    await async_remove_entry(hass, entry)
    assert runtime.removing is True
    from pathlib import Path as P

    assert not P(hass.config.path(".storage", "spot_of_shade.testentry")).exists()


async def test_direct_remove_closes_the_limit_warning(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade import async_remove_entry
    from custom_components.spot_of_shade.const import CONF_MAX_POWER

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    await async_remove_entry(hass, entry)
    runtime.limit_warning.exceeded(300)
    assert runtime.limit_warning.task is None


async def test_a_broken_update_reloads_the_entry(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    hass.config_entries.async_update_entry(entry, data={})
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_the_max_power_limit_is_applied(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    assert entry.runtime_data.add_measurement(180, 30, 200) is False
    assert entry.runtime_data.add_measurement(180, 30, 50) is True


async def test_live_max_power_warning_is_one_episode_notification(
    hass: HomeAssistant, freezer
) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.spot_of_shade.const import CONF_MAX_POWER

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    note_id = f"spot_of_shade_{entry.entry_id}_limit"

    def notes():
        return hass.data.get("persistent_notification", {})

    # The source already sent 0 W at setup; a new over-limit report starts one
    # warning episode with the limit and value.
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "200", _power(200))
    # The warning is created by a background task; wait for it before reading.
    await hass.async_block_till_done(wait_background_tasks=True)
    note = notes().get(note_id)
    assert note is not None
    assert "200" in note["message"]
    assert "100" in note["message"]

    # A dismissed warning stays gone while the episode is still active, and
    # further over-limit reports refresh the quiet timer without re-creating it.
    from homeassistant.components import persistent_notification

    persistent_notification.async_dismiss(hass, note_id)
    freezer.tick(timedelta(hours=1))
    hass.states.async_set("sensor.pv", "250", _power(250))
    await hass.async_block_till_done()
    assert note_id not in notes()

    # 24 hours without another violation end the episode; a new one warns again.
    freezer.tick(timedelta(hours=25))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "300", _power(300))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert note_id in notes()


async def test_a_value_above_the_storage_limit_is_discarded(
    hass: HomeAssistant,
) -> None:
    from custom_components.spot_of_shade.heatmap import MAX_VALUE

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.add_measurement(180, 30, MAX_VALUE + 100) is False
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.stats.samples == 0
    assert runtime.data.stats.last_sample is None
    assert runtime.add_measurement(180, 30, 2.5, at=dt_util.utcnow()) is True
    assert runtime.data.heatmap.reference == 3
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 3


async def test_the_auto_window_does_not_follow_when_cropping_is_off(
    hass: HomeAssistant,
) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_CROP] = "off"
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    assert runtime.window_state.should_follow(runtime.data.heatmap, 180, 30) is False


async def test_the_analysis_republishes_a_changed_window(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A crop that only the analysis changes must rotate the image token."""
    from custom_components.spot_of_shade import analysis
    from custom_components.spot_of_shade.sampling import SamplingAnalysis

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.add_measurement(180, 30, 800, at=dt_util.utcnow())
    before_window = runtime.window
    before_version = runtime.data.pixel_version

    async def fake(hass_, config):
        return SamplingAnalysis(sample_count=30, total_rows=30, enough_data=True)

    monkeypatch.setattr(analysis, "async_analyze", fake)
    await runtime.async_refresh_analysis()

    assert runtime.window != before_window
    assert runtime.data.pixel_version == before_version + 1


async def test_a_failing_analysis_is_only_logged(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import analysis

    async def boom(hass_, config):
        raise RuntimeError("recorder down")

    monkeypatch.setattr(analysis, "async_analyze", boom)
    entry = await _setup_entry(hass)
    await entry.runtime_data.async_refresh_analysis()


async def test_services_reject_a_bad_start(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import (
        CONF_START,
        SERVICE_IMPORT_HISTORY,
    )

    entry = await _setup_entry(hass)
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_IMPORT_HISTORY,
            {ATTR_ENTRY_ID: entry.entry_id, CONF_START: "not a date"},
            blocking=True,
        )
    assert caught.value.translation_key == "invalid_start"


def test_registering_the_services_twice_is_a_no_op(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import SERVICE_IMPORT_HISTORY
    from custom_components.spot_of_shade.services import async_register_services

    async_register_services(hass)
    handler = hass.services.async_services()[DOMAIN][SERVICE_IMPORT_HISTORY]
    async_register_services(hass)
    assert (
        hass.services.async_services()[DOMAIN][SERVICE_IMPORT_HISTORY] is handler
    )


async def test_a_closed_importer_refuses_to_start(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    entry.runtime_data.imports._closed = True
    with pytest.raises(BackfillError) as caught:
        await entry.runtime_data.start_import_history(
            dt_util.utcnow() - timedelta(days=1)
        )
    assert caught.value.translation_key == "entry_not_loaded"


async def test_cancelling_an_import_waits_for_the_task(
    hass: HomeAssistant, caplog
) -> None:
    import asyncio

    entry = await _setup_entry(hass)
    imports = entry.runtime_data.imports

    # no task at all
    await imports.async_cancel()

    imports.task = asyncio.get_running_loop().create_task(asyncio.sleep(10))
    await imports.async_cancel()
    assert imports.task.cancelled()

    # a finished task is not awaited again
    done = asyncio.get_running_loop().create_task(asyncio.sleep(0))
    await done
    imports.task = done
    await imports.async_cancel()

    # a task that turns a cancellation into a normal error is only logged
    async def stubborn():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            raise ValueError("cleanup failed") from None

    imports.task = asyncio.get_running_loop().create_task(stubborn())
    await asyncio.sleep(0)
    with caplog.at_level("DEBUG", logger="custom_components.spot_of_shade.importer"):
        await imports.async_cancel()
    assert "Import task failed during unload" in caplog.text


async def test_a_failing_cleanup_does_not_fail_the_import(
    hass: HomeAssistant, monkeypatch
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    source = Path(hass.config.path("spot_of_shade", "imports")) / "cleanup.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("180,30,500", encoding="utf-8")

    async def boom(path):
        raise OSError("cannot remove")

    monkeypatch.setattr(runtime.imports, "_async_remove_file", boom)
    await runtime.start_import_csv(source, cleanup=True)
    for _ in range(100):
        if not runtime.import_running:
            break
        await hass.async_block_till_done()
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1


async def test_removing_a_directory_as_a_file_is_logged(
    hass: HomeAssistant, caplog
) -> None:
    entry = await _setup_entry(hass)
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    with caplog.at_level("DEBUG", logger="custom_components.spot_of_shade.importer"):
        await entry.runtime_data.imports._async_remove_file(directory)
    assert "Could not remove" in caplog.text


async def test_a_failing_partial_save_is_logged(
    hass: HomeAssistant, monkeypatch, caplog
) -> None:
    entry = await _setup_entry(hass)

    async def boom():
        raise OSError("disk full")

    monkeypatch.setattr(entry.runtime_data.data, "async_save", boom)
    with caplog.at_level("ERROR", logger="custom_components.spot_of_shade.importer"):
        await entry.runtime_data.imports._async_flush_partial()
    assert "Could not save the Spot of Shade data" in caplog.text


def test_view_for_ignores_an_inverted_window() -> None:
    from types import SimpleNamespace

    from custom_components.spot_of_shade.heatmap import Grid
    from custom_components.spot_of_shade.image import view_for

    view = view_for(Grid(), SimpleNamespace(columns=(5, 1), rows=(3, 2)))
    assert view.column0 == 0
    assert view.row0 == 0


async def test_the_image_is_cached(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.image import SpotOfShadeHeatmapImage

    entry = await _setup_entry(hass)
    entity = SpotOfShadeHeatmapImage(entry.runtime_data)
    entity.hass = hass
    first = await entity.async_image()
    second = await entity.async_image()
    assert first is not None
    assert second == first


def test_a_crop_without_a_tick_gets_an_axis_mark() -> None:
    from custom_components.spot_of_shade.bounds import Window
    from custom_components.spot_of_shade.const import LABELS_DEGREES
    from custom_components.spot_of_shade.heatmap import Grid, Heatmap
    from custom_components.spot_of_shade.image import _render

    grid = Grid()
    payload = _render(
        Heatmap.empty(grid), 3, LABELS_DEGREES, "en", Window(columns=(1, 20))
    )
    assert payload.startswith(b"\x89PNG")


def test_narrow_labels_are_skipped() -> None:
    from custom_components.spot_of_shade.bounds import Window
    from custom_components.spot_of_shade.const import LABELS_DEGREES
    from custom_components.spot_of_shade.heatmap import Grid, Heatmap
    from custom_components.spot_of_shade.image import _render

    payload = _render(
        Heatmap.empty(Grid()),
        1,
        LABELS_DEGREES,
        "en",
        Window(columns=(0, 1)),
    )
    assert payload.startswith(b"\x89PNG")


def test_config_helpers_cover_their_fallbacks(hass: HomeAssistant) -> None:
    from datetime import date

    from custom_components.spot_of_shade import config_flow

    assert config_flow._as_int("x", 7) == 7
    assert config_flow._iso_date(None) is None
    assert config_flow._iso_date(date(2026, 11, 29)) == "2026-11-29"
    assert config_flow._iso_date(datetime(2026, 11, 29, 8, 0)) == "2026-11-29"
    assert config_flow._iso_date("  ") is None
    assert config_flow._iso_date("2026-11-29") == "2026-11-29"

    flow = config_flow.SpotOfShadeConfigFlow()
    flow.hass = hass
    hass.states.async_set(
        "sensor.pv", "1", {"friendly_name": "Balkon PV", "unit_of_measurement": "W"}
    )
    assert flow._default_name("sensor.pv") == "Balkon PV"
    hass.states.async_set("sensor.pv", "1", {"unit_of_measurement": "W"})
    assert flow._default_name("sensor.pv") == "Pv"
    assert flow._default_name("sensor.unknown") == "Unknown"


async def test_the_analysis_failure_falls_back_to_one_degree(
    hass: HomeAssistant, monkeypatch
) -> None:
    from custom_components.spot_of_shade import config_flow

    async def boom(hass_, config, days=None):
        raise RuntimeError("recorder down")

    monkeypatch.setattr(config_flow, "async_analyze", boom)
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "none", CONF_CROP: "auto"}
    )
    assert result["step_id"] == "resolution"
    assert result["description_placeholders"]["recommendation"] == "1°"


async def test_the_history_step_can_request_an_import(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import CONF_INITIAL_IMPORT, CONF_START

    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LABELS: "none", CONF_CROP: "auto"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["step_id"] == "history"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": True, CONF_START: "2026-01-01"}
    )
    assert result["type"] == "create_entry"
    assert result["data"][CONF_INITIAL_IMPORT][CONF_START] == "2026-01-01"


async def test_invalid_stored_labels_and_crop_fall_back(hass: HomeAssistant) -> None:
    from custom_components.spot_of_shade.const import CONF_LABELS

    data = dict(ENTRY_DATA)
    data[CONF_LABELS] = "weird"
    data[CONF_CROP] = "weird"
    entry = await _setup_entry(hass, data)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    # the garbage labels/crop must not disturb the reconfigure flow
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_resolution"


async def test_reconfigure_survives_an_out_of_range_stored_cell_size(
    hass: HomeAssistant,
) -> None:
    """A hand-edited cell width must not crash the repair flow."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**ENTRY_DATA, CONF_CELL_SIZE: 9},
        title="Ost",
        entry_id="bad-cell-size",
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure_bounds"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure_resolution"
    assert _preselected_cell_size(result) == "5"


async def test_options_steps_abort_when_the_entry_is_gone(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    for step in (
        "image",
        "import_history",
        "import_csv",
        "export_csv",
        "export_horizon",
        "reset",
    ):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        assert await hass.config_entries.async_unload(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"], {"next_step_id": step}
        )
        assert result["type"] == "abort"
        assert result["reason"] == "entry_not_loaded"
        assert await hass.config_entries.async_setup(entry.entry_id)


async def test_options_image_falls_back_for_garbage_stored_values(
    hass: HomeAssistant,
) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_LABELS] = "weird"
    data[CONF_CROP] = "weird"
    entry = await _setup_entry(hass, data)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    assert form["type"] == "form"
    assert form["step_id"] == "image"


async def test_the_options_flow_translates_a_stat_error(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A stat failure while starting the CSV must show its text, not the key."""
    from custom_components.spot_of_shade import config_flow

    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    monkeypatch.setattr(
        config_flow,
        "store_uploaded_file",
        lambda *args: Path(hass.config.path("spot_of_shade", "imports", "x.csv")),
    )

    original = Path.exists

    def broken(self):
        if self.name == "x.csv":
            raise OSError("stat failed")
        return original(self)

    monkeypatch.setattr(Path, "exists", broken)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"file": "00000000-0000-0000-0000-000000000000"}
    )
    assert result["errors"] == {"base": "file_unreadable"}


async def test_options_image_rejects_an_inverted_elevation_crop(
    hass: HomeAssistant,
) -> None:
    from custom_components.spot_of_shade.const import CROP_MANUAL, LABELS_DEGREES

    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            CONF_LABELS: LABELS_DEGREES,
            CONF_CROP: CROP_MANUAL,
            CONF_CROP_AZIMUTH_MIN: 90,
            CONF_CROP_AZIMUTH_MAX: 270,
            CONF_CROP_ELEVATION_MIN: 60,
            CONF_CROP_ELEVATION_MAX: 20,
        },
    )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "crop_range"}
    # nothing was stored, so the next submit starts from the old value again
    assert entry.data.get(CONF_CROP_ELEVATION_MIN) != 60


async def test_a_pending_import_that_cannot_start_notifies(
    hass: HomeAssistant,
) -> None:
    """A start date the import rejects must not end in a silent entry."""
    data = dict(ENTRY_DATA)
    data["initial_import"] = {"start": "2099-01-01", "include_lts": True}
    await _setup_entry(hass, data)
    await hass.async_block_till_done()

    note = hass.data.get("persistent_notification", {}).get("spot_of_shade_testentry")
    assert note is not None
    # without a recorder the import stops before the date is even checked; the
    # point is that the wizard user is told instead of the log alone
    assert "recorder" in note["message"].lower()


async def test_a_pending_import_with_a_bad_start_notifies(
    hass: HomeAssistant,
) -> None:
    """A stored start the parser rejects must still reach the user."""
    data = dict(ENTRY_DATA)
    data["initial_import"] = {"start": "not a date"}
    await _setup_entry(hass, data)
    await hass.async_block_till_done()

    note = hass.data.get("persistent_notification", {}).get("spot_of_shade_testentry")
    assert note is not None
    assert "date" in note["message"].lower()


async def test_option_handlers_guard_direct_input(
    hass: HomeAssistant, monkeypatch, tmp_path
) -> None:
    """The selectors validate first; the handlers still refuse bad direct input."""
    import asyncio
    from types import SimpleNamespace

    from custom_components.spot_of_shade import config_flow as flow_module
    from custom_components.spot_of_shade.config_flow import SpotOfShadeOptionsFlow
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    fake = SimpleNamespace(
        hass=hass,
        config_entry=entry,
        _loaded_runtime=entry.runtime_data,
        _runtime=entry.runtime_data,
    )
    fake.async_show_form = lambda **kwargs: {"type": "form", **kwargs}
    fake.async_abort = lambda **kwargs: {"type": "abort", **kwargs}

    result = await SpotOfShadeOptionsFlow.async_step_import_history(
        fake, {"start": "not a date"}
    )
    assert result["errors"] == {"base": "invalid_start"}

    result = await SpotOfShadeOptionsFlow.async_step_import_csv(fake, {})
    assert result["errors"] == {"base": "csv_failed"}

    for bad in (
        {CONF_BAND_SHARE: 60.0},
        {CONF_PEAK_FLOOR: -1.0},
        {CONF_BAND_SHARE: "not a number"},
    ):
        result = await SpotOfShadeOptionsFlow.async_step_export_horizon(fake, bad)
        assert result["errors"] == {"base": "threshold_range"}, bad
    assert entry.runtime_data.exporter.ticket is None

    monkeypatch.setattr(
        flow_module, "store_uploaded_file", lambda *args: Path("/tmp/upload.csv")
    )

    def running(*args, **kwargs):
        raise BackfillError("already_running")

    monkeypatch.setattr(entry.runtime_data, "start_import_csv", running)
    result = await SpotOfShadeOptionsFlow.async_step_import_csv(fake, {"file": "id"})
    assert result["errors"] == {"base": "already_running"}

    # a cancellation after the temp copy was made must remove it again
    copy = tmp_path / "upload-cancelled.csv"
    copy.write_text("180,30,100\n", encoding="utf-8")
    monkeypatch.setattr(flow_module, "store_uploaded_file", lambda *args: copy)

    async def cancelled(*args, **kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(entry.runtime_data, "start_import_csv", cancelled)
    with pytest.raises(asyncio.CancelledError):
        await SpotOfShadeOptionsFlow.async_step_import_csv(fake, {"file": "id"})
    assert not copy.exists()


async def test_the_flow_helpers_cover_their_fallbacks(hass: HomeAssistant) -> None:
    from types import SimpleNamespace

    from homeassistant.config_entries import SOURCE_RECONFIGURE

    from custom_components.spot_of_shade import config_flow
    from custom_components.spot_of_shade.sampling import SamplingAnalysis

    entry = await _setup_entry(hass)
    flow = config_flow.SpotOfShadeConfigFlow()
    flow.hass = hass
    flow._collected = {
        CONF_NAME: "Ost",
        CONF_POWER_SENSOR: "sensor.pv",
        CONF_MAX_POWER: 0,
        CONF_LOCATION: ENTRY_DATA[CONF_LOCATION],
    }
    flow.context = {"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}

    analysis = SamplingAnalysis(
        sample_count=1,
        total_rows=1,
        enough_data=True,
        median_interval=300,
    )
    assert flow._measured_cell_size(analysis) == config_flow.static_recommendation(300)
    # no stored bin size in the defaults: the runtime's grid is preselected
    assert flow._preselected_cell_size({}, 1) == 1
    # the bounds description falls back to the home location
    placeholders = flow._bounds_placeholders({})
    assert "azimuth" in placeholders

    # a broken configuration aborts instead of raising
    flow.context = {"source": "user"}
    flow._collected = {}
    result = flow._async_finish()
    assert result["type"] == "abort"
    assert result["reason"] == "invalid_config"

    flow._get_reconfigure_entry = lambda: SimpleNamespace(
        data={}, runtime_data=None
    )
    assert flow._stored_cell_size() == 1

    # the wizard validates before storing, so a garbage value only arrives in
    # a direct call - the fallbacks still hold
    flow.context = {"source": "user"}
    flow._collected = {
        CONF_NAME: "Ost",
        CONF_POWER_SENSOR: "sensor.pv",
        CONF_MAX_POWER: 0,
        CONF_LABELS: "weird",
        CONF_CROP: "weird",
        CONF_LOCATION: ENTRY_DATA[CONF_LOCATION],
    }
    form = await flow.async_step_image(None)
    assert form["type"] == "form"

    # the bounds step is defence in depth as well: the selector stops at 89
    rejected = await flow.async_step_bounds({CONF_ELEVATION_MIN: 90})
    assert rejected["errors"] == {"base": "invalid_elevation"}
    accepted = await flow.async_step_bounds({CONF_ELEVATION_MIN: 0})
    assert accepted["type"] == "form"
    assert accepted["step_id"] == "image"


async def test_reconfigure_without_a_location_keeps_the_stored_one(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    hass.config.latitude = 10.0
    hass.config.longitude = 20.0
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"
    # the field and the description numbers show the stored copy, not HA's home
    assert _selector_default(result, CONF_LOCATION) == ENTRY_DATA[CONF_LOCATION]
    assert result["description_placeholders"]["latitude"] == "52.46000"
    assert result["description_placeholders"]["longitude"] == "13.32000"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "reconfigure_bounds"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_AZIMUTH_MIN: 0, CONF_AZIMUTH_MAX: 360, CONF_ELEVATION_MIN: -5},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_LOCATION] == ENTRY_DATA[CONF_LOCATION]


async def test_the_option_handlers_abort_on_import_errors(
    hass: HomeAssistant, monkeypatch
) -> None:
    from types import SimpleNamespace

    from custom_components.spot_of_shade import config_flow as flow_module
    from custom_components.spot_of_shade.config_flow import SpotOfShadeOptionsFlow
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    fake = SimpleNamespace(
        hass=hass,
        config_entry=entry,
        _loaded_runtime=entry.runtime_data,
        _runtime=entry.runtime_data,
    )
    fake.async_show_form = lambda **kwargs: {"type": "form", **kwargs}
    fake.async_abort = lambda **kwargs: {"type": "abort", **kwargs}

    async def started(*args, **kwargs):
        return None

    monkeypatch.setattr(entry.runtime_data, "start_import_history", started)
    result = await SpotOfShadeOptionsFlow.async_step_import_history(
        fake, {"start": "2026-01-01"}
    )
    assert result["reason"] == "import_started"

    monkeypatch.setattr(
        flow_module, "store_uploaded_file", lambda *args: Path("/tmp/x")
    )

    def gone(*args, **kwargs):
        raise BackfillError("entry_not_loaded")

    monkeypatch.setattr(entry.runtime_data, "start_import_csv", gone)
    result = await SpotOfShadeOptionsFlow.async_step_import_csv(fake, {"file": "id"})
    assert result["reason"] == "entry_not_loaded"


async def test_the_options_reset_can_be_cancelled(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    reset = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "reset"}
    )
    reset = await hass.config_entries.options.async_configure(
        reset["flow_id"], {CONF_CONFIRM: False}
    )
    assert reset["reason"] == "reset_cancelled"


async def test_the_status_sensor_carries_the_entry_id(hass: HomeAssistant) -> None:
    """The card finds the entry through the status sensor."""
    entry = await _setup_entry(hass)
    status_id = _entity_id(hass, "sensor", "testentry_status")
    assert status_id is not None
    status = hass.states.get(status_id)
    assert status is not None
    assert status.attributes["entry_id"] == entry.entry_id


async def test_unload_cancels_the_analysis_before_the_final_save(
    hass: HomeAssistant, monkeypatch, hass_storage
) -> None:
    """A late analysis save must not overwrite the store after unload."""
    import asyncio
    import copy

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.spot_of_shade import analysis

    started = asyncio.Event()
    release = asyncio.Event()
    cancelled = asyncio.Event()

    class LateAnalysis:
        def summary(self) -> dict[str, object]:
            return {"sample_count": 7}

    async def slow(hass_, config):
        started.set()
        try:
            await release.wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return LateAnalysis()

    monkeypatch.setattr(analysis, "async_analyze", slow)
    entry = await _setup_entry(hass)
    await started.wait()

    # unload the runtime directly: the config entry cancels its background
    # tasks only after the integration's unload callback returned, so the race
    # is the runtime's to close
    runtime = entry.runtime_data
    await runtime.async_unload()
    assert cancelled.is_set()

    key = "spot_of_shade.testentry"
    assert hass_storage[key]["data"]["stats"]["analysis"] is None
    before = copy.deepcopy(hass_storage[key])

    # without the cancel the analysis would now record its result and schedule
    # a save 60 s later, overwriting the store after the final save
    release.set()
    for _ in range(5):
        await asyncio.sleep(0)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=120))
    await hass.async_block_till_done()
    assert hass_storage[key] == before

    await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_card_heatmap_payload(
    hass: HomeAssistant, hass_ws_client, monkeypatch
) -> None:
    """The card reads the store, window and sun paths over one WebSocket call."""
    import json

    from custom_components.spot_of_shade import codec
    from custom_components.spot_of_shade.codec import decode

    calls: list[int] = []
    original = codec.encode

    def counting_encode(maxima, counts):
        calls.append(1)
        return original(maxima, counts)

    monkeypatch.setattr(codec, "encode", counting_encode)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    assert runtime.data.add_sample(
        180, 30, 500, at=dt_util.utcnow(), schedule_save=False
    )

    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert message["success"], message
    result = message["result"]

    assert result["api_version"] == 4
    assert result["entry_id"] == entry.entry_id
    assert result["title"] == "Ost"
    assert result["status_entity"] and result["status_entity"].endswith("_status")
    assert result["image_entity"] and result["image_entity"].endswith("_heatmap")
    assert result["values"]["codec"] == "u32u16-zlib-b64"
    assert result["values"]["cells"] == (
        result["grid"]["columns"] * result["grid"]["rows"]
    )
    assert result["grid"]["cell_size"] == 1
    assert result["window"]["columns"] == result["grid"]["columns"]
    assert result["window"]["rows"] == result["grid"]["rows"]
    assert result["window_reference"] == 500
    assert result["stats"]["samples"] == 1
    assert result["timezone"] == hass.config.time_zone
    assert result["location"]["latitude"] == pytest.approx(52.46, abs=0.01)

    maxima, counts = decode(
        result["values"]["payload"], result["values"]["cells"]
    )
    index = runtime.data.grid.cell(180, 30)
    assert index is not None
    assert maxima[index] == 500
    assert counts[index] == 1

    solstices = (result["sun_paths"]["june"], result["sun_paths"]["december"])
    assert {len(part) for part in solstices} == {360}
    assert 280 <= len(result["sun_paths"]["today"]) <= 290
    assert any(value is not None for value in result["sun_paths"]["june"])
    assert len(json.dumps(result)) < 1_000_000

    # A second call with no new sample reuses the cached payload.
    await client.send_json(
        {"id": 2, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    again = await client.receive_json()
    assert again["result"]["values"]["payload"] == result["values"]["payload"]
    assert len(calls) == 1

    # A new sample invalidates the cache and appears in the next payload.
    assert runtime.data.add_sample(
        181, 31, 0, at=dt_util.utcnow(), schedule_save=False
    )
    await client.send_json(
        {"id": 3, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    changed = await client.receive_json()
    assert changed["result"]["stats"]["samples"] == 2
    assert changed["result"]["values"]["payload"] != result["values"]["payload"]
    assert len(calls) == 2


async def test_duo_payload_unions_grids_and_keeps_channels(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Two entries land on one union grid with separate maxima and counts."""
    from custom_components.spot_of_shade.codec import decode
    from custom_components.spot_of_shade.heatmap import NO_VALUE

    charge, discharge = await _setup_duo_entries(
        hass,
        {CONF_ELEVATION_MIN: -10, CONF_CELL_SIZE: 2},
        {CONF_ELEVATION_MIN: -90, CONF_CELL_SIZE: 2},
    )
    now = dt_util.utcnow()
    assert charge.runtime_data.data.add_sample(
        180, 30, 1000, at=now, schedule_save=False
    )
    assert discharge.runtime_data.data.add_sample(
        180, 30, 300, at=now, schedule_save=False
    )
    assert discharge.runtime_data.data.add_sample(
        0, -60, 150, at=now, schedule_save=False
    )
    charge.runtime_data.async_refresh_suggestion()
    discharge.runtime_data.async_refresh_suggestion()

    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert message["success"], message
    result = message["result"]

    assert result["api_version"] == 4
    grid = result["grid"]
    assert grid["cell_size"] == 2
    assert grid["azimuth_min"] == 0
    assert grid["azimuth_span"] == 360
    assert grid["elevation_min"] == -90
    assert grid["elevation_max"] == 90
    assert grid["columns"] == 180
    assert grid["rows"] == 91
    # the auto window follows the measured floor with its padding
    assert result["window"]["elevation_min"] <= -60
    assert result["location"]["latitude"] == pytest.approx(52.46, abs=0.01)
    paths = result["sun_paths"]
    assert {len(paths["june"]), len(paths["december"])} == {360}
    assert 280 <= len(paths["today"]) <= 290
    assert any(value is not None for value in paths["june"])
    assert any(value is not None for value in paths["december"])

    channels = result["channels"]
    assert [channel["title"] for channel in channels] == ["Laden", "Entladen"]
    assert [channel["entry_id"] for channel in channels] == [
        charge.entry_id,
        discharge.entry_id,
    ]
    assert channels[0]["status_entity"] == _entity_id(
        hass, "sensor", "chargeentry_status"
    )
    assert channels[1]["image_entity"] == _entity_id(
        hass, "image", "dischargeentry_heatmap"
    )
    assert channels[0]["reference"] == 1000
    assert channels[1]["reference"] == 300
    assert result["reference"] == 1000
    assert channels[0]["window_reference"] == 1000
    assert channels[1]["window_reference"] == 300
    assert result["window_reference"] == 1000
    assert channels[0]["stats"] == {"filled_cells": 1, "samples": 1}
    assert channels[1]["stats"] == {"filled_cells": 2, "samples": 2}

    cells = grid["columns"] * grid["rows"]
    first_maxima, first_counts = decode(channels[0]["values"]["payload"], cells)
    second_maxima, second_counts = decode(channels[1]["values"]["payload"], cells)
    assert channels[0]["values"]["cells"] == cells
    assert channels[1]["values"]["cells"] == cells

    # 180 degrees / 30 degrees: row (30 + 90) / 2 = 60, column 180 / 2 = 90
    shared = 60 * 180 + 90
    assert first_maxima[shared] == 1000
    assert first_counts[shared] == 1
    assert second_maxima[shared] == 300
    assert second_counts[shared] == 1
    # 0 degrees / -60 degrees: row (-60 + 90) / 2 = 15, column 0
    night = 15 * 180
    assert first_maxima[night] == NO_VALUE
    assert first_counts[night] == 0
    assert second_maxima[night] == 150
    assert second_counts[night] == 1
    # the union grid is wider than the charge entry: cells outside stay unseen
    outside = 45 * 180 + 90
    assert first_maxima[outside] == NO_VALUE
    assert second_maxima[outside] == NO_VALUE


async def test_duo_refuses_a_grid_mismatch(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, discharge = await _setup_duo_entries(
        hass, {CONF_CELL_SIZE: 1}, {CONF_CELL_SIZE: 2}
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "grid_mismatch"


async def test_duo_refuses_shifted_lattices(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, discharge = await _setup_duo_entries(
        hass,
        {CONF_CELL_SIZE: 2, CONF_AZIMUTH_MIN: 0},
        {CONF_CELL_SIZE: 2, CONF_AZIMUTH_MIN: 1},
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "grid_mismatch"


async def test_duo_refuses_a_location_mismatch(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, discharge = await _setup_duo_entries(
        hass,
        {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}},
        {CONF_LOCATION: {"latitude": 52.50, "longitude": 13.32}},
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "location_mismatch"


async def test_duo_accepts_a_location_within_tolerance(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, discharge = await _setup_duo_entries(
        hass,
        {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}},
        {CONF_LOCATION: {"latitude": 52.469, "longitude": 13.32}},
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert message["success"], message


async def test_duo_refuses_the_same_entry_twice(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, _discharge = await _setup_duo_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, charge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "same_entry"


async def test_duo_reports_unknown_and_unloaded_entries(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, discharge = await _setup_duo_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, "does-not-exist"],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_found"
    assert await hass.config_entries.async_unload(discharge.entry_id)
    await client.send_json(
        {
            "id": 2,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_loaded"


async def test_duo_requires_read_access_to_both_entries(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, discharge = await _setup_duo_entries(hass)
    first_status = _entity_id(hass, "sensor", "chargeentry_status")
    first_image = _entity_id(hass, "image", "chargeentry_heatmap")
    assert first_status and first_image
    user = MockUser(name="restricted")
    user.mock_policy(
        {"entities": {"entity_ids": {first_status: True, first_image: True}}}
    )
    user.add_to_hass(hass)
    refresh = await hass.auth.async_create_refresh_token(user, client_id="test")
    token = hass.auth.async_create_access_token(refresh)
    client = await hass_ws_client(hass, access_token=token)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [charge.entry_id, discharge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"


async def test_trio_payload_unions_three_grids_and_keeps_channels(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Three entries land on one union grid with separate maxima and counts."""
    from custom_components.spot_of_shade.codec import decode
    from custom_components.spot_of_shade.heatmap import NO_VALUE

    charge, direct, discharge = await _setup_trio_entries(
        hass,
        [
            {CONF_ELEVATION_MIN: -10, CONF_CELL_SIZE: 2},
            {CONF_ELEVATION_MIN: -30, CONF_CELL_SIZE: 2},
            {CONF_ELEVATION_MIN: -90, CONF_CELL_SIZE: 2},
        ],
    )
    now = dt_util.utcnow()
    assert charge.runtime_data.data.add_sample(
        180, 30, 1000, at=now, schedule_save=False
    )
    assert direct.runtime_data.data.add_sample(
        180, 30, 500, at=now, schedule_save=False
    )
    assert discharge.runtime_data.data.add_sample(
        180, 30, 300, at=now, schedule_save=False
    )
    assert discharge.runtime_data.data.add_sample(
        0, -60, 150, at=now, schedule_save=False
    )
    for entry in (charge, direct, discharge):
        entry.runtime_data.async_refresh_suggestion()

    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                discharge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert message["success"], message
    result = message["result"]

    assert result["api_version"] == 4
    grid = result["grid"]
    assert grid["cell_size"] == 2
    assert grid["azimuth_span"] == 360
    assert grid["elevation_min"] == -90
    assert grid["columns"] == 180
    assert grid["rows"] == 91
    paths = result["sun_paths"]
    assert {len(paths["june"]), len(paths["december"])} == {360}
    assert 280 <= len(paths["today"]) <= 290
    assert any(value is not None for value in paths["june"])
    assert any(value is not None for value in paths["december"])
    channels = result["channels"]
    assert [channel["title"] for channel in channels] == [
        "Laden",
        "Direkt",
        "Entladen",
    ]
    assert [channel["reference"] for channel in channels] == [1000, 500, 300]
    assert result["reference"] == 1000
    assert [channel["stats"] for channel in channels] == [
        {"filled_cells": 1, "samples": 1},
        {"filled_cells": 1, "samples": 1},
        {"filled_cells": 2, "samples": 2},
    ]
    cells = grid["columns"] * grid["rows"]
    shared = 60 * 180 + 90
    night = 15 * 180
    for channel, value, night_value in zip(
        channels, (1000, 500, 300), (NO_VALUE, NO_VALUE, 150), strict=True
    ):
        maxima, counts = decode(channel["values"]["payload"], cells)
        assert channel["values"]["cells"] == cells
        assert maxima[shared] == value
        assert counts[shared] == 1
        assert maxima[night] == night_value
        assert counts[night] == (1 if night_value != NO_VALUE else 0)


async def test_trio_refuses_bad_configurations(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct, discharge = await _setup_trio_entries(
        hass,
        [
            {CONF_CELL_SIZE: 1},
            {CONF_CELL_SIZE: 2},
            {CONF_CELL_SIZE: 1},
        ],
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                discharge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "grid_mismatch"
    await client.send_json(
        {
            "id": 2,
            "type": "spot_of_shade/trio",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                charge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "same_entry"


async def test_trio_refuses_a_location_mismatch(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct, discharge = await _setup_trio_entries(
        hass,
        [
            {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}},
            {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}},
            {CONF_LOCATION: {"latitude": 52.50, "longitude": 13.32}},
        ],
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                discharge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "location_mismatch"


async def test_trio_requires_read_access_to_all_entries(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct, discharge = await _setup_trio_entries(hass)
    first_status = _entity_id(hass, "sensor", "chargeentry_status")
    first_image = _entity_id(hass, "image", "chargeentry_heatmap")
    assert first_status and first_image
    user = MockUser(name="restricted")
    user.mock_policy(
        {"entities": {"entity_ids": {first_status: True, first_image: True}}}
    )
    user.add_to_hass(hass)
    refresh = await hass.auth.async_create_refresh_token(user, client_id="test")
    token = hass.auth.async_create_access_token(refresh)
    client = await hass_ws_client(hass, access_token=token)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                discharge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"


async def test_trio_refuses_an_unknown_entry(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct, _discharge = await _setup_trio_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": [charge.entry_id, direct.entry_id, "does-not-exist"],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_found"


async def test_card_sun_position(hass: HomeAssistant, hass_ws_client) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/sun", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert message["success"], message
    result = message["result"]

    assert 0 <= result["azimuth"] < 360
    assert -90 <= result["elevation"] <= 90
    assert result["is_up"] == (result["elevation"] > 0)
    from datetime import datetime

    at = datetime.fromisoformat(result["at"])
    assert abs((dt_util.utcnow() - at).total_seconds()) < 10
    reported = datetime.fromisoformat(result["source_reported"])
    assert abs((dt_util.utcnow() - reported).total_seconds()) < 10
    azimuth, elevation = runtime.sun.at(dt_util.utcnow())
    assert result["azimuth"] == pytest.approx(azimuth, abs=1.0)
    assert result["elevation"] == pytest.approx(elevation, abs=1.0)


async def test_card_sun_refuses_unknown_entries(
    hass: HomeAssistant, hass_ws_client
) -> None:
    entry = await _setup_entry(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/sun",
            "entry_ids": [entry.entry_id, "does-not-exist"],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_found"
    await client.send_json(
        {"id": 2, "type": "spot_of_shade/sun", "entry_id": "does-not-exist"}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_found"


async def test_card_sun_omits_a_missing_source_report(
    hass: HomeAssistant, hass_ws_client
) -> None:
    entry = await _setup_entry(hass)
    hass.states.async_remove("sensor.pv")
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/sun", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert message["success"], message
    assert message["result"]["source_reported"] is None


async def test_card_sun_batch_shares_position_and_reports(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct, discharge = await _setup_trio_entries(hass)
    runtime = charge.runtime_data
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/sun",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                discharge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert message["success"], message
    result = message["result"]
    now = dt_util.utcnow()
    azimuth, elevation = runtime.sun.at(now)
    assert result["azimuth"] == pytest.approx(azimuth, abs=1.0)
    assert result["elevation"] == pytest.approx(elevation, abs=1.0)
    assert result["is_up"] == (result["elevation"] > 0)
    reported = result["source_reported"]
    assert isinstance(reported, list) and len(reported) == 3
    for item in reported:
        assert isinstance(item, str)
        at = datetime.fromisoformat(item)
        assert abs((dt_util.utcnow() - at).total_seconds()) < 10

    await client.send_json(
        {
            "id": 2,
            "type": "spot_of_shade/sun",
            "entry_ids": [charge.entry_id, charge.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "same_entry"

    await client.send_json({"id": 3, "type": "spot_of_shade/sun"})
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "invalid_format"


async def test_card_sun_batch_checks_every_entry(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct, discharge = await _setup_trio_entries(hass)
    first_status = _entity_id(hass, "sensor", "chargeentry_status")
    first_image = _entity_id(hass, "image", "chargeentry_heatmap")
    assert first_status and first_image
    user = MockUser(name="restricted-sun")
    user.mock_policy(
        {"entities": {"entity_ids": {first_status: True, first_image: True}}}
    )
    user.add_to_hass(hass)
    refresh = await hass.auth.async_create_refresh_token(user, client_id="test")
    token = hass.auth.async_create_access_token(refresh)
    client = await hass_ws_client(hass, access_token=token)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/sun",
            "entry_ids": [
                charge.entry_id,
                direct.entry_id,
                discharge.entry_id,
            ],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"


async def test_card_api_unknown_and_unloaded_entries(
    hass: HomeAssistant, hass_ws_client
) -> None:
    entry = await _setup_entry(hass)
    client = await hass_ws_client(hass)

    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": "does-not-exist"}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_found"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await client.send_json(
        {"id": 2, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "not_loaded"


async def test_card_api_allows_a_read_only_user(
    hass: HomeAssistant, hass_ws_client, hass_read_only_access_token
) -> None:
    entry = await _setup_entry(hass)
    client = await hass_ws_client(hass, access_token=hass_read_only_access_token)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert message["success"], message


async def test_card_api_refuses_missing_registry_entities(
    hass: HomeAssistant, hass_ws_client, monkeypatch
) -> None:
    from custom_components.spot_of_shade import ws

    entry = await _setup_entry(hass)
    monkeypatch.setattr(ws, "_entities", lambda hass_, entry_id: (None, None))
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"
    await client.send_json(
        {"id": 2, "type": "spot_of_shade/sun", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"


async def test_card_api_rejects_a_user_without_entity_read(
    hass: HomeAssistant, hass_ws_client
) -> None:
    entry = await _setup_entry(hass)
    user = MockUser(name="restricted")
    user.mock_policy(
        {"entities": {"entity_ids": {"sensor.ost_status": True}}}
    )
    user.add_to_hass(hass)
    refresh = await hass.auth.async_create_refresh_token(user, client_id="test")
    token = hass.auth.async_create_access_token(refresh)
    client = await hass_ws_client(hass, access_token=token)

    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"

    await client.send_json(
        {"id": 2, "type": "spot_of_shade/sun", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "unauthorized"


async def test_card_payload_size_for_a_one_degree_full_sky(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """The worst-case grid (65 160 cells) stays well below a megabyte."""
    import json

    data = dict(ENTRY_DATA)
    data[CONF_ELEVATION_MIN] = -90
    entry = await _setup_entry(hass, data)
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    message = await client.receive_json()
    assert message["success"], message
    result = message["result"]

    assert result["values"]["cells"] == 360 * 181
    assert len(json.dumps(result)) < 1_000_000


async def test_the_card_module_is_registered_with_the_frontend(
    hass: HomeAssistant,
) -> None:
    """The card module is registered as an extra frontend module."""
    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL

    from custom_components.spot_of_shade.http import CARD_URL

    await _setup_entry(hass)
    assert CARD_URL in hass.data[DATA_EXTRA_MODULE_URL].urls


async def test_the_card_resource_is_served_by_the_integration(
    hass: HomeAssistant, hass_client
) -> None:
    """Card module revalidates on its URL and a legacy query keeps working."""
    await _setup_entry(hass)
    client = await hass_client()
    response = await client.get("/spot_of_shade/spot-of-shade-card.js")
    assert response.status == 200
    assert response.content_type.startswith(
        ("text/javascript", "application/javascript")
    )
    assert b"SpotOfShadeCard" in await response.read()
    assert response.headers.get("Cache-Control") == "no-cache"
    etag = response.headers.get("ETag")
    assert etag
    revalidated = await client.get(
        "/spot_of_shade/spot-of-shade-card.js",
        headers={"If-None-Match": etag},
    )
    assert revalidated.status == 304
    legacy = await client.get(
        "/spot_of_shade/spot-of-shade-card.js?v=test",
        headers={"If-None-Match": etag},
    )
    assert legacy.status == 304


async def test_history_import_counts_unusable_and_limited_rows(
    hass: HomeAssistant, monkeypatch
) -> None:
    """Raw and hourly rows that are skipped end up in the right counters."""
    from custom_components.spot_of_shade import backfill, recorder

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    day = dt_util.utc_from_timestamp(1_782_000_000).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    async def mixed_raw(hass_, entity_id, start, end):
        return [
            {"state": "unavailable", "last_changed": day + timedelta(hours=10)},
            {"state": "400", "last_changed": start - timedelta(minutes=5)},
            {
                "state": "400",
                "last_changed": day + timedelta(hours=10),
                "attributes": {"unit_of_measurement": "MW"},
            },
            {"state": "50", "last_changed": day + timedelta(hours=10)},
            {"state": "500", "last_changed": day + timedelta(hours=11)},
            {"state": "0", "last_changed": day + timedelta(minutes=30)},
        ]

    async def mixed_statistics(hass_, statistic_id, start, end):
        return [
            {"start": "not-a-date", "max": 10},
            {
                "start": day.replace(hour=14),
                "end": day.replace(hour=15),
                "max": 500,
            },
            {"start": day.replace(hour=1), "end": day.replace(hour=2), "max": 100},
            {
                "start": day.replace(hour=15),
                "end": day.replace(hour=16),
                "max": 80,
            },
        ]

    async def unit(hass_, entity_id):
        return 1.0

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(backfill, "async_raw_states", mixed_raw)
    monkeypatch.setattr(backfill, "async_statistics", mixed_statistics)
    monkeypatch.setattr(backfill, "async_unit_factor", unit)

    result = await backfill.async_import_history(
        runtime,
        start=day,
        end=day + timedelta(days=1),
        include_lts=True,
        spread_hours=False,
    )

    assert result["counts"]["raw"] == {
        "usable": 3,
        "merged": 1,
        "outside": 1,
        "limit": 1,
        "unusable": 3,
    }
    assert result["counts"]["lts"] == {
        "values": 3,
        "hours_written": 1,
        "cells_written": 1,
        "filled_skipped": 0,
        "outside": 1,
        "limit": 1,
        "unusable": 1,
    }


async def test_csv_import_counts_limits_and_unusable_rows(
    hass: HomeAssistant,
) -> None:
    """Limit and outside verdicts reach both the positional and derived counters."""
    entry = await _setup_entry(hass, {**ENTRY_DATA, CONF_MAX_POWER: 100})
    runtime = entry.runtime_data
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "limits.csv"
    source.write_text(
        "180,30,500\n180,-89,50\n2026-06-21T10:00:00Z,500\n", encoding="utf-8"
    )

    await runtime.start_import_csv(source)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    record = runtime.data.stats.last_import
    assert record is not None
    assert record.to_dict()["counts"]["csv"] == {
        "rows_parsed": 3,
        "rows_derived": 1,
        "cells_written": 0,
        "spread_cells": 0,
        "outside": 1,
        "limit": 2,
        "unusable": 0,
    }


async def test_csv_import_counts_storage_overflow_as_unusable(
    hass: HomeAssistant,
) -> None:
    """Rows rejected by the storage limit are unusable without a max_power limit."""
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "overflow.csv"
    source.write_text(
        "180,30,5000000000\n2026-06-21T10:00:00Z,5000000000\n", encoding="utf-8"
    )

    await runtime.start_import_csv(source)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    record = runtime.data.stats.last_import
    assert record is not None
    assert record.to_dict()["counts"]["csv"] == {
        "rows_parsed": 2,
        "rows_derived": 1,
        "cells_written": 0,
        "spread_cells": 0,
        "outside": 0,
        "limit": 0,
        "unusable": 2,
    }


async def test_reset_clears_the_sampler_spacing_clock(
    hass: HomeAssistant, freezer
) -> None:
    """A real change right after a reset must not be consumed by the old spacing."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    freezer.tick(timedelta(seconds=9))
    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0

    # only 19 s after the pre-reset sample, but the fresh map must take it
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set("sensor.pv", "600", _power(600))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 600


async def test_csv_reset_first_refreshes_the_window_before_merging(
    hass: HomeAssistant, monkeypatch, tmp_path
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import backfill
    from custom_components.spot_of_shade.backfill import CsvBatch, CsvOp
    from custom_components.spot_of_shade.csvimport import Row

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 500, at=dt_util.utcnow())
    runtime.async_refresh_suggestion()
    assert runtime.window.crops is True

    started = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def next_batch(planner):
        calls["n"] += 1
        if calls["n"] == 1:
            return CsvBatch(
                ops=[
                    CsvOp(
                        row=Row(watt=500, azimuth=180, elevation=30),
                        until=None,
                        plan=None,
                    )
                ],
                exhausted=False,
            )
        started.set()
        release.wait(5)
        return CsvBatch(ops=[], exhausted=True)

    monkeypatch.setattr(backfill.CsvPlanner, "next_batch", next_batch)
    source = tmp_path / "reset-window.csv"
    source.write_text("180,30,500\n", encoding="utf-8")
    await runtime.start_import_csv(source, reset_first=True)
    try:
        await hass.async_add_executor_job(started.wait, 2)
        assert runtime.import_running
        assert runtime.window.crops is False
        assert runtime.window.columns is None
        assert runtime.window.rows is None
        assert runtime.suggestion is not None
        assert runtime.suggestion["kind"] == "unknown"
    finally:
        release.set()
        for _ in range(100):
            if not runtime.import_running:
                break
            await asyncio.sleep(0.01)
        await hass.async_block_till_done()


async def test_csv_spread_estimates_never_become_last_sample(
    hass: HomeAssistant, tmp_path
) -> None:
    from datetime import UTC, datetime

    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    start = datetime(2026, 6, 21, 11, 0, tzinfo=UTC)
    source = tmp_path / "spread-last-sample.csv"
    source.write_text(
        f'"{start.isoformat()}","50"\n'
        f'"{start.replace(minute=10).isoformat()}","200"\n',
        encoding="utf-8",
    )

    await runtime.start_import_csv(
        source, spread_gaps=True, fill_only=True
    )
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()

    # the second row is over the limit; the spread arc must not replace the
    # first real sample as last_sample
    assert runtime.data.heatmap.filled_cells > 1
    sample = runtime.data.stats.last_sample
    assert sample is not None
    assert sample.at == start
    assert sample.watt == 50


async def test_negative_measurement_is_zero_in_cell_and_last_sample(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "-100", _power(-100))
    await hass.async_block_till_done()

    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 0
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 0

    assert runtime.reset() is True
    assert runtime.add_measurement(170, 20, -75, at=dt_util.utcnow()) is True
    assert runtime.data.heatmap.reference == 0
    assert runtime.data.stats.last_sample is not None
    assert runtime.data.stats.last_sample.watt == 0


async def test_sensor_health_changes_update_status_and_issues_immediately(
    hass: HomeAssistant, freezer
) -> None:
    from homeassistant.helpers import issue_registry as ir

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    status_id = _entity_id(hass, "sensor", "testentry_status")
    assert status_id is not None
    registry = ir.async_get(hass)

    hass.states.async_set("sensor.pv", "unavailable", _power(0))
    await hass.async_block_till_done()
    status = hass.states.get(status_id)
    assert status is not None and status.state == "sensor_unavailable"

    hass.states.async_remove("sensor.pv")
    await hass.async_block_till_done()
    status = hass.states.get(status_id)
    assert status is not None and status.state == "sensor_missing"
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}")

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "120", _power(120))
    await hass.async_block_till_done()
    status = hass.states.get(status_id)
    assert status is not None and status.state == "recording"
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}") is None

    freezer.tick(timedelta(seconds=120))
    hass.states.async_set(
        "sensor.pv",
        "1.2",
        {"unit_of_measurement": "MW"},
    )
    await hass.async_block_till_done()
    assert registry.async_get_issue(
        DOMAIN, f"unsupported_unit_{entry.entry_id}"
    )


async def test_concurrent_exports_keep_the_newest_request_link(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import export

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    started = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def slow_csv(heatmap):
        calls["n"] += 1
        if calls["n"] == 1:
            started.set()
            release.wait(5)
        return b"azimuth,elevation,watt,count\n"

    monkeypatch.setattr(export, "csv_bytes", slow_csv)
    first = asyncio.create_task(runtime.async_export_csv())
    try:
        await hass.async_add_executor_job(started.wait, 2)
        second = asyncio.create_task(runtime.async_export_csv())
        await asyncio.sleep(0)
        release.set()
        (_name1, url1), (_name2, url2) = await asyncio.gather(first, second)
    finally:
        release.set()

    token1 = url1.split("token=", 1)[1]
    token2 = url2.split("token=", 1)[1]
    assert runtime.export_ticket(token2) is not None
    assert runtime.export_ticket(token1) is None


async def test_export_racing_unload_is_refused(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import export
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    started = threading.Event()
    release = threading.Event()

    def slow_csv(heatmap):
        started.set()
        release.wait(5)
        return b"azimuth,elevation,watt,count\n"

    monkeypatch.setattr(export, "csv_bytes", slow_csv)
    task = asyncio.create_task(runtime.async_export_csv())
    try:
        await hass.async_add_executor_job(started.wait, 2)
        assert await hass.config_entries.async_unload(entry.entry_id)
        release.set()
        with pytest.raises(BackfillError) as caught:
            await task
        assert caught.value.translation_key == "entry_not_loaded"
    finally:
        release.set()
        if not task.done():
            task.cancel()


async def test_unload_cancels_the_limit_warning_task_before_it_notifies(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    import asyncio

    from custom_components.spot_of_shade import messages
    from custom_components.spot_of_shade.const import CONF_MAX_POWER

    freezer.move_to(NOON)
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 100
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data
    note_id = f"spot_of_shade_{entry.entry_id}_limit"
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_title(hass_, key, **placeholders):
        started.set()
        await release.wait()
        return "Limit"

    async def slow_message(hass_, key, **placeholders):
        return "Above limit"

    monkeypatch.setattr(messages, "title", slow_title)
    monkeypatch.setattr(messages, "message", slow_message)

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set("sensor.pv", "200", _power(200))
    await asyncio.wait_for(started.wait(), 2)
    assert runtime.limit_warning.task is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert runtime.limit_warning.task is None
    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    notes = hass.data.get("persistent_notification", {})
    assert note_id not in notes


async def test_card_sun_batch_refuses_mismatched_locations(
    hass: HomeAssistant, hass_ws_client
) -> None:
    charge, direct = await _setup_duo_entries(
        hass,
        {CONF_LOCATION: {"latitude": 52.46, "longitude": 13.32}},
        {CONF_LOCATION: {"latitude": 52.50, "longitude": 13.32}},
    )
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/sun",
            "entry_ids": [charge.entry_id, direct.entry_id],
        }
    )
    message = await client.receive_json()
    assert not message["success"]
    assert message["error"]["code"] == "location_mismatch"


async def test_rendered_png_picture_is_frozen(hass: HomeAssistant) -> None:
    """A complete picture (frame, horizon, ticks, labels) as golden PNG bytes."""
    import base64

    from custom_components.spot_of_shade.const import LABELS_DEGREES
    from custom_components.spot_of_shade.heatmap import NO_VALUE, Grid, Heatmap
    from custom_components.spot_of_shade.image import _render

    grid = Grid(
        azimuth_min=350,
        azimuth_span=20,
        elevation_min=-5,
        elevation_max=10,
        cell_size=1,
    )
    heatmap = Heatmap(grid, [NO_VALUE] * grid.size, [0] * grid.size)
    for azimuth, elevation, watt, count in (
        (350, -5, 0, 1),
        (359, 0, 123, 2),
        (0, 0, 456, 7),
        (9, 3, 45, 1),
        (5, 10, 1000, 3),
    ):
        index = grid.cell(azimuth, elevation)
        assert index is not None
        heatmap.maxima[index] = watt
        heatmap.counts[index] = count

    payload = await hass.async_add_executor_job(
        _render, heatmap, 1, LABELS_DEGREES, "en", None
    )
    assert base64.b64encode(payload) == (
        b"iVBORw0KGgoAAAANSUhEUgAAABoAAAAiCAAAAABkCJbSAAAAVUlEQVR4nGOIwgkYyJZiQAX/"
        b"QQR2KYYhIcVNvoE9YADkAEn5EgY4G0jT2V+MuKUQ4ATuWMYjRUraICh14sQJEIFF6gQY45HC"
        b"aiDVpSAuxC6FAciTAgAoFdiL5+6dogAAAABJRU5ErkJggg=="
    )


async def test_card_payload_keys_are_frozen(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Top-level and nested WS payload keys of heatmap and sun are fixed."""
    entry = await _setup_entry(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    result = (await client.receive_json())["result"]
    assert set(result) == {
        "api_version",
        "entry_id",
        "title",
        "status_entity",
        "image_entity",
        "grid",
        "window",
        "values",
        "reference",
        "window_reference",
        "labels",
        "crop",
        "location",
        "timezone",
        "stats",
        "sun_paths",
    }
    assert set(result["grid"]) == {
        "azimuth_min",
        "azimuth_span",
        "elevation_min",
        "elevation_max",
        "cell_size",
        "columns",
        "rows",
    }
    assert set(result["window"]) == {
        "azimuth_min",
        "azimuth_max",
        "elevation_min",
        "elevation_max",
        "columns",
        "rows",
        "cropped",
        "column0",
        "row0",
    }
    assert set(result["values"]) == {
        "codec",
        "payload",
        "cells",
        "row_zero",
        "sentinel",
        "max_count",
    }
    assert set(result["stats"]) == {"filled_cells", "samples", "last_sample"}
    assert set(result["location"]) == {"latitude", "longitude"}
    assert set(result["sun_paths"]) == {"today", "june", "december"}

    await client.send_json(
        {"id": 2, "type": "spot_of_shade/sun", "entry_id": entry.entry_id}
    )
    sun = (await client.receive_json())["result"]
    assert set(sun) == {
        "azimuth",
        "elevation",
        "is_up",
        "at",
        "source_reported",
    }


OVERLAY_CHANNEL_KEYS = {
    "entry_id",
    "title",
    "status_entity",
    "image_entity",
    "labels",
    "values",
    "reference",
    "window_reference",
    "stats",
}
OVERLAY_TOP_KEYS = {
    "api_version",
    "grid",
    "window",
    "channels",
    "reference",
    "window_reference",
    "labels",
    "location",
    "timezone",
    "sun_paths",
}


async def test_duo_payload_keys_are_frozen(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """The two-service card reads a fixed top-level and channel shape."""
    await _setup_duo_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": ["chargeentry", "dischargeentry"],
        }
    )
    duo = (await client.receive_json())["result"]
    assert set(duo) == OVERLAY_TOP_KEYS
    assert all(set(channel) == OVERLAY_CHANNEL_KEYS for channel in duo["channels"])
    assert all(
        set(channel["stats"]) == {"filled_cells", "samples"}
        for channel in duo["channels"]
    )


async def test_trio_payload_keys_are_frozen(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """The three-service card reads the same frozen shape as duo."""
    await _setup_trio_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/trio",
            "entry_ids": ["chargeentry", "directentry", "dischargeentry"],
        }
    )
    trio = (await client.receive_json())["result"]
    assert set(trio) == OVERLAY_TOP_KEYS
    assert all(set(channel) == OVERLAY_CHANNEL_KEYS for channel in trio["channels"])
    assert all(
        set(channel["stats"]) == {"filled_cells", "samples"}
        for channel in trio["channels"]
    )


async def test_card_payload_values_pin_no_value_zero_and_counts(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Values, not only keys: no data stays -1; a measured 0 W stays a value."""
    from custom_components.spot_of_shade.codec import decode

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    client = await hass_ws_client(hass)

    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    empty = (await client.receive_json())["result"]
    assert empty["reference"] == -1
    assert empty["window_reference"] == -1
    assert empty["stats"] == {
        "filled_cells": 0,
        "samples": 0,
        "last_sample": None,
    }
    maxima, counts = decode(empty["values"]["payload"], grid.size)
    assert set(maxima) == {-1}
    assert set(counts) == {0}

    zero_index = grid.cell(180, 30)
    positive_index = grid.cell(120, 20)
    assert zero_index is not None and positive_index is not None
    at = dt_util.utcnow()
    assert runtime.data.add_sample(180, 30, 0, at=at, schedule_save=False)
    assert runtime.data.add_sample(120, 20, 500, at=at, schedule_save=False)

    await client.send_json(
        {"id": 2, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    filled = (await client.receive_json())["result"]
    assert filled["reference"] == 500
    assert filled["window_reference"] == 500
    maxima, counts = decode(filled["values"]["payload"], grid.size)
    assert maxima[zero_index] == 0
    assert counts[zero_index] == 1
    assert maxima[positive_index] == 500
    assert counts[positive_index] == 1
    untouched = grid.cell(0, 30)
    assert untouched is not None
    assert maxima[untouched] == -1
    assert counts[untouched] == 0
    assert filled["stats"]["filled_cells"] == 2
    assert filled["stats"]["samples"] == 2
    assert isinstance(filled["stats"]["last_sample"], str)


async def test_empty_overlay_channels_keep_no_value_references(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Duo channels carry their own -1 references when neither entry has data."""
    from custom_components.spot_of_shade.codec import decode

    first, second = await _setup_duo_entries(hass)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "spot_of_shade/duo",
            "entry_ids": [first.entry_id, second.entry_id],
        }
    )
    result = (await client.receive_json())["result"]
    assert result["reference"] == -1
    assert result["window_reference"] == -1
    cells = result["grid"]["columns"] * result["grid"]["rows"]
    for channel in result["channels"]:
        assert channel["reference"] == -1
        assert channel["window_reference"] == -1
        maxima, counts = decode(channel["values"]["payload"], cells)
        assert set(maxima) == {-1}
        assert set(counts) == {0}
        assert channel["stats"] == {"filled_cells": 0, "samples": 0}


async def test_card_payload_keeps_its_snapshot(
    hass: HomeAssistant, hass_ws_client, monkeypatch
) -> None:
    """A live sample during the worker encoding stays out of the response."""
    import threading

    from custom_components.spot_of_shade import ws
    from custom_components.spot_of_shade.codec import decode

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    runtime.add_measurement(180, 30, 111, at=dt_util.utcnow())
    started = threading.Event()
    release = threading.Event()
    real_values = ws._card_values

    def blocking_values(*args):
        started.set()
        assert release.wait(5)
        return real_values(*args)

    monkeypatch.setattr(ws, "_card_values", blocking_values)
    client = await hass_ws_client(hass)
    await client.send_json(
        {"id": 1, "type": "spot_of_shade/heatmap", "entry_id": entry.entry_id}
    )
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        runtime.add_measurement(180, 30, 999, at=dt_util.utcnow())
    finally:
        release.set()
    result = (await client.receive_json())["result"]
    maxima, counts = decode(result["values"]["payload"], runtime.data.grid.size)
    index = runtime.data.grid.cell(180, 30)
    assert index is not None
    assert maxima[index] == 111
    assert counts[index] == 1
    assert result["reference"] == 111
    assert result["window_reference"] == 111


async def test_version_and_pixel_version_transitions(hass: HomeAssistant) -> None:
    """Pin the two independent counters and what each of them reacts to."""
    from dataclasses import replace

    from custom_components.spot_of_shade.heatmap import MAX_COUNT
    from custom_components.spot_of_shade.stats import CsvCounts, ImportRecord

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    assert (data.version, data.pixel_version) == (0, 0)

    # rejected measurements change nothing
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 95, 500) is False
    assert (data.version, data.pixel_version) == before

    # first value in a cell raises the maximum: both counters move
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 30, 500) is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1

    # same or lower value: the count changes, the picture does not
    for watt in (500, 300):
        before = (data.version, data.pixel_version)
        assert runtime.add_measurement(180, 30, watt) is True
        assert data.version == before[0] + 1
        assert data.pixel_version == before[1]

    # a higher maximum changes the picture again
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 30, 700) is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1

    # a saturated count still accepts and counts the sample logically
    index = data.grid.cell(180, 30)
    assert index is not None
    data.heatmap.counts[index] = MAX_COUNT
    before = (data.version, data.pixel_version)
    assert runtime.add_measurement(180, 30, 700) is True
    assert data.heatmap.counts[index] == MAX_COUNT
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1]

    # regridding once moves both counters; the same grid is a no-op
    coarser = replace(data.grid, cell_size=2)
    before = (data.version, data.pixel_version)
    assert data.regrid(coarser) is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1
    before = (data.version, data.pixel_version)
    assert data.regrid(coarser) is False
    assert (data.version, data.pixel_version) == before

    # one finished import forces one pixel refresh even without a new maximum
    before = (data.version, data.pixel_version)
    data.record_import(
        ImportRecord(
            kind="csv", duration=1.0, finished="", csv=CsvCounts(rows_parsed=1)
        )
    )
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1

    # an analysis record alone does not rotate the image
    before = (data.version, data.pixel_version)
    data.record_analysis({"sample_count": 1})
    assert (data.version, data.pixel_version) == before

    # reset moves both once; an already empty reset is a no-op
    before = (data.version, data.pixel_version)
    assert runtime.reset() is True
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1
    before = (data.version, data.pixel_version)
    assert runtime.reset() is False
    assert (data.version, data.pixel_version) == before


async def test_import_version_transitions(hass: HomeAssistant) -> None:
    """A successful import bumps the picture once; failed and cancelled do not."""
    import asyncio
    import threading

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    runtime.add_measurement(180, 30, 800, at=dt_util.utcnow())
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)

    lower = directory / "lower-values.csv"
    lower.write_text("180,30,100\n180,30,50\n", encoding="utf-8")
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(lower)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    assert data.heatmap.reference == 800
    assert data.stats.last_import is not None
    assert data.pixel_version == before[1] + 1
    assert data.version == before[0] + 3

    broken = directory / "header-only.csv"
    broken.write_text("azimuth,elevation,watt\n", encoding="utf-8")
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(broken, reset_first=True)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert (data.version, data.pixel_version) == before

    started = threading.Event()
    release = threading.Event()
    original = runtime.sun.at

    def gated(when):
        started.set()
        release.wait(5)
        return original(when)

    runtime.sun.at = gated  # type: ignore[method-assign]
    timed = directory / "cancelled.csv"
    timed.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(timed)
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.005)
    assert started.is_set()
    try:
        await asyncio.wait_for(runtime.imports.async_cancel(), timeout=2)
    finally:
        release.set()
        await asyncio.sleep(0.05)
    assert runtime.progress == {"phase": "cancelled"}
    assert (data.version, data.pixel_version) == before


async def test_live_sample_during_blocked_import_is_not_raised_by_estimate(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A live measurement in an initially empty cell stays protected."""
    import asyncio
    import threading

    from custom_components.spot_of_shade import backfill

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    started = threading.Event()
    release = threading.Event()
    real_planner = backfill.CsvPlanner

    class GatedPlanner(real_planner):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, max_rows=1, **kwargs)
            self.calls = 0

        def next_batch(self):
            self.calls += 1
            if self.calls == 2:
                started.set()
                assert release.wait(5)
            return super().next_batch()

    monkeypatch.setattr(backfill, "CsvPlanner", GatedPlanner)
    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "spread-live.csv"
    first = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    second = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    third = datetime(2026, 6, 21, 12, 0, tzinfo=dt_util.UTC)
    source.write_text(
        "\n".join(
            f"{moment.isoformat()},500"
            for moment in (first, second, third)
        )
        + "\n",
        encoding="utf-8",
    )
    await runtime.start_import_csv(source, spread_gaps=True)
    try:
        for _ in range(500):
            if started.is_set():
                break
            await asyncio.sleep(0.005)
        assert started.is_set()
        mid = second + (third - second) / 2
        azimuth, elevation = runtime.sun.at(mid)
        live_cell = grid.cell(azimuth, elevation)
        assert live_cell is not None
        assert runtime.add_measurement(azimuth, elevation, 300, at=mid)
    finally:
        release.set()
    for _ in range(500):
        if not runtime.import_running:
            break
        await asyncio.sleep(0.005)
    await hass.async_block_till_done()
    assert runtime.imports.progress is None
    assert runtime.data.heatmap.maxima[live_cell] == 300
    assert runtime.data.heatmap.counts[live_cell] == 1

    # the rest of the blocked batch's arc was still merged
    arc_moment = second + (third - second) / 4
    arc_azimuth, arc_elevation = runtime.sun.at(arc_moment)
    arc_cell = grid.cell(arc_azimuth, arc_elevation)
    assert arc_cell is not None and arc_cell != live_cell
    assert runtime.data.heatmap.maxima[arc_cell] == 500


async def test_reset_first_lets_spread_fill_cells_filled_before(
    hass: HomeAssistant,
) -> None:
    """Old filled cells must not block estimates after reset_first cleared them."""
    import asyncio

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    grid = runtime.data.grid
    first = datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC)
    second = datetime(2026, 6, 21, 11, 0, tzinfo=dt_util.UTC)
    mid = first + (second - first) / 2
    mid_azimuth, mid_elevation = runtime.sun.at(mid)
    old_cell = grid.cell(mid_azimuth, mid_elevation)
    assert old_cell is not None
    runtime.add_measurement(mid_azimuth, mid_elevation, 900, at=mid)
    assert runtime.data.heatmap.maxima[old_cell] == 900

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "reset-spread.csv"
    source.write_text(
        f"{first.isoformat()},420\n{second.isoformat()},420\n",
        encoding="utf-8",
    )
    await runtime.start_import_csv(source, reset_first=True, spread_gaps=True)
    for _ in range(500):
        if not runtime.import_running:
            break
        await asyncio.sleep(0.005)
    await hass.async_block_till_done()
    assert runtime.data.heatmap.maxima[old_cell] == 420


async def test_partially_merged_failed_import_keeps_sample_bumps_only(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    path = Path(hass.config.path("spot_of_shade", "imports", "partial-failed.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("180,30,100\n190,20,200\n200,10,300\n", encoding="utf-8")

    original = runtime.add_measurement
    seen = {"count": 0}

    def flaky(*args, **kwargs):
        seen["count"] += 1
        if seen["count"] > 1:
            raise RuntimeError("sensor exploded")
        return original(*args, **kwargs)

    runtime.add_measurement = flaky  # type: ignore[method-assign]
    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(path)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break

    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert data.heatmap.filled_cells == 1
    assert data.heatmap.reference == 100
    assert data.stats.last_import is None
    assert data.stats.samples == 1
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1


async def test_partially_merged_cancelled_import_keeps_sample_bumps_only(
    hass: HomeAssistant, monkeypatch
) -> None:
    import asyncio
    import threading

    from custom_components.spot_of_shade import backfill

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    data = runtime.data
    started = threading.Event()
    release = threading.Event()
    real_planner = backfill.CsvPlanner

    class GatedPlanner(real_planner):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, max_rows=1, **kwargs)
            self.calls = 0

        def next_batch(self):
            self.calls += 1
            if self.calls == 2:
                started.set()
                assert release.wait(5)
            return super().next_batch()

    monkeypatch.setattr(backfill, "CsvPlanner", GatedPlanner)
    path = Path(hass.config.path("spot_of_shade", "imports", "partial-cancelled.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("180,30,100\n190,20,200\n200,10,300\n", encoding="utf-8")

    before = (data.version, data.pixel_version)
    await runtime.start_import_csv(path)
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.005)
    assert started.is_set()
    try:
        await asyncio.wait_for(runtime.imports.async_cancel(), timeout=2)
    finally:
        release.set()
        await asyncio.sleep(0.05)

    assert runtime.progress == {"phase": "cancelled"}
    assert data.heatmap.filled_cells == 1
    assert data.heatmap.reference == 100
    assert data.stats.last_import is None
    assert data.stats.samples == 1
    assert data.version == before[0] + 1
    assert data.pixel_version == before[1] + 1
