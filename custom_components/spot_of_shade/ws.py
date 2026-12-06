"""Read-only WebSocket API for the Lovelace card.

The card never parses the PNG: it reads the stored arrays, the window, the
counters and the sun paths from here. The payload uses the existing store
codec, so there is one encoding to maintain. No command is admin-only; they
only expose what the status and image entities already show.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import probatio as vol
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
from .heatmap import NO_VALUE
from .model import effective_location
from .runtime import SpotOfShadeRuntime
from .sunpos import SunPositioner

#: five minutes is plenty for a drawn day arc; the solstice profiles need one
#: minute steps so every whole azimuth of the above-horizon arc gets a value
TODAY_STEP_MINUTES = 5
PROFILE_STEP_MINUTES = 1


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


def _window_reference(
    maxima: list[int], grid: Any, columns: tuple[int, int], rows: tuple[int, int]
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


def _compute_sun_paths(sun: SunPositioner, today: date) -> dict[str, Any]:
    """The day's arc and both solstice profiles for one local day."""
    start = dt_util.start_of_local_day(today)
    end = dt_util.start_of_local_day(today + timedelta(days=1))
    june = date(today.year, 6, 21)
    december = date(today.year, 12, 21)

    def profile(day: date) -> list[float | None]:
        begin = dt_util.start_of_local_day(day)
        finish = dt_util.start_of_local_day(day + timedelta(days=1))
        return sun.azimuth_profile(begin, finish, PROFILE_STEP_MINUTES)

    return {
        "today": sun.path(start, end, TODAY_STEP_MINUTES),
        "june": profile(june),
        "december": profile(december),
    }


async def _sun_paths(
    hass: HomeAssistant, runtime: SpotOfShadeRuntime, today: date
) -> dict[str, Any]:
    cached = runtime._sun_paths
    if cached is not None and cached[0] == today:
        return cached[1]
    paths = await hass.async_add_executor_job(_compute_sun_paths, runtime.sun, today)
    runtime._sun_paths = (today, paths)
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

    data = runtime.data
    today = dt_util.now().date()
    key = (CARD_API_VERSION, data.version, today)
    cached = runtime._card_payload
    if cached is not None and cached[0] == key:
        connection.send_result(msg["id"], cached[1])
        return

    grid = data.grid
    window = runtime.window
    columns = window.columns or (0, grid.columns - 1)
    rows = window.rows or (0, grid.rows - 1)
    maxima = list(data.heatmap.maxima)
    counts = list(data.heatmap.counts)
    encoded = await hass.async_add_executor_job(codec.encode, maxima, counts)
    paths = await _sun_paths(hass, runtime, today)

    registry = er.async_get(hass)
    entry_id = msg["entry_id"]
    window_info = runtime.window_info or bounds.window_details(grid, window)
    latitude, longitude, _source = effective_location(hass, runtime.config)
    last_sample = data.last_sample_at

    payload: dict[str, Any] = {
        "api_version": CARD_API_VERSION,
        "entry_id": entry_id,
        "title": runtime.entry.title,
        "status_entity": registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry_id}_status"
        ),
        "image_entity": registry.async_get_entity_id(
            "image", DOMAIN, f"{entry_id}_heatmap"
        ),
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
            "payload": encoded,
            "cells": grid.size,
            "row_zero": "elevation_min",
            "sentinel": codec.NO_VALUE_U32,
            "max_count": codec.MAX_COUNT,
        },
        "reference": data.heatmap.reference,
        "window_reference": _window_reference(maxima, grid, columns, rows),
        "labels": runtime.config.labels,
        "crop": runtime.config.crop,
        "location": {
            "latitude": round(latitude, 2),
            "longitude": round(longitude, 2),
        },
        "timezone": hass.config.time_zone,
        "stats": {
            "filled_cells": data.heatmap.filled_cells,
            "samples": data.heatmap.sample_count,
            "last_sample": last_sample.isoformat() if last_sample else None,
        },
        "sun_paths": paths,
    }
    runtime._card_payload = (key, payload)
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
    now = dt_util.utcnow()
    azimuth, elevation = runtime.sun.at(now)
    connection.send_result(
        msg["id"],
        {
            "azimuth": round(azimuth, 1),
            "elevation": round(elevation, 1),
            "is_up": elevation > 0,
            "at": now.isoformat(),
        },
    )
