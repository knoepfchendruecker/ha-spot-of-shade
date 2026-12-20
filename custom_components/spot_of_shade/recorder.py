"""Everything that reads from the recorder.

Raw states, hourly long term statistics, the unit of a statistic and the
retention window - all of it runs on the recorder's executor and none of it
knows how an import merges its rows.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from datetime import datetime, timedelta
from typing import Any, Final, Literal

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import RECORDER_DOMAIN
from .errors import BackfillError
from .values import state_timestamp, state_value, unit_factor, unit_is_supported

CHUNK = timedelta(days=1)
#: the oldest start an import accepts; recorder data never reaches back that far
MAX_HISTORY_DAYS = 3650
UNUSABLE_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN, "none", ""}
STATISTIC_TYPES: Final[
    set[Literal["change", "last_reset", "max", "mean", "min", "state", "sum"]]
] = {"max", "mean"}


def recorder_available(hass: HomeAssistant) -> bool:
    return RECORDER_DOMAIN in hass.config.components


def validate_import_window(
    hass: HomeAssistant, start: datetime, end: datetime | None = None
) -> tuple[datetime, datetime]:
    """Check an import can run at all, without touching any data.

    The start is clamped to ``MAX_HISTORY_DAYS``: a typo like 1900 would otherwise
    queue tens of thousands of daily recorder queries (and keep the single import
    slot busy for hours) for data that no recorder keeps anyway.
    """
    if not recorder_available(hass):
        raise BackfillError("recorder_unavailable")
    start_utc = dt_util.as_utc(start)
    end_utc = dt_util.as_utc(end or dt_util.utcnow())
    earliest = dt_util.utcnow() - timedelta(days=MAX_HISTORY_DAYS)
    if start_utc < earliest:
        start_utc = earliest
    if start_utc >= end_utc:
        raise BackfillError("invalid_range")
    return start_utc, end_utc


def purge_keep_days(hass: HomeAssistant) -> int | None:
    """How long the recorder keeps raw states, None when it is not loaded."""
    if not recorder_available(hass):
        return None
    from homeassistant.components.recorder import get_instance  # type: ignore[attr-defined]

    keep_days = getattr(get_instance(hass), "keep_days", None)
    try:
        return int(keep_days) if keep_days is not None else None
    except (TypeError, ValueError):
        return None


def _as_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return dt_util.as_utc(value)
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        return dt_util.utc_from_timestamp(seconds)
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        return None if parsed is None else dt_util.as_utc(parsed)
    return None


async def async_raw_states(
    hass: HomeAssistant,
    entity_id: str,
    start: datetime,
    end: datetime,
    *,
    include_attributes: bool = True,
) -> list[Any]:
    """Query raw states on the recorder's executor (Home Assistant requires it).

    Attributes carry the unit of each row and cost a join; the cadence analysis
    only needs timestamps and switches them off.
    """
    from homeassistant.components.recorder import get_instance  # type: ignore[attr-defined]

    return await get_instance(hass).async_add_executor_job(
        _query_raw_states, hass, entity_id, start, end, include_attributes
    )


async def async_statistics(
    hass: HomeAssistant, statistic_id: str, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    """Query statistics on the recorder's executor."""
    from homeassistant.components.recorder import get_instance  # type: ignore[attr-defined]

    return await get_instance(hass).async_add_executor_job(
        _query_statistics, hass, statistic_id, start, end
    )


def _query_raw_states(
    hass: HomeAssistant,
    entity_id: str,
    start: datetime,
    end: datetime,
    include_attributes: bool = True,
) -> list[Any]:
    from homeassistant.components.recorder.history import (
        state_changes_during_period,
    )

    result = state_changes_during_period(
        hass,
        start,
        end,
        entity_id,
        # attributes carry the unit each row was recorded with: a sensor that
        # switched from W to kW must not have its whole past converted with the
        # current factor
        no_attributes=not include_attributes,
        include_start_time_state=False,
    )
    if not isinstance(result, dict):
        return []
    for key in (entity_id, entity_id.lower()):
        if key in result:
            return list(result[key])
    for rows in result.values():
        return list(rows)
    return []


def _query_statistics(
    hass: HomeAssistant, statistic_id: str, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    from homeassistant.components.recorder.statistics import (
        statistics_during_period,
    )

    result = statistics_during_period(
        hass,
        start,
        end,
        {statistic_id},
        "hour",
        None,
        STATISTIC_TYPES,
    )
    for key in (statistic_id, statistic_id.lower()):
        if key in result:
            return [dict(row) for row in result[key]]
    for rows in result.values():
        return [dict(row) for row in rows]
    return []


def statistics_point(row: dict[str, Any]) -> tuple[datetime, float] | None:
    """Place a statistics bucket value at the middle of its hour."""
    start = _as_datetime(row.get("start"))
    if start is None:
        return None
    value = row.get("max")
    if value is None:
        value = row.get("mean")
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    end = _as_datetime(row.get("end"))
    if end is not None and end > start:
        return start + (end - start) / 2, numeric
    return start + timedelta(minutes=30), numeric


def chunk_ranges(start: datetime, end: datetime) -> Iterator[tuple[datetime, datetime]]:
    cursor = start
    while cursor < end:
        following = min(cursor + CHUNK, end)
        yield cursor, following
        cursor = following


async def async_collect_timestamps(
    hass: HomeAssistant,
    entity_id: str,
    *,
    days: int,
    max_rows: int,
) -> list[datetime]:
    """Timestamps of the sensor's recent state changes, downsampled if needed."""
    if not recorder_available(hass):
        return []
    end = dt_util.utcnow()
    start = end - timedelta(days=days)
    rows = await async_raw_states(
        hass, entity_id, start, end, include_attributes=False
    )
    stamps = []
    for row in rows:
        if state_value(row) in UNUSABLE_STATES:
            continue
        try:
            value = float(state_value(row))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value):
            continue
        stamp = state_timestamp(row)
        if stamp is not None:
            stamps.append(stamp)
    if len(stamps) > max_rows > 0:
        stride = math.ceil(len(stamps) / max_rows)
        stamps = stamps[::stride]
    return sorted(stamps)


async def _async_statistics_unit_factor(
    hass: HomeAssistant, entity_id: str
) -> float | None:
    """Factor for long-term statistics from the statistics metadata, if any."""
    from homeassistant.components.recorder import get_instance  # type: ignore[attr-defined]

    try:
        instance = get_instance(hass)
    except (AttributeError, KeyError, TypeError):
        return None
    unit = await instance.async_add_executor_job(
        _query_statistic_unit, hass, entity_id
    )
    if unit is None:
        return None
    if not unit_is_supported(unit):
        raise BackfillError("unit_unknown", entity=entity_id)
    factor = unit_factor(unit)
    if factor is None:  # pragma: no cover - unit_is_supported already refused
        raise BackfillError("unit_unknown", entity=entity_id)
    return factor


async def async_unit_factor(hass: HomeAssistant, entity_id: str) -> float:
    """Factor that turns long-term statistics values into watts.

    Statistics stay in the unit recorded in their metadata even when the sensor's
    current unit later changes, so that unit wins when both exist. Without
    statistics metadata the live state supplies the unit; a usable unitless
    sensor reports watts (factor 1) like on the live path. Refuses to guess,
    because guessing would store kilowatts as watts.
    """
    factor = await _async_statistics_unit_factor(hass, entity_id)
    if factor is not None:
        return factor

    state = hass.states.get(entity_id)
    unit = None if state is None else state.attributes.get("unit_of_measurement")
    if unit is not None:
        if not unit_is_supported(unit):
            raise BackfillError("unit_unknown", entity=entity_id)
        factor = unit_factor(unit)
        if factor is None:  # pragma: no cover - unit_is_supported already refused
            raise BackfillError("unit_unknown", entity=entity_id)
        return factor
    if state is not None and state.state not in UNUSABLE_STATES:
        # An available sensor without a unit is unitless by definition: watts.
        return 1.0
    raise BackfillError("unit_unknown", entity=entity_id)


def _query_statistic_unit(
    hass: HomeAssistant, entity_id: str
) -> str | None:
    from homeassistant.components.recorder.statistics import (
        get_metadata,
    )

    metadata = get_metadata(hass, statistic_ids={entity_id})
    entry = metadata.get(entity_id)
    if entry is None:
        return None
    return entry[1].get("unit_of_measurement")


def state_watts(row: Any) -> float | None:
    """Numerical value of a recorded state scaled to watts.

    Uses the unit the row was recorded with. A row without a recorded unit is
    unitless by definition and therefore watts (factor 1), never scaled with
    today's sensor unit. An unsupported row unit is refused like everywhere
    else.
    """
    try:
        value = float(state_value(row))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    attributes = getattr(row, "attributes", None)
    if attributes is None and isinstance(row, Mapping):
        attributes = row.get("attributes")
    factor = 1.0
    if isinstance(attributes, Mapping):
        unit = attributes.get("unit_of_measurement")
        if unit is not None:
            if not unit_is_supported(unit):
                return None
            resolved = unit_factor(unit)
            if resolved is None:  # pragma: no cover - refused just above
                return None
            factor = resolved
    return value * factor
