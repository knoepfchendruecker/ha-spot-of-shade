"""The heatmap image entity."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import font
from .const import (
    IMAGE_MARGIN,
    IMAGE_THROTTLE,
    LABELS_BEARINGS,
    LABELS_DEGREES,
    LABELS_NONE,
)
from .entity import device_info, unique_id
from .heatmap import NO_VALUE, Grid, Heatmap
from .png import MAX_DIMENSION, MAX_PIXELS, encode_gray
from .runtime import WattMapRuntime

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

FRAME_GREY = 90
TICK_GREY = 200
HORIZON_GREY = 140
TICK_LENGTH = 2
#: dash period in pixels per unit of scale, so the line stays a line at high
#: zoom instead of turning into specks (a fixed 3 px was the same mistake as the
#: cell-sized ticks)
DASH_SCALE = 3


@dataclass(frozen=True, slots=True)
class View:
    """The part of the grid a render shows, in cells and degrees."""

    columns: int
    rows: int
    azimuth_min: int
    elevation_min: int
    bin_size: int
    column0: int = 0
    row0: int = 0


def view_for(grid: Grid, window: object | None) -> View:
    """Turn a ``bounds.Window`` into what the renderer needs.

    An inverted or empty range is treated as "no crop" rather than trusted:
    a bad window must not turn into a negative width and break the picture.
    """
    columns = getattr(window, "columns", None)
    rows = getattr(window, "rows", None)
    if columns and columns[1] < columns[0]:
        columns = None
    if rows and rows[1] < rows[0]:
        rows = None
    c0, c1 = columns or (0, grid.columns - 1)
    r0, r1 = rows or (0, grid.rows - 1)
    return View(
        columns=c1 - c0 + 1,
        rows=r1 - r0 + 1,
        azimuth_min=(grid.azimuth_min + c0 * grid.bin_size) % 360,
        elevation_min=grid.elevation_min + r0 * grid.bin_size,
        bin_size=grid.bin_size,
        column0=c0,
        row0=r0,
    )


def image_size(
    columns: int, rows: int, scale: int, labels: str = LABELS_DEGREES
) -> tuple[int, int]:
    """Pixels of the rendered image: the grid, the frame band, the label line."""
    return (
        columns * scale + 2 * IMAGE_MARGIN,
        rows * scale + 2 * IMAGE_MARGIN + font.label_height(scale, labels),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[WattMapRuntime],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([WattMapHeatmapImage(entry.runtime_data)])





class WattMapHeatmapImage(ImageEntity):
    """Grey-scale heatmap of power over sun position."""

    _attr_content_type = "image/png"
    _attr_has_entity_name = True
    _attr_translation_key = "heatmap"

    def __init__(self, runtime: WattMapRuntime) -> None:
        super().__init__(runtime.hass)
        self._runtime = runtime
        self._attr_unique_id = unique_id(runtime.entry.entry_id, "heatmap")
        self._attr_device_info = device_info(
            runtime.entry.entry_id, runtime.config.name
        )
        self._cached: tuple[object, ...] | None = None
        self._last_version = -1
        self._last_rotate: datetime | None = None
        self._flush_handle: CALLBACK_TYPE | None = None
        self._unsub: CALLBACK_TYPE | None = None
        self._unsub_publisher: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        self._last_version = self._runtime.data.pixel_version
        self._attr_image_last_updated = dt_util.utcnow()
        self._unsub = self._runtime.add_listener(self._async_refresh)
        self._unsub_publisher = self._runtime.add_publisher(self._publish_now)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        if self._unsub_publisher is not None:
            self._unsub_publisher()
            self._unsub_publisher = None
        if self._flush_handle is not None:
            self._flush_handle()
            self._flush_handle = None

    @callback
    def _async_refresh(self) -> None:
        """Only touch the image when its pixels changed, and at most every 30 s.

        A running import changes the data many times per second; rotating the
        token for every change would make the browser refetch the PNG all the
        time (the visible flicker) and burn CPU for nothing.
        """
        version = self._runtime.data.pixel_version
        if version == self._last_version:
            self.async_write_ha_state()
            return

        now = dt_util.utcnow()
        if (
            self._last_rotate is not None
            and now - self._last_rotate < timedelta(seconds=IMAGE_THROTTLE)
        ):
            self._schedule_flush(now)
            self.async_write_ha_state()
            return

        self._publish(version, now)

    @callback
    def _async_flush(self, _now: datetime) -> None:
        self._flush_handle = None
        self._async_refresh()

    @callback
    def _publish_now(self) -> None:
        """Publish the pixels now, ignoring the throttle.

        An import ends here: while it ran, the throttle kept the browser from
        refetching the PNG for every merged value, but its result should not
        wait out the last seconds.  A pending flush is dropped, this call does
        its work.
        """
        if self._flush_handle is not None:
            self._flush_handle()
            self._flush_handle = None
        version = self._runtime.data.pixel_version
        if version == self._last_version:
            self.async_write_ha_state()
            return
        self._publish(version, dt_util.utcnow())

    @callback
    def _schedule_flush(self, now: datetime) -> None:
        if self._flush_handle is not None or self._last_rotate is None:
            return
        remaining = IMAGE_THROTTLE - (now - self._last_rotate).total_seconds()
        self._flush_handle = async_call_later(
            self.hass, max(1.0, remaining), self._async_flush
        )

    @callback
    def _publish(self, version: int, now: datetime) -> None:
        self._last_version = version
        self._last_rotate = now
        self._attr_image_last_updated = now
        self.async_update_token()
        self._cached = None
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Render (or return the cached) PNG."""
        version = self._runtime.data.pixel_version
        scale = self._runtime.config.scale
        labels = self._runtime.config.labels
        # the system language can change without a reload, so it belongs in the key
        language = self.hass.config.language
        window = self._runtime.window
        key = (version, scale, labels, language, window)
        if self._cached is not None and self._cached[:-1] == key:
            return cast(bytes, self._cached[-1])

        snapshot = self._snapshot()
        payload = await self.hass.async_add_executor_job(
            _render, snapshot, scale, labels, language, window
        )
        self._cached = (*key, payload)
        return payload

    def _snapshot(self) -> Heatmap:
        """Copy the arrays so the render can run in the executor."""
        heatmap = self._runtime.data.heatmap
        return Heatmap.from_arrays(
            heatmap.grid, list(heatmap.maxima), list(heatmap.counts)
        )


def _render(
    heatmap: Heatmap,
    scale: int,
    labels: str = LABELS_DEGREES,
    language: str = "en",
    window: object | None = None,
) -> bytes:
    """The scaled grid, a frame band around it, and tick marks in that band.

    ``window`` is a ``bounds.Window``: the cells this render shows.  Everything
    below works on that view, so a crop moves the ticks and the horizon with it.
    """
    grid = heatmap.grid
    view = view_for(grid, window)
    width, height = image_size(view.columns, view.rows, scale, labels)
    if width < 1 or height < 1:
        # never reach the encoder with a broken window: show the whole grid
        view = view_for(grid, None)
        width, height = image_size(view.columns, view.rows, scale, labels)
    if width > MAX_DIMENSION or height > MAX_DIMENSION or width * height > MAX_PIXELS:
        raise ValueError(f"scaled image exceeds the limits: {width}x{height}")

    # brightness row 0 is the highest elevation, so the view's top row is flipped
    top = grid.rows - 1 - (view.row0 + view.rows - 1)
    # the white point of a cropped picture is its own brightest cell: with the
    # global maximum cropped out, the visible data would wash out to grey
    cells = heatmap.brightness(reference=_window_reference(heatmap, view))
    buffer = bytearray([FRAME_GREY] * (width * height))
    band = bytes([FRAME_GREY]) * IMAGE_MARGIN
    for offset in range(view.rows):
        source = cells[
            (top + offset) * grid.columns
            + view.column0 : (top + offset) * grid.columns
            + view.column0
            + view.columns
        ]
        line = bytearray(band)
        for value in source:
            line += bytes([value]) * scale
        line += band
        start = (IMAGE_MARGIN + offset * scale) * width
        for pixel_row in range(scale):
            at = start + pixel_row * width
            buffer[at : at + width] = line

    _draw_horizon(buffer, view, scale, width)
    _draw_azimuth_ticks(buffer, view, scale, width, labels, language)
    return encode_gray(width, height, bytes(buffer), 1)


def _window_reference(heatmap: Heatmap, view: View) -> int:
    """Largest maximum the window shows, NO_VALUE when it shows nothing."""
    grid = heatmap.grid
    best = NO_VALUE
    for offset in range(view.rows):
        base = (view.row0 + offset) * grid.columns + view.column0
        row_max = max(heatmap.maxima[base : base + view.columns], default=NO_VALUE)
        best = max(best, row_max)
    return best


def _draw_horizon(buffer: bytearray, view: View, scale: int, width: int) -> None:
    """Mark elevation 0 with a dashed line, without ever covering a measurement.

    Elevation ticks every 10 degrees were noise on a deep grid (an inverter
    reaches the horizon and below, so the marks crowded the small band that
    matters).  What a reader actually needs to know is where the sun sets.

    The line only paints pixels that hold no data, so a measurement is never
    hidden, and it is dashed so it cannot be mistaken for one.  ``brightness``
    puts the highest elevation in row 0 while the grid stores row 0 at
    ``elevation_min``, so the row is flipped like everywhere else here.
    """
    if not view.elevation_min <= 0 <= view.elevation_min + view.rows * view.bin_size:
        return
    row = (0 - view.elevation_min) // view.bin_size
    if not 0 <= row < view.rows:
        return
    y = IMAGE_MARGIN + (view.rows - 1 - row) * scale + scale // 2

    # the band on both sides, so the row can be followed out of the picture
    for offset in range(IMAGE_MARGIN):
        buffer[y * width + offset] = HORIZON_GREY
        buffer[y * width + width - 1 - offset] = HORIZON_GREY

    dash = max(3, DASH_SCALE * scale)
    left = IMAGE_MARGIN
    for column in range(view.columns * scale):
        x = left + column
        if (column // dash) % 2 == 0 and buffer[y * width + x] == 0:
            buffer[y * width + x] = HORIZON_GREY


def _draw_azimuth_ticks(
    buffer: bytearray,
    view: View,
    scale: int,
    width: int,
    labels: str,
    language: str,
) -> None:
    """Every 30 degrees with numbers, every 45 with compass letters."""
    step = (
        font.label_step(view.bin_size, scale, labels) if labels != LABELS_NONE else 30
    )
    top = IMAGE_MARGIN + view.rows * scale
    text_scale = font.label_scale(scale)
    text_y = top + IMAGE_MARGIN + font.LABEL_PAD
    right_edge = -1
    #: ticks that landed in the window, not labels - the fallback below fires
    #: only when no mark fell in at all
    drawn = 0
    # A window that wraps over the seam (a southern sun arc, a manual crop across
    # the seam) puts 270 degrees left of 0. Collect the ticks first and draw them
    # in view order - walking absolute azimuths would let the right_edge guard
    # below drop every label whose x sits left of one already drawn.
    ticks: list[tuple[int, int]] = []
    for azimuth in range(0, 360, step):
        column = (azimuth - view.azimuth_min) % 360 // view.bin_size
        if 0 <= column < view.columns:
            ticks.append((column, azimuth))
    ticks.sort()
    for column, azimuth in ticks:
        x = IMAGE_MARGIN + column * scale + scale // 2
        for offset in range(TICK_LENGTH):
            buffer[(top + offset) * width + x] = TICK_GREY
        drawn += 1
        if labels == LABELS_NONE:
            continue
        text = (
            font.bearing_label(azimuth, language)
            if labels == LABELS_BEARINGS
            else f"{azimuth}°"
        )
        text_width = font.text_width(text, text_scale)
        if text_width >= width - 2:
            # wider than the picture: the line would be cut in half
            continue
        wanted = x - text_width // 2
        left = min(max(1, wanted), width - text_width - 1)
        spacing = max(1, step * scale // view.bin_size)
        if abs(left - wanted) > spacing // 2:
            # pushed so far that it no longer sits under its own tick
            continue
        if left <= right_edge:
            # no room between the neighbours: a label is better than a smear
            continue
        font.draw_text(
            buffer,
            width,
            len(buffer) // width,
            left,
            text_y,
            text,
            TICK_GREY,
            text_scale,
        )
        right_edge = left + text_width

    if drawn == 0:
        # a crop that happens to avoid every 30 degree mark would leave the axis
        # unreadable; anchor one tick at the window's own edge
        edge = IMAGE_MARGIN + scale // 2
        for offset in range(TICK_LENGTH):
            buffer[(top + offset) * width + edge] = TICK_GREY
        if labels != LABELS_NONE:
            text = (
                font.bearing_label(view.azimuth_min, language)
                if labels == LABELS_BEARINGS
                else f"{view.azimuth_min}\u00b0"
            )
            text_width = font.text_width(text, text_scale)
            if text_width < width - 2:
                font.draw_text(
                    buffer,
                    width,
                    len(buffer) // width,
                    min(max(1, edge - text_width // 2), width - text_width - 1),
                    text_y,
                    text,
                    TICK_GREY,
                    text_scale,
                )
