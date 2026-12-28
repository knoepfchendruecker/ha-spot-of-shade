"""Downloads, import units, status and import option flows."""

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
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)
from support import (
    ENTRY_DATA,
    NOON,
    BlockingGate,
    _entity_id,
    _setup_entry,
)

from custom_components.spot_of_shade.const import (
    CONF_CELL_SIZE,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_STALE_AFTER,
    DOMAIN,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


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


async def test_removing_the_entry_removes_its_storage(
    hass: HomeAssistant,
) -> None:
    entry = await _setup_entry(hass)
    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text("{}", encoding="utf-8")
    assert store_file.exists()

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not store_file.exists()


async def test_wrongly_typed_storage_is_ignored(hass: HomeAssistant) -> None:
    import json

    store_file = Path(hass.config.path(".storage", "spot_of_shade.testentry"))
    store_file.parent.mkdir(parents=True, exist_ok=True)
    try:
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
    finally:
        store_file.unlink(missing_ok=True)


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

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    path = Path(hass.config.path("spot_of_shade", "imports", "twice.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )

    gate = BlockingGate()
    original = Path.exists

    def gated(self):
        if self == path:
            gate.hold()
            return True
        return original(self)

    monkeypatch.setattr(Path, "exists", gated)
    first = asyncio.create_task(runtime.start_import_csv(path))
    await asyncio.sleep(0)  # the first caller is now waiting for the stat
    second = asyncio.create_task(runtime.start_import_csv(path))
    await asyncio.sleep(0)
    gate.release()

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

    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    path = Path(hass.config.path("spot_of_shade", "imports", "cancelled.csv"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{datetime(2026, 6, 21, 10, 0, tzinfo=dt_util.UTC).isoformat()},420\n",
        encoding="utf-8",
    )

    gate = BlockingGate()
    original = Path.exists

    def gated(self):
        if self == path:
            gate.hold()
            return True
        return original(self)

    monkeypatch.setattr(Path, "exists", gated)
    starting = asyncio.create_task(runtime.start_import_csv(path))
    await asyncio.sleep(0)
    await runtime.imports.async_cancel()
    gate.release()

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


async def test_status_is_importing_from_the_start_of_a_history_import(
    hass: HomeAssistant, freezer, monkeypatch
) -> None:
    """The status must not wait for the first progress report."""
    import asyncio

    from custom_components.spot_of_shade import backfill, recorder

    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert sensor_id is not None
    gate = asyncio.Event()
    release = asyncio.Event()

    async def raw_waiting(hass_, sensor, start, end):
        gate.set()
        await release.wait()
        return []

    async def unit(hass_, entity_id):
        return 1.0

    def validate(hass_, start, end):
        now = dt_util.utcnow()
        return now - timedelta(days=1), now

    monkeypatch.setattr(recorder, "recorder_available", lambda hass_: True)
    monkeypatch.setattr(recorder, "validate_import_window", validate)
    monkeypatch.setattr(recorder, "async_unit_factor", unit)
    monkeypatch.setattr(backfill, "async_raw_states", raw_waiting)
    monkeypatch.setattr(
        backfill,
        "async_statistics",
        lambda *args, **kwargs: asyncio.sleep(0, result=[]),
    )
    await runtime.start_import_history(dt_util.utcnow() - timedelta(hours=1))
    await gate.wait()
    assert runtime.import_running is True
    assert runtime.progress is not None
    assert hass.states.get(sensor_id).state == "importing"
    release.set()
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()
    assert runtime.progress is None
    assert hass.states.get(sensor_id).state == "empty"
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_status_leaves_importing_after_success_and_failure(
    hass: HomeAssistant, freezer
) -> None:
    """After the import task ends the status reflects the stored data again."""
    freezer.move_to(NOON)
    entry = await _setup_entry(hass)
    runtime = entry.runtime_data
    sensor_id = _entity_id(hass, "sensor", "testentry_status")
    assert sensor_id is not None

    directory = Path(hass.config.path("spot_of_shade", "imports"))
    directory.mkdir(parents=True, exist_ok=True)
    good = directory / "good.csv"
    good.write_text("180,30,100\n", encoding="utf-8")
    await runtime.start_import_csv(good)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()
    assert runtime.progress is None
    assert hass.states.get(sensor_id).state == "recording"

    empty = directory / "empty.csv"
    empty.write_text("", encoding="utf-8")
    await runtime.start_import_csv(empty)
    for _ in range(100):
        await hass.async_block_till_done()
        if not runtime.import_running:
            break
    await hass.async_block_till_done()
    assert runtime.progress is not None
    assert runtime.progress["phase"] == "failed"
    assert hass.states.get(sensor_id).state == "recording"
