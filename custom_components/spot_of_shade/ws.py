"""Read-only WebSocket API for the Lovelace card.

The card never parses the PNG: it reads the stored arrays, the window, the
counters and the sun paths from here. The payload uses the existing store
codec, so there is one encoding to maintain. The commands are not admin-only,
but they enforce Home Assistant's per-entity read permission for the entry's
status and image entity.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import probatio as vol
from homeassistant.auth.permissions import filter_entity_ids_by_permission
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import connection as ws_connection
from homeassistant.components.websocket_api.decorators import (
    async_response,
    websocket_command,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import bounds, codec
from .const import CARD_API_VERSION, DOMAIN
from .heatmap import NO_VALUE, Grid
from .model import effective_location
from .runtime import SpotOfShadeRuntime
from .sunpos import SunPositioner

#: five minutes is plenty for a drawn day arc
TODAY_STEP_MINUTES = 5


def async_register_card_api(hass: HomeAssistant) -> None:
    """Register the card commands once per Home Assistant instance."""
    websocket_api.async_register_command(hass, ws_heatmap)
    websocket_api.async_register_command(hass, ws_sun)


def _runtime(
    hass: HomeAssistant, entry_id: str
) -> tuple[SpotOfShadeRuntime | None, str | None]:
    """The loaded runtime, or the error code to send."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        return None, "not_found"
    runtime = getattr(entry, "runtime_data", None)
    if entry.state is not ConfigEntryState.LOADED or runtime is None:
        return None, "not_loaded"
    return runtime, None


def _entities(hass: HomeAssistant, entry_id: str) -> tuple[str | None, str | None]:
    """The status and image entity IDs of one entry, from the registry."""
    registry = er.async_get(hass)
    return (
        registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_status"),
        registry.async_get_entity_id("image", DOMAIN, f"{entry_id}_heatmap"),
    )


def _may_read(
    connection: ws_connection.ActiveConnection, entity_ids: tuple[str | None, ...]
) -> bool:
    """Require read access to every entity the response is built from.

    A missing registry id is a refusal, not an empty requirement list: the
    payload must never become readable just because the entities vanished.
    """
    if not entity_ids or any(entity_id is None for entity_id in entity_ids):
        return False
    required = [str(entity_id) for entity_id in entity_ids]
    allowed = filter_entity_ids_by_permission(
        connection.user, required, POLICY_READ
    )
    return len(allowed) == len(required)


def _window_reference(
    maxima: list[int], grid: Grid, columns: tuple[int, int], rows: tuple[int, int]
) -> int:
    """Largest maximum inside the window, the image's own white point."""
    best = NO_VALUE
    for row in range(rows[0], rows[1] + 1):
        base = row * grid.columns
        row_best = max(
            maxima[base + columns[0] : base + columns[1] + 1], default=NO_VALUE
        )
        best = max(best, row_best)
    return best


def _card_values(
    maxima: list[int],
    counts: list[int],
    grid: Grid,
    columns: tuple[int, int],
    rows: tuple[int, int],
) -> dict[str, Any]:
    """Encode and derive the array-backed fields off the event loop."""
    return {
        "payload": codec.encode(maxima, counts),
        "reference": max(maxima, default=NO_VALUE),
        "window_reference": _window_reference(maxima, grid, columns, rows),
        "filled_cells": sum(1 for count in counts if count),
        "samples": sum(counts),
    }


def _compute_sun_paths(sun: SunPositioner, today: date) -> dict[str, Any]:
    """The day's arc and both solstice profiles for one local day."""
    start = dt_util.start_of_local_day(today)
    end = dt_util.start_of_local_day(today + timedelta(days=1))
    return {
        "today": sun.path(start, end, TODAY_STEP_MINUTES),
        "june": sun.azimuth_profile(date(today.year, 6, 21)),
        "december": sun.azimuth_profile(date(today.year, 12, 21)),
    }


async def _sun_paths(
    hass: HomeAssistant, runtime: SpotOfShadeRuntime, today: date
) -> dict[str, Any]:
    cached = runtime.sun_paths
    if cached is not None and cached[0] == today:
        return cached[1]
    paths = await hass.async_add_executor_job(_compute_sun_paths, runtime.sun, today)
    runtime.sun_paths = (today, paths)
    return paths


@websocket_command(
    {
        vol.Required("type"): "spot_of_shade/heatmap",
        vol.Required("entry_id"): cv.string,
    }
)
@async_response
async def ws_heatmap(
    hass: HomeAssistant,
    connection: ws_connection.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return everything a card needs to draw one entry."""
    runtime, error = _runtime(hass, msg["entry_id"])
    if runtime is None:
        code = error or "not_found"
        connection.send_error(msg["id"], code, f"{code}: {msg['entry_id']}")
        return

    entry_id = msg["entry_id"]
    status_entity, image_entity = _entities(hass, entry_id)
    if not _may_read(connection, (status_entity, image_entity)):
        connection.send_error(msg["id"], "unauthorized", "No read access")
        return

    # The lock makes the cache single-flight: a second request waits for the
    # first payload instead of encoding and computing the same arrays again.
    async with runtime.card_lock:
        data = runtime.data
        grid = data.grid
        window = runtime.window
        today = dt_util.now().date()
        key = (
            CARD_API_VERSION,
            data.version,
            data.pixel_version,
            today,
            window.columns,
            window.rows,
        )
        cached = runtime.card_payload
        if cached is not None and cached[0] == key:
            connection.send_result(msg["id"], cached[1])
            return

        columns = window.columns or (0, grid.columns - 1)
        rows = window.rows or (0, grid.rows - 1)
        maxima = list(data.heatmap.maxima)
        counts = list(data.heatmap.counts)
        window_info = bounds.window_details(grid, window)
        last_sample = data.last_sample_at
        latitude, longitude, _source = effective_location(hass, runtime.config)

        values = await hass.async_add_executor_job(
            _card_values, maxima, counts, grid, columns, rows
        )
        paths = await _sun_paths(hass, runtime, today)

        payload: dict[str, Any] = {
            "api_version": CARD_API_VERSION,
            "entry_id": entry_id,
            "title": runtime.entry.title,
            "status_entity": status_entity,
            "image_entity": image_entity,
            "grid": {
                **grid.as_dict(),
                "columns": grid.columns,
                "rows": grid.rows,
            },
            "window": {
                **window_info,
                "column0": columns[0],
                "row0": rows[0],
                "columns": columns[1] - columns[0] + 1,
                "rows": rows[1] - rows[0] + 1,
            },
            "values": {
                "codec": codec.CODEC_NAME,
                "payload": values["payload"],
                "cells": grid.size,
                "row_zero": "elevation_min",
                "sentinel": codec.NO_VALUE_U32,
                "max_count": codec.MAX_COUNT,
            },
            "reference": values["reference"],
            "window_reference": values["window_reference"],
            "labels": runtime.config.labels,
            "crop": runtime.config.crop,
            "location": {
                "latitude": round(latitude, 2),
                "longitude": round(longitude, 2),
            },
            "timezone": hass.config.time_zone,
            "stats": {
                "filled_cells": values["filled_cells"],
                "samples": values["samples"],
                "last_sample": last_sample.isoformat() if last_sample else None,
            },
            "sun_paths": paths,
        }
        runtime.card_payload = (key, payload)
        connection.send_result(msg["id"], payload)


@websocket_command(
    {
        vol.Required("type"): "spot_of_shade/sun",
        vol.Required("entry_id"): cv.string,
    }
)
@async_response
async def ws_sun(
    hass: HomeAssistant,
    connection: ws_connection.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the current sun position for one entry."""
    runtime, error = _runtime(hass, msg["entry_id"])
    if runtime is None:
        code = error or "not_found"
        connection.send_error(msg["id"], code, f"{code}: {msg['entry_id']}")
        return
    status_entity, image_entity = _entities(hass, msg["entry_id"])
    if not _may_read(connection, (status_entity, image_entity)):
        connection.send_error(msg["id"], "unauthorized", "No read access")
        return
    now = dt_util.utcnow()
    azimuth, elevation = runtime.sun.at(now)
    # the frontend never receives `last_reported` (the compressed state carries
    # only last_changed/last_updated), so the card's freshness gate reads it here
    source_sensor = runtime.config.power_sensor
    source_state = hass.states.get(source_sensor)
    reported = None
    if source_state is not None and _may_read(connection, (source_sensor,)):
        reported = source_state.last_reported.isoformat()
    connection.send_result(
        msg["id"],
        {
            "azimuth": round(azimuth, 1),
            "elevation": round(elevation, 1),
            "is_up": elevation > 0,
            "at": now.isoformat(),
            "source_reported": reported,
        },
    )
