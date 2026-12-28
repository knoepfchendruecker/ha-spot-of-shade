"""Shared helpers for Home Assistant harness tests."""

from __future__ import annotations

import threading
from collections.abc import Callable
from functools import wraps
from typing import Any

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.spot_of_shade.const import (
    CONF_AZIMUTH_MAX,
    CONF_AZIMUTH_MIN,
    CONF_CELL_SIZE,
    CONF_ELEVATION_MIN,
    CONF_IMAGE_SCALE,
    CONF_LOCATION,
    CONF_MAX_POWER,
    CONF_NAME,
    CONF_POWER_SENSOR,
    DOMAIN,
)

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


class BlockingGate:
    """Hold a worker at a chosen point and release it from the test."""

    def __init__(self, timeout: float = 5.0) -> None:
        self.timeout = timeout
        self._started = threading.Event()
        self._released = threading.Event()

    def hold(self, timeout: float | None = None) -> None:
        """Mark the worker as entered, then wait until the test releases it."""
        self._started.set()
        limit = self.timeout if timeout is None else timeout
        assert self._released.wait(limit), "blocking gate was not released"

    def wrap(self, function: Callable[..., Any]) -> Callable[..., Any]:
        """Return a callable that holds the gate before running ``function``."""

        @wraps(function)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            self.hold()
            return function(*args, **kwargs)

        return wrapped

    async def wait_started(
        self, hass: HomeAssistant, timeout: float | None = None
    ) -> None:
        """Wait off the event loop until the worker reaches the gate."""
        limit = self.timeout if timeout is None else timeout
        assert await hass.async_add_executor_job(self._started.wait, limit), (
            "worker did not reach the blocking gate"
        )

    def release(self) -> None:
        self._released.set()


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


async def _fake_unit(hass, entity_id) -> float:
    return 1.0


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
