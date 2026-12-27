"""Config flow, wizard and options dialogs."""

from __future__ import annotations

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)


from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from support import (
    ENTRY_DATA,
    _power,
    _preselected_cell_size,
    _selector_default,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_CONFIRM,
    CONF_CROP,
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_SPREAD_GAPS,
    CONF_SPREAD_HOURS,
    CONF_STALE_AFTER,
    DOMAIN,
)
from custom_components.spot_of_shade.stats import ImportRecord

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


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
