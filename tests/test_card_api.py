"""Lovelace card WebSocket API, overlays, sun batches and access checks."""

from __future__ import annotations

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockUser,
)
from support import (
    ENTRY_DATA,
    _entity_id,
    _setup_duo_entries,
    _setup_entry,
    _setup_trio_entries,
)

from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_ELEVATION_MIN,
    CONF_LOCATION,
)

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load our custom component."""
    yield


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


async def test_card_payload_cache_follows_title_and_time_zone(
    hass: HomeAssistant, hass_ws_client
) -> None:
    """Metadata that is in the payload must also invalidate the cache."""
    entry = await _setup_entry(hass)
    client = await hass_ws_client(hass)

    async def call(message_id: int) -> dict:
        await client.send_json(
            {
                "id": message_id,
                "type": "spot_of_shade/heatmap",
                "entry_id": entry.entry_id,
            }
        )
        message = await client.receive_json()
        assert message["success"], message
        return message["result"]

    first = await call(1)
    assert first["title"] == "Ost"
    old_zone = hass.config.time_zone
    new_zone = "Pacific/Auckland" if old_zone != "Pacific/Auckland" else "UTC"
    try:
        hass.config_entries.async_update_entry(entry, title="Neu")
        hass.config.time_zone = new_zone
        await hass.async_block_till_done()
        second = await call(2)
        assert second["title"] == "Neu"
        assert second["timezone"] == new_zone
        cached = await call(3)
        assert cached["title"] == "Neu"
        assert cached["timezone"] == new_zone
    finally:
        hass.config.time_zone = old_zone
        await hass.async_block_till_done()
