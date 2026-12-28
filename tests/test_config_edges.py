"""Config and options edge cases, fallbacks and pending imports."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)


from homeassistant.core import HomeAssistant
from support import (
    ENTRY_DATA,
    _entity_id,
    _selector_default,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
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
    CONF_LABELS,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_PEAK_FLOOR,
    CONF_POWER_SENSOR,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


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


async def test_options_export_aborts_and_service_translates_on_unload(
    hass: HomeAssistant, monkeypatch
) -> None:
    """The export paths must not crash or show a missing translation key."""
    from types import SimpleNamespace

    from homeassistant.exceptions import ServiceValidationError

    from custom_components.spot_of_shade.config_flow import SpotOfShadeOptionsFlow
    from custom_components.spot_of_shade.const import SERVICE_EXPORT_CSV
    from custom_components.spot_of_shade.errors import BackfillError

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    fake = SimpleNamespace(
        hass=hass,
        config_entry=entry,
        _loaded_runtime=runtime,
        _runtime=runtime,
    )
    fake.async_abort = lambda **kwargs: {"type": "abort", **kwargs}
    fake.async_show_form = lambda **kwargs: {"type": "form", **kwargs}

    async def gone(*args, **kwargs):
        raise BackfillError("entry_not_loaded", entry_id=entry.entry_id)

    monkeypatch.setattr(runtime, "async_export_csv", gone)
    csv_result = await SpotOfShadeOptionsFlow.async_step_export_csv(fake)
    assert csv_result["type"] == "abort"
    assert csv_result["reason"] == "entry_not_loaded"

    monkeypatch.setattr(runtime, "async_export_horizon", gone)
    horizon_result = await SpotOfShadeOptionsFlow.async_step_export_horizon(
        fake, {"band_share": 25, "peak_floor": 10}
    )
    assert horizon_result["type"] == "abort"
    assert horizon_result["reason"] == "entry_not_loaded"

    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(
            "spot_of_shade",
            SERVICE_EXPORT_CSV,
            {"entry_id": entry.entry_id},
            blocking=True,
        )
    assert caught.value.translation_key == "entry_not_loaded"


async def test_reconfigure_does_not_overwrite_a_parallel_options_change(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Ost", CONF_POWER_SENSOR: "sensor.pv", CONF_MAX_POWER: 0},
    )
    assert result["step_id"] == "reconfigure_location"

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "image"}
    )
    changed = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {CONF_LABELS: "bearings", CONF_CROP: "auto"},
    )
    assert changed["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.data[CONF_LABELS] == "bearings"

    reconfigure = next(iter(hass.config_entries.flow.async_progress()))
    assert reconfigure["step_id"] == "reconfigure_location"
    result = await hass.config_entries.flow.async_configure(
        reconfigure["flow_id"], {}
    )
    assert result["step_id"] == "reconfigure_bounds"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_AZIMUTH_MIN: 0, CONF_AZIMUTH_MAX: 360, CONF_ELEVATION_MIN: -5},
    )
    assert result["step_id"] == "reconfigure_resolution"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CELL_SIZE: "1"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_LABELS] == "bearings"


async def test_cancelled_csv_copy_removes_the_file_after_the_worker_returns(
    hass: HomeAssistant, tmp_path, monkeypatch
) -> None:
    """Cancelling while the executor copies must not leak the temp file."""
    from custom_components.spot_of_shade import config_flow

    entry = await _setup_entry(hass)
    leaf = tmp_path / "copy-finished.csv"
    started = threading.Event()
    release = threading.Event()

    def slow_copy(hass_, upload_id):
        started.set()
        assert release.wait(5)
        leaf.write_text("180,30,100\n", encoding="utf-8")
        return leaf

    monkeypatch.setattr(config_flow, "store_uploaded_file", slow_copy)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "import_csv"}
    )
    task = asyncio.create_task(
        hass.config_entries.options.async_configure(
            form["flow_id"],
            {"file": "00000000-0000-0000-0000-000000000009"},
        )
    )
    try:
        assert await hass.async_add_executor_job(started.wait, 5)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        for _ in range(50):
            await hass.async_block_till_done()
            if not leaf.exists():
                break
        assert not leaf.exists()
    finally:
        release.set()
        if not task.done():
            task.cancel()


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
