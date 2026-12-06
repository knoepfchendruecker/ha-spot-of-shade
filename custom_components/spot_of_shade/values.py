"""Reading numeric power values out of Home Assistant states."""

from __future__ import annotations

import logging
import math
from datetime import datetime
from typing import Any

from homeassistant.const import UnitOfPower
from homeassistant.core import State
from homeassistant.util import dt as dt_util

from .const import ACCEPTED_POWER_UNITS

_LOGGER = logging.getLogger(__name__)

_UNIT_FACTORS: dict[str, float] = {
    UnitOfPower.WATT: 1.0,
    "W": 1.0,
    "watt": 1.0,
    UnitOfPower.KILO_WATT: 1000.0,
    "kW": 1000.0,
    "kilowatt": 1000.0,
}

#: units already reported, so a sensor stuck on an unsupported unit logs once
_REPORTED_UNITS: set[str] = set()


def unit_is_supported(unit: str | None) -> bool:
    """True for units Spot of Shade converts on its own."""
    return unit is None or unit in ACCEPTED_POWER_UNITS or unit in _UNIT_FACTORS


def unit_factor(unit: str | None) -> float | None:
    """Factor that turns a sensor value into watts, None for an unknown unit.

    Refusing here as well keeps the primitive from reintroducing the old defect
    at the next call site that forgets `unit_is_supported`.
    """
    if unit is None:
        return 1.0
    return _UNIT_FACTORS.get(unit)


def power_to_watts(state: State | None) -> float | None:
    """Return the state as watts, None if it is not a usable number or unit.

    An unsupported unit is refused instead of assumed to be watts: a sensor that
    switches to MW would otherwise store 1.2 MW as 1.2 W, and maxima never decay,
    so the mistake would stay in the picture forever.
    """
    if state is None:
        return None
    unit: str | None = state.attributes.get("unit_of_measurement")
    if not unit_is_supported(unit):
        if unit is not None and unit not in _REPORTED_UNITS:
            _REPORTED_UNITS.add(unit)
            _LOGGER.warning(
                "Ignoring %s: %r is not a power unit Spot of Shade can convert",
                state.entity_id,
                unit,
            )
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    factor = unit_factor(unit)
    if factor is None:
        return None
    return value * factor


def state_timestamp(state: State | Any) -> datetime | None:
    """Timestamp of a recorded state, tolerant to plain dictionaries."""
    for attribute in ("last_changed", "last_updated", "timestamp"):
        value = getattr(state, attribute, None)
        if value is None and isinstance(state, dict):
            value = state.get(attribute)
        if isinstance(value, datetime):
            return dt_util.as_utc(value)
        if isinstance(value, (int, float)):
            return dt_util.utc_from_timestamp(value)
        if isinstance(value, str):
            parsed = dt_util.parse_datetime(value)
            if parsed is not None:
                return dt_util.as_utc(parsed)
    return None


def state_value(state: State | Any) -> str:
    if isinstance(state, dict):
        return str(state.get("state", ""))
    return str(getattr(state, "state", ""))
