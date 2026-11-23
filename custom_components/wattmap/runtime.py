"""Runtime object of one WattMap config entry."""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import backfill, messages
from .const import (
    DOMAIN,
    ISSUE_SENSOR_MISSING,
    ISSUE_SENSOR_STALE,
    SAMPLE_MIN_SPACING,
    STALE_AFTER_HOURS,
)
from .data import WattMapData
from .heatmap import Heatmap
from .model import WattMapConfig
from .sunpos import SunPositioner
from .values import power_to_watts

_LOGGER = logging.getLogger(__name__)


class WattMapRuntime:
    """Sampling, storage, imports and listeners of one PV system."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        config: WattMapConfig,
        sun: SunPositioner,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.config = config
        self.sun = sun
        self.data = WattMapData(hass, entry.entry_id, config.grid)
        self.version = "unknown"
        self.import_task: asyncio.Task[Any] | None = None
        self.progress: dict[str, Any] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubscribers: list[CALLBACK_TYPE] = []
        self._issues: set[str] = set()
        self._last_stamp: datetime | None = None
        self._last_sample_at: datetime | None = None
        self._last_seen: datetime | None = None
        self._health = "ok"
        self.removing = False
        self._download_token: str | None = None
        self._download_expires: datetime | None = None
        self._download_path: str | None = None

    # -- lifecycle ------------------------------------------------------------
    async def async_setup(self) -> None:
        await self.data.async_load(self.config.grid)
        self._unsubscribers.append(
            async_track_state_change_event(
                self.hass, [self.config.power_sensor], self._async_state_changed
            )
        )
        self._unsubscribers.append(
            async_track_time_interval(
                self.hass,
                self._async_interval,
                timedelta(seconds=SAMPLE_MIN_SPACING),
            )
        )
        state = self.hass.states.get(self.config.power_sensor)
        if state is not None:
            # a sensor that died during a Home Assistant downtime must not get a
            # fresh 24 hour grace period just because its state object survived
            seen = state.last_updated or dt_util.utcnow()
            self._last_seen = min(dt_util.as_utc(seen), dt_util.utcnow())
        self._check_issues()
        self.entry.async_create_background_task(
            self.hass, self._async_refresh_analysis(), name=f"{DOMAIN} analysis"
        )

    async def async_unload(self) -> None:
        for unsubscriber in self._unsubscribers:
            unsubscriber()
        self._unsubscribers.clear()
        if self.import_task is not None and not self.import_task.done():
            self.import_task.cancel()
            try:
                await self.import_task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - unload must always finish
                _LOGGER.debug("Import task failed during unload", exc_info=True)
        for issue_id in list(self._issues):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        self._issues.clear()
        if not self.removing:
            # a removed entry must not write its file back after the delete
            await self.data.async_save()

    # -- listeners ------------------------------------------------------------
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove

    @callback
    def async_notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    # -- sampling -------------------------------------------------------------
    @callback
    def _async_state_changed(self, _event: Any) -> None:
        self._async_sample()

    @callback
    def _async_interval(self, _now: datetime) -> None:
        self._async_sample()
        self._check_issues()

    @callback
    def _async_sample(self) -> None:
        state = self.hass.states.get(self.config.power_sensor)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return
        stamp = state.last_updated
        if stamp == self._last_stamp:
            # no new measurement since the last sample
            return
        now = dt_util.utcnow()
        if (
            self._last_sample_at is not None
            and now - self._last_sample_at < timedelta(seconds=SAMPLE_MIN_SPACING)
        ):
            # faster than the sun can cross a cell: skip, the next sample of the
            # same cell would only increment its counter
            return
        watt = power_to_watts(state)
        if watt is None:
            return
        self._last_seen = dt_util.utcnow()
        self._last_stamp = stamp
        if self.config.max_power and watt > self.config.max_power:
            return
        # The value belongs to the moment the state was recorded, not to now:
        # a restored or delayed state must neither land at the current sun
        # position nor make a dead sensor look alive.
        moment = dt_util.as_utc(stamp)
        azimuth, elevation = self.sun.at(moment)
        if self.data.add_sample(azimuth, elevation, watt, at=moment):
            self._last_sample_at = now
            self.async_notify()

    @property
    def grid(self):
        """The grid the heatmap currently uses."""
        return self.data.heatmap.grid

    def add_measurement(
        self,
        azimuth: float,
        elevation: float,
        watt: float,
        *,
        at: datetime | None = None,
    ) -> bool:
        """Merge a measurement (used by the live sampler and the imports)."""
        if self.config.max_power and watt > self.config.max_power:
            return False
        return self.data.add_sample(
            azimuth, elevation, watt, at=at, schedule_save=False
        )

    # -- repair issues --------------------------------------------------------
    @callback
    def sensor_health(self) -> str:
        """missing, unavailable or ok - what the power sensor currently is."""
        state = self.hass.states.get(self.config.power_sensor)
        if state is None:
            return "missing"
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return "unavailable"
        return "ok"

    @callback
    def _check_issues(self) -> None:
        """Health and repair issues run on the 60 s heartbeat, not per event.

        A sensor that disappears mid-interval shows up in the status attribute a
        moment later; moving this into the state listener would duplicate the
        evaluation for every measurement.
        """
        health = self.sensor_health()
        if health != self._health:
            # the status sensor derives its state from this, so tell the entities
            # even when no measurement arrives
            self._health = health
            self.async_notify()
        self._async_set_issue(ISSUE_SENSOR_MISSING, health == "missing")
        # Health of the *sensor*, not of the heatmap: a reset must not hide a
        # sensor that has been silent for days, and a sensor that never produced
        # an accepted sample must still be reported.
        seen = self._last_seen or self.data.last_sample_at
        stale = (
            seen is not None
            and dt_util.utcnow() - seen > timedelta(hours=STALE_AFTER_HOURS)
        )
        self._async_set_issue(ISSUE_SENSOR_STALE, stale)

    @callback
    def _async_set_issue(self, key: str, active: bool) -> None:
        issue_id = f"{key}_{self.entry.entry_id}"
        if active and issue_id not in self._issues:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=key,
                translation_placeholders={
                    "name": self.config.name,
                    "entity": self.config.power_sensor,
                    "hours": str(STALE_AFTER_HOURS),
                },
            )
            self._issues.add(issue_id)
        elif not active and issue_id in self._issues:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            self._issues.discard(issue_id)

    # -- analysis -------------------------------------------------------------
    async def _async_refresh_analysis(self) -> None:
        from .analysis import async_analyze  # noqa: PLC0415

        try:
            analysis = await async_analyze(self.hass, self.config)
        except Exception:  # noqa: BLE001 - analysis is a convenience
            _LOGGER.debug("Sampling analysis failed", exc_info=True)
            return
        if analysis is None:
            return
        self.data.record_analysis(analysis.summary())
        self.async_notify()

    # -- imports --------------------------------------------------------------
    @property
    def import_running(self) -> bool:
        return self.import_task is not None and not self.import_task.done()

    async def start_import_history(
        self,
        start: datetime,
        end: datetime | None = None,
        include_lts: bool = True,
        spread_hours: bool = True,
        reset_first: bool = False,
    ) -> None:
        if self.import_running:
            raise backfill.BackfillError("already_running")
        # Validate before touching anything: a refused import must not leave an
        # empty heatmap behind. The unit check is the authoritative one, so a
        # unitless sensor without statistics still fails before the reset.
        start, end = backfill.validate_import_window(self.hass, start, end)
        unit = await backfill.async_unit_factor(
            self.hass, self.config.power_sensor
        )
        if reset_first:
            # Drop what is there, so maxima from a coarser grid cannot survive
            # as brighter cells in a finer one.
            self.reset()
        self.progress = {"phase": "queued", "source": "history"}
        self.async_notify()
        self.import_task = self.entry.async_create_background_task(
            self.hass,
            self._async_run_import(
                backfill.async_import_history(
                    self,
                    start=start,
                    end=end,
                    include_lts=include_lts,
                    spread_hours=spread_hours,
                    progress=self._async_progress,
                    unit=unit,
                )
            ),
            name=f"{DOMAIN} import history",
        )

    def start_import_csv(
        self, path: Path, *, cleanup: bool = False, reset_first: bool = False
    ) -> None:
        """Start a CSV import.

        ``cleanup`` removes the file once the import succeeded; the upload flow
        uses it for the copy it made, so no leftovers stay behind. A file the
        user placed itself is never touched. ``reset_first`` empties the heatmap
        before merging, which is the way to get a clean picture from one file.
        """
        if self.import_running:
            raise backfill.BackfillError("already_running")
        if not path.exists():
            # validate before the reset: a typo must not wipe the data
            raise backfill.BackfillError("file_missing", path=str(path))
        self.progress = {"phase": "queued", "source": "csv"}
        self.async_notify()
        self.import_task = self.entry.async_create_background_task(
            self.hass,
            self._async_run_import(
                backfill.async_import_csv(
                    self,
                    path,
                    progress=self._async_progress,
                    reset_first=reset_first,
                ),
                cleanup_path=path if cleanup else None,
            ),
            name=f"{DOMAIN} import csv",
        )

    @callback
    def _async_progress(self, payload: dict[str, Any]) -> None:
        self.progress = payload
        self.async_notify()

    async def _async_run_import(
        self, coroutine: Any, cleanup_path: Path | None = None
    ) -> None:
        try:
            await coroutine
        except asyncio.CancelledError:
            self.progress = {"phase": "cancelled"}
            self.async_notify()
            await self._async_flush_partial()
            raise
        except Exception as err:  # noqa: BLE001 - reported to the user
            _LOGGER.exception("WattMap import failed")
            key = getattr(err, "translation_key", None) or "unknown_error"
            self.progress = {"phase": "failed", "error": key}
            self.async_notify()
            await self._async_flush_partial()
            await self._async_notify_user(
                "import_failed",
                name=self.config.name,
                error=await messages.exception(
                    self.hass, key, **getattr(err, "placeholders", {})
                ),
            )
        else:
            result = dict(self.data.stats.get("last_import") or {})
            self.progress = None
            await self._async_flush_partial()
            self.async_notify()
            if cleanup_path is not None:
                try:
                    await self._async_remove_file(cleanup_path)
                except Exception:  # noqa: BLE001 - never lose the report
                    _LOGGER.debug("Cleanup failed", exc_info=True)
            await self._async_notify_user(
                "import_finished_history"
                if result.get("kind") == "history"
                else "import_finished_csv",
                name=self.config.name,
                raw=result.get("raw_samples", 0),
                lts=result.get("lts_samples", 0),
                lts_hours=result.get("lts_hours", 0),
                rows=result.get("csv_rows", 0),
                outside=result.get("outside", 0),
                limit=result.get("limit", 0),
                duration=result.get("duration", 0),
            )
            await self._async_refresh_analysis()

    async def async_discard_file(self, path: Path) -> None:
        """Public cleanup for a copy that never became an import."""
        await self._async_remove_file(path)

    async def _async_remove_file(self, path: Path) -> None:
        """Drop a file the import consumed (the copy of an upload)."""

        def _remove() -> None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                _LOGGER.debug("Could not remove %s", path, exc_info=True)

        await self.hass.async_add_executor_job(_remove)

    async def _async_flush_partial(self) -> None:
        """Persist whatever the import already merged, also when it failed."""
        try:
            await self.data.async_save()
        except Exception:  # noqa: BLE001 - a failed save must not mask the import
            _LOGGER.exception("Could not save the WattMap data")

    async def _async_notify_user(self, key: str, **placeholders: Any) -> None:
        """Show a notification in the language of the instance."""
        from homeassistant.components import persistent_notification  # noqa: PLC0415

        try:
            persistent_notification.async_create(
                self.hass,
                await messages.message(self.hass, key, **placeholders),
                title=await messages.title(self.hass, key),
                notification_id=f"{DOMAIN}_{self.entry.entry_id}",
            )
        except Exception:  # noqa: BLE001 - a notification must never fail the import
            _LOGGER.debug("Could not create the WattMap notification", exc_info=True)

    async def async_export_csv(self) -> tuple[str, str]:
        """Write the CSV and return (path, short-lived download url)."""
        snapshot, filename = self.csv_snapshot()
        path = await backfill.async_export_csv(self, snapshot, filename)
        return path, self.issue_download_url(path)

    @callback
    def csv_snapshot(self) -> tuple[Heatmap, str]:
        """Copy the arrays and build the file name, on the event loop.

        The copy keeps a running sampler from changing the data while the CSV is
        rendered in a worker thread (the same reason the image entity snapshots).
        """
        heatmap = self.data.heatmap
        snapshot = Heatmap.from_arrays(
            heatmap.grid, list(heatmap.maxima), list(heatmap.counts)
        )
        stamp = dt_util.utcnow().strftime("%Y%m%d-%H%M%S")
        # the entry id keeps two entries with the same name apart; without it one
        # entry's download token could serve the other entry's file
        name = (
            f"{backfill.slugify(self.config.name)}-{stamp}-"
            f"{self.entry.entry_id[:8]}.csv"
        )
        return snapshot, name

    def issue_download_url(self, path: str) -> str:
        """Create a ten minute token for the CSV download view of ``path``."""
        self._download_token = secrets.token_hex(16)
        self._download_path = path
        self._download_expires = dt_util.utcnow() + timedelta(minutes=10)
        return (
            f"/api/{DOMAIN}/export/{self.entry.entry_id}"
            f"?token={self._download_token}"
        )

    def download_file(self) -> tuple[bytes, str] | None:
        """Read the exported file the outstanding token points at."""
        if self._download_path is None:
            return None
        path = Path(self._download_path)
        try:
            return path.read_bytes(), path.name
        except OSError:
            _LOGGER.debug("Export file %s is gone", path, exc_info=True)
            return None

    def download_allowed(self, token: str | None) -> bool:
        if not token or not self._download_token or self._download_expires is None:
            return False
        if dt_util.utcnow() > self._download_expires:
            return False
        return secrets.compare_digest(token, self._download_token)

    def reset(self) -> bool:
        if self.import_running:
            # clearing the grid under a running import would silently refill it
            raise backfill.BackfillError("already_running")
        changed = self.data.reset()
        if changed:
            self.async_notify()
        return changed

