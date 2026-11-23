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


def unit_is_supported(unit: str | None) -> bool:
    """True for units WattMap converts on its own."""
    return unit is None or unit in ACCEPTED_POWER_UNITS or unit in _UNIT_FACTORS


def unit_factor(unit: str | None) -> float:
    """Factor that turns a sensor value into watts."""
    if unit is None:
        return 1.0
    factor = _UNIT_FACTORS.get(unit)
    if factor is None:
        _LOGGER.debug("Unknown power unit %r, assuming watts", unit)
        return 1.0
    return factor


def power_to_watts(state: State | None) -> float | None:
    """Return the state as watts, None if it is not a usable number."""
    if state is None:
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value * unit_factor(state.attributes.get("unit_of_measurement"))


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
