"""Persistent heatmap data of one Spot of Shade instance."""

from __future__ import annotations

import asyncio
import logging
import shutil
from array import array
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .codec import CODEC_NAME, decode, encode
from .const import DOMAIN, SAVE_DELAY, STORAGE_VERSION
from .heatmap import Grid, Heatmap, round_watt
from .stats import ImportRecord, SampleRecord, Stats

_LOGGER = logging.getLogger(__name__)


def _backup_unreadable_store(path: Path) -> Path:
    """Copy an unreadable store aside with a timestamped name."""
    stamp = dt_util.utcnow().strftime("%Y%m%dT%H%M%S%f")
    backup = path.with_name(f"{path.name}.unreadable.{stamp}")
    counter = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.unreadable.{stamp}-{counter}")
        counter += 1
    shutil.copy2(path, backup)
    return backup


class SpotOfShadeData:
    """Bundles the heatmap with its storage file and runtime statistics."""

    def __init__(self, hass: HomeAssistant, entry_id: str, grid: Grid) -> None:
        self.hass = hass
        self.heatmap = Heatmap.empty(grid)
        self.version = 0
        # bumps only when a maximum changes, so the image does not rotate its
        # token for a counter that changed. Exceptions: record_import() forces one
        # refresh per finished import, and the analysis bumps it when it moves the
        # crop without changing a stored cell
        self.pixel_version = 0
        self.stats = Stats()
        # serialize_in_event_loop=False: the delayed save builds and compresses
        # its payload in a worker thread (a one-degree grid takes a few
        # milliseconds to encode)
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{entry_id}",
            serialize_in_event_loop=False,
        )
        #: serialise immediate saves and removal so an older snapshot cannot
        #: overtake a newer scheduled one
        self._save_lock = asyncio.Lock()
        self._pending_generation = 0
        self._pending_snapshot: (
            tuple[dict[str, int], array[int], array[int], dict[str, Any]] | None
        ) = None
        self._removed = False

    # -- persistence ----------------------------------------------------------
    async def async_load(self, grid: Grid) -> None:
        """Load the stored heatmap and carry it into the current grid."""
        stored = await self._store.async_load()
        if not stored:
            return
        try:
            payload = stored["data"]
            if not isinstance(payload, Mapping):
                raise TypeError("the payload is not an object")
            if payload.get("codec") != CODEC_NAME:
                raise ValueError(f"unknown codec {payload.get('codec')!r}")
            grid_value = payload["grid"]
            if not isinstance(grid_value, Mapping):
                raise TypeError("the grid is not an object")
            stored_grid = Grid.from_dict(grid_value)
            encoded = payload["payload"]
            if not isinstance(encoded, str):
                raise TypeError("the payload is not a string")
            maxima, counts = decode(encoded, stored_grid.size)
            heatmap = Heatmap.from_arrays(stored_grid, maxima, counts)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as err:
            store_path = getattr(self._store, "path", None)
            if store_path is not None:
                try:
                    backup = await self.hass.async_add_executor_job(
                        _backup_unreadable_store, Path(store_path)
                    )
                except OSError:
                    _LOGGER.warning(
                        "Could not back up unreadable Spot of Shade data %s",
                        store_path,
                        exc_info=True,
                    )
                else:
                    _LOGGER.warning(
                        "Backed up unreadable Spot of Shade data to %s", backup
                    )
            _LOGGER.warning("Ignoring unreadable Spot of Shade data: %s", err)
            return

        if stored_grid != grid:
            _LOGGER.debug(
                "Regridding stored heatmap %s -> %s", stored_grid, grid
            )
            heatmap = heatmap.remap(grid)
        self.heatmap = heatmap
        self.pixel_version += 1
        # tolerant on purpose: a counter from another version must never keep
        # the heatmap itself from loading
        self.stats = Stats.from_dict(stored.get("stats"))
        self.version += 1

    def _snapshot(
        self,
    ) -> tuple[dict[str, int], array[int], array[int], dict[str, Any]]:
        """Copy what a save needs, on the event loop.

        The payload is encoded in a worker thread (``serialize_in_event_loop`` is
        off), so the arrays handed over must not change while it runs.
        """
        heatmap = self.heatmap
        return (
            heatmap.grid.as_dict(),
            heatmap.maxima[:],
            heatmap.counts[:],
            self.stats.to_dict(),
        )

    @staticmethod
    def _encode(
        snapshot: tuple[dict[str, int], array[int], array[int], dict[str, Any]],
    ) -> dict[str, Any]:
        grid, maxima, counts, stats = snapshot
        return {
            "data": {
                "codec": CODEC_NAME,
                "grid": grid,
                "payload": encode(maxima, counts),
            },
            "stats": stats,
        }

    def async_schedule_save(self) -> None:
        if self._removed:
            return
        snapshot = self._snapshot()
        self._pending_generation += 1
        self._pending_snapshot = snapshot
        self._store.async_delay_save(lambda: self._encode(snapshot), SAVE_DELAY)

    async def async_cancel_pending_save(self) -> None:
        """Drop a scheduled snapshot and wait for a running store write.

        Used when a runtime is discarded without a final save (failed setup,
        removal): a pending delayed save must not write afterwards or leave a
        timer behind.
        """
        async with self._save_lock:
            self._pending_generation += 1
            self._pending_snapshot = None
            store = self._store
            cleanup = getattr(store, "_async_cleanup_delay_listener", None)
            if cleanup is not None:
                cleanup()
            data = getattr(store, "_data", None)
            if isinstance(data, dict) and "data_func" in data:
                store._data = None
            write_lock = getattr(store, "_write_lock", None)
            if write_lock is not None:
                async with write_lock:
                    pass

    async def async_save(self) -> None:
        # the immediate paths (unload, import flush) encode in a worker thread as
        # well; the snapshot itself is taken here, on the event loop
        async with self._save_lock:
            if self._removed:
                return
            generation = self._pending_generation
            snapshot = self._snapshot()
            payload = await self.hass.async_add_executor_job(
                self._encode, snapshot
            )
            # A live sample that arrived while the worker encoded has asked
            # for a newer delayed save. That request would otherwise be
            # overwritten by this older snapshot, so persist the newest
            # requested snapshot instead of discarding it.
            while self._pending_generation != generation:
                generation = self._pending_generation
                snapshot = self._pending_snapshot or self._snapshot()
                payload = await self.hass.async_add_executor_job(
                    self._encode, snapshot
                )
            await self._store.async_save(payload)
            if self._pending_generation == generation:
                self._pending_snapshot = None

    async def async_remove_store(self) -> None:
        """Delete the storage file of this entry (used when the entry is removed).

        It has to be the same Store instance that filled it: a fresh one cannot
        cancel a delayed write that is still pending. A write that is already
        running must finish before the file is unlinked, or it could recreate
        the store afterwards.
        """
        async with self._save_lock:
            self._removed = True
            store = self._store
            write_lock = getattr(store, "_write_lock", None)
            if write_lock is not None:
                # Wait for a running write without holding the lock while
                # calling async_remove: Home Assistant 2026.11+ acquires this
                # same non-reentrant lock inside Store.async_remove itself.
                # The explicit wait still covers older Store versions.
                async with write_lock:
                    pass
            await store.async_remove()

    # -- content --------------------------------------------------------------
    def add_sample(
        self,
        azimuth: float,
        elevation: float,
        watt: float,
        *,
        at: datetime | None = None,
        schedule_save: bool = True,
        record_last_sample: bool = True,
    ) -> bool:
        """Merge one measurement into the heatmap.

        ``at`` is the time the measurement belongs to.  It is only recorded as
        "last sample" when it is known (live sampling, raw history and
        statistics) and only if it is newer than the last one - a backfill of
        old data must not look like a fresh measurement, otherwise it would
        hide a dead sensor.
        """
        index = self.heatmap.grid.cell(azimuth, elevation)
        previous = None if index is None else self.heatmap.maxima[index]
        if not self.heatmap.add(azimuth, elevation, watt):
            return False
        if index is not None and self.heatmap.maxima[index] != previous:
            self.pixel_version += 1
        self.stats.samples += 1
        if at is not None and record_last_sample:
            last_at = self.last_sample_at
            if last_at is None or at >= last_at:
                self.stats.last_sample = SampleRecord(
                    at=at,
                    azimuth=round(azimuth, 1),
                    elevation=round(elevation, 1),
                    watt=max(0, round_watt(watt)),
                )
        self.version += 1
        if schedule_save:
            self.async_schedule_save()
        return True

    def regrid(self, grid: Grid) -> bool:
        """Move the data into a new grid (configuration change)."""
        if grid == self.heatmap.grid:
            return False
        self.heatmap = self.heatmap.remap(grid)
        self.version += 1
        self.pixel_version += 1
        self.async_schedule_save()
        return True

    def reset(self) -> bool:
        """Forget every measurement, including the counters behind it.

        Leaving ``last_sample`` or ``last_import`` behind would describe data
        that no longer exists (and keep the stale-sensor check quiet).
        """
        had_data = self.heatmap.reset()
        had_stats = bool(
            self.stats.samples or self.stats.last_sample or self.stats.last_import
        )
        self.stats.samples = 0
        self.stats.last_sample = None
        self.stats.last_import = None
        if had_data or had_stats:
            self.version += 1
            self.pixel_version += 1
            self.async_schedule_save()
            return True
        return False

    def record_import(self, record: ImportRecord) -> None:
        self.stats.last_import = record
        self.version += 1
        # One visible refresh per import: the image compares pixel_version, and an
        # import that improves no maximum would otherwise leave the browser on its
        # cached picture, which looks like a silent failure.
        self.pixel_version += 1
        self.async_schedule_save()

    def record_analysis(self, analysis: dict[str, Any] | None) -> None:
        self.stats.analysis = analysis
        self.async_schedule_save()

    @property
    def grid(self) -> Grid:
        return self.heatmap.grid

    @property
    def last_sample_at(self) -> datetime | None:
        sample = self.stats.last_sample
        return None if sample is None else dt_util.as_utc(sample.at)
