"""Integration tests against the Home Assistant test harness.

Run with the harness installed (see README):

    .venv-ha/bin/python -m pytest tests/test_integration.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import timedelta  # noqa: E402

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
)

from custom_components.wattmap.const import (  # noqa: E402
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_BIN_SIZE,
    CONF_CONFIRM,
    CONF_ELEVATION_MIN,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_SAMPLE_INTERVAL,
    CONF_SCALE,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]

ENTRY_DATA = {
    CONF_NAME: "Ost",
    CONF_POWER_SENSOR: "sensor.pv",
    CONF_MAX_POWER: 0,
    CONF_AZIMUTH_MIN: 0,
    CONF_AZIMUTH_MAX: 360,
    CONF_ELEVATION_MIN: -5,
    CONF_BIN_SIZE: 1,
    CONF_SCALE: 1,
    CONF_SAMPLE_INTERVAL: 60,
}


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
    assert status.state == "0"
    assert status.attributes["cells"] == 34_560


async def test_sampling_records_maximum(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    hass.states.async_set("sensor.pv", "420", _power(420))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 420

    hass.states.async_set("sensor.pv", "260", _power(260))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1
    assert runtime.data.heatmap.reference == 420  # maximum wins
    assert runtime.data.heatmap.sample_count == 2

    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert hass.states.get(sensor_id).state == "1"


async def test_max_power_discards_outliers(hass: HomeAssistant) -> None:
    data = dict(ENTRY_DATA)
    data[CONF_MAX_POWER] = 300
    entry = await _setup_entry(hass, data)
    runtime = entry.runtime_data

    hass.states.async_set("sensor.pv", "900", _power(900))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 0

    hass.states.async_set("sensor.pv", "250", _power(250))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1


async def test_kilowatt_sensor_is_converted(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "1.2", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done()
    assert runtime.data.heatmap.reference == 1200


async def test_image_renders_png(hass: HomeAssistant) -> None:
    from custom_components.wattmap.image import _render

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "800", _power(800))
    await hass.async_block_till_done()

    payload = await hass.async_add_executor_job(_render, runtime.data.heatmap, 1)
    assert payload.startswith(b"\x89PNG\r\n\x1a\n")
    assert b"IHDR" in payload

    scaled = await hass.async_add_executor_job(_render, runtime.data.heatmap, 3)
    assert scaled != payload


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

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "bounds"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_AZIMUTH_MIN: 0,
            CONF_AZIMUTH_MAX: 360,
            CONF_ELEVATION_MIN: -5,
        },
    )
    assert result["step_id"] == "resolution"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_BIN_SIZE: "2",
            CONF_SCALE: "1",
            CONF_SAMPLE_INTERVAL: 60,
        },
    )
    assert result["step_id"] == "history"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_now": False}
    )
    assert result["type"] == "create_entry"
    assert result["title"] == "Ost"
    assert result["data"][CONF_BIN_SIZE] == 2
    assert result["data"][CONF_POWER_SENSOR] == "sensor.pv"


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


async def test_options_menu(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "menu"
    assert set(result["menu_options"]) == {
        "import_history",
        "import_csv",
        "export_csv",
        "reset",
    }


async def test_csv_import_and_export(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data

    import_dir = Path(hass.config.path("wattmap", "imports"))
    import_dir.mkdir(parents=True, exist_ok=True)
    source = import_dir / "test.csv"
    source.write_text(
        "azimuth,elevation,watt\n180,30,120\n180,30,90\n190,20,300\n",
        encoding="utf-8",
    )

    runtime.start_import_csv(source)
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

    target = await runtime.async_export_csv()
    exported = Path(target)
    assert exported.exists()
    lines = exported.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "azimuth,elevation,watt,count"
    assert len(lines) == 3


async def test_reset_clears_data(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "500", _power(500))
    await hass.async_block_till_done()
    assert runtime.data.heatmap.filled_cells == 1

    assert runtime.reset() is True
    assert runtime.data.heatmap.filled_cells == 0
    assert runtime.data.heatmap.reference == -1


async def test_regrid_on_configuration_change(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "700", _power(700))
    await hass.async_block_till_done()
    await runtime.data.async_save()

    new_data = dict(ENTRY_DATA)
    new_data[CONF_BIN_SIZE] = 3
    hass.config_entries.async_update_entry(entry, data=new_data)
    await hass.async_block_till_done()

    for _ in range(50):
        current = entry.runtime_data
        if current is not None and current.data.heatmap.grid.bin_size == 3:
            break
        await hass.async_block_till_done()

    runtime = entry.runtime_data
    assert entry.state is ConfigEntryState.LOADED
    assert runtime.data.heatmap.grid.bin_size == 3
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
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}")

    hass.states.async_set("sensor.pv", "100", _power(100))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"sensor_missing_{entry.entry_id}") is None


async def test_repair_issue_when_sensor_is_silent(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "200", _power(200))
    await hass.async_block_till_done()

    runtime.data.stats["last_sample"] = {
        "at": (dt_util.utcnow() - timedelta(hours=48)).isoformat(),
        "azimuth": 180,
        "elevation": 20,
        "watt": 200,
    }
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()

    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, f"sensor_stale_{entry.entry_id}")


async def test_options_reset_and_export(hass: HomeAssistant) -> None:
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    hass.states.async_set("sensor.pv", "650", _power(650))
    await hass.async_block_till_done()

    export = await hass.config_entries.options.async_init(entry.entry_id)
    assert export["type"] == "menu"
    exported = await hass.config_entries.options.async_configure(
        export["flow_id"], {"next_step_id": "export_csv"}
    )
    assert exported["type"] == "abort"
    assert exported["reason"] == "csv_exported"

    reset = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        reset["flow_id"], {"next_step_id": "reset"}
    )
    assert form["type"] == "form"
    done = await hass.config_entries.options.async_configure(
        form["flow_id"], {CONF_CONFIRM: True}  # type: ignore[dict-item]
    )
    assert done["type"] == "abort"
    assert done["reason"] == "data_reset"
    assert runtime.data.heatmap.filled_cells == 0


async def test_service_rejects_unknown_entry(hass: HomeAssistant) -> None:
    from homeassistant.exceptions import ServiceValidationError

    await _setup_entry(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "import_history",
            {"entry_id": "does-not-exist"},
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
    import struct

    await _setup_entry(hass)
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
    width, height = struct.unpack(">II", payload[16:24])
    assert (width, height) == (360, 96)
