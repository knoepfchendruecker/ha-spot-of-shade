"""One import at a time: recorder history or a CSV file.

An import is a long task with its own bookkeeping: the progress a user sees, the
task that may be cancelled on unload, the temporary upload copy that is removed
whatever the outcome and the notification that reports the outcome.  Keeping
that in one object means the runtime does not need to know how an import works,
only that one may be running.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback

from . import backfill, messages, recorder
from .const import DOMAIN
from .errors import BackfillError
from .heatmap import round_half_away
from .stats import CsvCounts, LtsCounts, RawCounts

if TYPE_CHECKING:
    from .runtime import SpotOfShadeRuntime

_LOGGER = logging.getLogger(__name__)


class Importer:
    """The single import slot of one config entry."""

    def __init__(self, runtime: SpotOfShadeRuntime) -> None:
        self._runtime = runtime
        self.task: asyncio.Task[Any] | None = None
        self.progress: dict[str, Any] | None = None
        #: True from the guard to the created task. Without it, the ``await``
        #: that validates the unit leaves a window in which a second caller
        #: finds no task and starts a second import next to the first.
        self._starting = False
        #: true from the moment an import takes the slot until its final
        #: notification; keeps the status sensor on "importing" even while the
        #: task is not assigned yet or is only doing its postprocessing
        self._active = False
        #: set once the task is done before its last status notification; the
        #: task object itself is still running during that notification
        self._finished = False
        #: set by async_cancel: nothing may start or reset after an unload or a
        #: removal, even when the caller is still waiting for the unit
        self._closed = False

    @property
    def running(self) -> bool:
        return (
            self._starting
            or self._active
            or (
                self.task is not None
                and not self.task.done()
                and not self._finished
            )
        )

    async def async_start_history(
        self,
        start: datetime,
        end: datetime | None = None,
        include_lts: bool = True,
        spread_hours: bool = True,
        fill_only: bool = True,
        reset_first: bool = False,
    ) -> None:
        runtime = self._runtime
        if self._closed or runtime.removing:
            raise BackfillError(
                "entry_not_loaded", entry_id=runtime.entry.entry_id
            )
        if self.running:
            raise BackfillError("already_running")
        # Validate before touching anything: a refused import must not leave an
        # empty heatmap behind. The unit check is the authoritative one, so a
        # unitless sensor without statistics still fails before the reset.
        self._starting = True
        self._active = True
        self._finished = False
        try:
            start, end = recorder.validate_import_window(runtime.hass, start, end)
            unit = await recorder.async_unit_factor(
                runtime.hass, runtime.config.power_sensor
            )
        except BaseException:
            self._starting = False
            self._active = False
            raise
        # everything from here to the created task is synchronous, so the slot
        # cannot be taken twice. reset() would ask running, so the importer
        # marks its own reset as internal.
        self._starting = False
        if self._closed or runtime.removing:
            # the entry was unloaded or removed while the unit was resolved: a
            # reset or a task now would resurrect data and the store file
            self._active = False
            raise BackfillError(
                "entry_not_loaded", entry_id=runtime.entry.entry_id
            )
        try:
            if reset_first:
                # Drop what is there, so maxima from a coarser grid cannot survive
                # as brighter cells in a finer one.
                runtime.reset(from_import=True)
            self.progress = {"phase": "queued", "source": "history"}
            runtime.async_notify()
            self.task = runtime.entry.async_create_background_task(
                runtime.hass,
                self._async_run(
                    backfill.async_import_history(
                        runtime,
                        start=start,
                        end=end,
                        include_lts=include_lts,
                        spread_hours=spread_hours,
                        fill_only=fill_only,
                        progress=self._async_progress,
                        unit=unit,
                    )
                ),
                name=f"{DOMAIN} import history",
            )
        except BaseException:
            self._active = False
            raise

    async def start_csv(
        self,
        path: Path,
        *,
        cleanup: bool = False,
        reset_first: bool = False,
        spread_gaps: bool = False,
        fill_only: bool = True,
    ) -> None:
        """Start a CSV import.

        ``cleanup`` removes the file after the import, whether it succeeded,
        failed or was cancelled; the upload flow uses it for the temporary copy
        it made, so no leftovers stay behind. ``reset_first`` empties the heatmap
        before merging, which is the way to get a clean picture from one file.
        ``spread_gaps`` fills the arc between two timestamped rows;
        ``fill_only`` keeps that estimate out of cells that already hold data.
        """
        runtime = self._runtime
        if self._closed or runtime.removing:
            raise BackfillError(
                "entry_not_loaded", entry_id=runtime.entry.entry_id
            )
        if self.running:
            raise BackfillError("already_running")
        # The stat is the first await between the guard and the task. Take the
        # start slot and re-check the closed flag afterwards, exactly like the
        # history path: otherwise two callers can both start, or an unload during
        # the stat can still create an import.
        self._starting = True
        self._active = True
        self._finished = False
        try:
            # a fast UX guard only; the authoritative check (readable, at least
            # one row) happens in the task before anything is reset
            exists = await runtime.hass.async_add_executor_job(path.exists)
        except OSError as err:
            self._starting = False
            self._active = False
            raise BackfillError("file_unreadable", path=str(path)) from err
        except BaseException:
            self._starting = False
            self._active = False
            raise
        self._starting = False
        if self._closed or runtime.removing:
            # the entry was unloaded or removed while the path was checked
            self._active = False
            raise BackfillError(
                "entry_not_loaded", entry_id=runtime.entry.entry_id
            )
        if not exists:
            self._active = False
            raise BackfillError("file_missing", path=str(path))
        try:
            self.progress = {"phase": "queued", "source": "csv"}
            runtime.async_notify()
            self.task = runtime.entry.async_create_background_task(
                runtime.hass,
                self._async_run(
                    backfill.async_import_csv(
                        runtime,
                        path,
                        progress=self._async_progress,
                        reset_first=reset_first,
                        spread_gaps=spread_gaps,
                        fill_only=fill_only,
                    ),
                    cleanup_path=path if cleanup else None,
                ),
                name=f"{DOMAIN} import csv",
            )
        except BaseException:
            self._active = False
            raise

    async def async_cancel(self) -> None:
        """Stop a running import and wait until it has flushed.

        Sets the closed flag first: an import that is still resolving its unit
        has no task yet, and without the flag it would create one after the entry
        is gone.
        """
        self._closed = True
        if self.task is None or self.task.done():
            return
        self.task.cancel()
        try:
            await self.task
        except asyncio.CancelledError:
            pass
        except Exception:
            _LOGGER.debug("Import task failed during unload", exc_info=True)

    @callback
    def _async_progress(self, payload: dict[str, Any]) -> None:
        self.progress = payload
        self._runtime.async_notify()

    async def _async_run(
        self, coroutine: Any, cleanup_path: Path | None = None
    ) -> None:
        """Run the import and remove a temporary upload copy in every outcome."""
        success = False
        try:
            success = await self._async_run_inner(coroutine)
        finally:
            try:
                if cleanup_path is not None:
                    try:
                        await self._async_remove_file(cleanup_path)
                    except Exception:
                        _LOGGER.debug("Cleanup failed", exc_info=True)
            finally:
                self._active = False
                self._finished = True
                if success:
                    self.progress = None
                self._runtime.async_notify()

    async def _async_run_inner(self, coroutine: Any) -> bool:
        runtime = self._runtime
        try:
            await coroutine
        except asyncio.CancelledError:
            self.progress = {"phase": "cancelled"}
            runtime.async_notify()
            await self._async_flush_partial()
            # a cancelled import may already have reset or merged the map; the
            # window must not keep describing the data from before it
            runtime.async_refresh_suggestion()
            runtime.async_publish_image()
            raise
        except Exception as err:
            _LOGGER.exception("Spot of Shade import failed")
            key = getattr(err, "translation_key", None) or "unknown_error"
            self.progress = {"phase": "failed", "error": key}
            runtime.async_notify()
            await self._async_flush_partial()
            # a failed import may still have merged cells before it broke
            runtime.async_refresh_suggestion()
            runtime.async_publish_image()
            await self.async_notify_user(
                "import_failed",
                name=runtime.config.name,
                body=await messages.exception(
                    runtime.hass, key, **getattr(err, "placeholders", {})
                ),
            )
            return False
        else:
            record = runtime.data.stats.last_import
            # keep the finished progress payload while the postprocessing
            # (flush, notification, analysis) still runs; _async_run clears it
            # only together with the final notification
            await self._async_flush_partial()
            # not through the analysis: that one may return None or fail, and the
            # data changed either way.  Before the notify, so a listener already
            # sees the new window (reset() and the analysis do it in this order).
            runtime.async_refresh_suggestion()
            runtime.async_notify()
            runtime.async_publish_image()
            history = record is not None and record.is_history
            if history:
                raw_counts = (record.raw if record else None) or RawCounts()
                lts_counts = (record.lts if record else None) or LtsCounts()
                await self.async_notify_user(
                    "import_finished_history",
                    name=runtime.config.name,
                    raw_usable=raw_counts.usable,
                    raw_merged=raw_counts.merged,
                    raw_outside=raw_counts.outside,
                    raw_limit=raw_counts.limit,
                    raw_unusable=raw_counts.unusable,
                    lts_values=lts_counts.values,
                    lts_hours=lts_counts.hours_written,
                    lts_cells=lts_counts.cells_written,
                    lts_filled=lts_counts.filled_skipped,
                    lts_outside=lts_counts.outside,
                    lts_limit=lts_counts.limit,
                    lts_unusable=lts_counts.unusable,
                    duration=str(round_half_away(record.duration if record else 0.0)),
                )
            else:
                csv_counts = (record.csv if record else None) or CsvCounts()
                await self.async_notify_user(
                    "import_finished_csv",
                    name=runtime.config.name,
                    csv_rows=csv_counts.rows_parsed,
                    csv_derived=csv_counts.rows_derived,
                    csv_cells=csv_counts.cells_written,
                    csv_spread=csv_counts.spread_cells,
                    csv_outside=csv_counts.outside,
                    csv_limit=csv_counts.limit,
                    csv_unusable=csv_counts.unusable,
                    duration=str(round_half_away(record.duration if record else 0.0)),
                )
            await runtime.async_refresh_analysis()
            return True

    async def async_discard_file(self, path: Path) -> None:
        """Public cleanup for a copy that never became an import."""
        await self._async_remove_file(path)

    async def _async_remove_file(self, path: Path) -> None:
        """Drop the copy of an upload the import consumed."""

        def _remove() -> None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                _LOGGER.debug("Could not remove %s", path, exc_info=True)

        await self._runtime.hass.async_add_executor_job(_remove)

    async def _async_flush_partial(self) -> None:
        """Persist whatever the import already merged, also when it failed."""
        try:
            await self._runtime.data.async_save()
        except Exception:
            _LOGGER.exception("Could not save the Spot of Shade data")

    async def async_notify_user(
        self, key: str, *, body: str | None = None, **placeholders: Any
    ) -> None:
        """Show a notification in the language of the instance.

        ``body`` replaces the translated message: a failure hands the exception's
        own sentence over, so the notification text is not prose inside a
        placeholder.
        """
        from homeassistant.components import persistent_notification

        runtime = self._runtime
        try:
            persistent_notification.async_create(
                runtime.hass,
                body
                if body is not None
                else await messages.message(runtime.hass, key, **placeholders),
                title=await messages.title(runtime.hass, key, **placeholders),
                notification_id=f"{DOMAIN}_{runtime.entry.entry_id}",
            )
        except Exception:
            if not runtime.notify_failure_logged:
                runtime.notify_failure_logged = True
                _LOGGER.warning(
                    "Could not create the Spot of Shade notification for %s",
                    runtime.config.name,
                    exc_info=True,
                )
