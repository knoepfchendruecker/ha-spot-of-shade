"""Runtime object of one Spot of Shade config entry."""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import bounds, export, horizon
from .const import (
    CROP_AUTO,
    DOMAIN,
    ISSUE_SENSOR_MISSING,
    ISSUE_SENSOR_STALE,
    ISSUE_UNSUPPORTED_UNIT,
    SAMPLE_MIN_SPACING,
    SensorHealth,
)
from .data import SpotOfShadeData
from .errors import BackfillError
from .export import Exporter
from .heatmap import Grid
from .importer import Importer
from .model import SpotOfShadeConfig, effective_location
from .sampler import Sampler
from .sampling import format_decimal
from .sunpos import SunPositioner

_LOGGER = logging.getLogger(__name__)

#: how long a live over-limit value keeps its persistent warning alive
LIMIT_WARNING_QUIET = timedelta(hours=24)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


type CardKey = tuple[
    int, int, int, date, tuple[int, int] | None, tuple[int, int] | None
]


class SpotOfShadeRuntime:
    """Sampling, storage, imports and listeners of one PV system."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        config: SpotOfShadeConfig,
        sun: SunPositioner,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.config = config
        self.sun = sun
        self.data = SpotOfShadeData(hass, entry.entry_id, config.grid)
        self.version = "unknown"
        self.imports = Importer(self)
        self._listeners: list[Callable[[], None]] = []
        self._publishers: list[Callable[[], None]] = []
        self._unsubscribers: list[CALLBACK_TYPE] = []
        #: the one-shot cadence analysis; cancelled before the final store save
        self._analysis_task: asyncio.Task[None] | None = None
        #: the card payload cache and the lock that builds it once
        self.card_lock = asyncio.Lock()
        self.card_payload: tuple[CardKey, dict[str, Any]] | None = None
        #: the sun paths for one local day, shared by all card payloads of the day
        self.sun_paths: tuple[date, dict[str, Any]] | None = None
        #: the one-shot listener that waits for the end of the bootstrap
        self._start_unsub: CALLBACK_TYPE | None = None
        self._issues: set[str] = set()
        #: the unit the unsupported_unit issue was raised for, so a change updates
        #: the issue instead of leaving the first unit on display
        self._unsupported_unit: str | None = None
        self._health = SensorHealth.OK
        self._limit_warning_active = False
        self._limit_last_violation: datetime | None = None
        self.notify_failure_logged = False
        self.removing = False
        self.sampler = Sampler(
            sensor=config.power_sensor,
            max_power=config.max_power,
            sun=self.sun.at,
            add=self.data.add_sample,
            on_over_limit=self._live_limit_exceeded,
        )
        self.exporter = Exporter(self)
        #: what the bounds step and the status sensor propose; refreshed at
        #: setup, after an import/reset, and for a live sample that must move
        #: a full or too-small auto window
        self.suggestion: dict[str, object] | None = None
        #: the part of the grid the image shows, refreshed with the suggestion
        self.window: bounds.Window = bounds.Window()
        #: the same window in degrees and cells, for the status sensor
        self.window_info: dict[str, int | bool] | None = None
        #: the measured box the suggestion and the crop were derived from
        self.extent_info: dict[str, object] | None = None
        #: the same box as cells, for the live crop check
        self._extent: bounds.Extent | None = None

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
            # A sensor that died during a Home Assistant downtime must not get a
            # fresh grace period just because its state object survived. The seed
            # therefore uses last_updated, the only timestamp the state carries -
            # though an entity the integration rewrites at startup hands out a
            # fresh one, so a restart still shortens the silence. Persisting
            # last_seen in the store would close that.
            seen = state.last_updated or dt_util.utcnow()
            self.sampler.seed(
                state, min(dt_util.as_utc(seen), dt_util.utcnow())
            )
        self.async_refresh_suggestion()
        if self.hass.state is CoreState.running:
            self._check_issues()
        else:
            # The rest of the bootstrap is still loading integrations (MQTT
            # discovery among them). A source that only appears later would raise
            # a repair the next heartbeat deletes again, so wait for the start.
            self._start_unsub = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._handle_started
            )
        self._analysis_task = self.entry.async_create_background_task(
            self.hass, self.async_refresh_analysis(), name=f"{DOMAIN} analysis"
        )

    async def async_unload(self) -> None:
        if self._start_unsub is not None:
            self._start_unsub()
            self._start_unsub = None
        for unsubscriber in self._unsubscribers:
            unsubscriber()
        self._unsubscribers.clear()
        await self.imports.async_cancel()
        if self._analysis_task is not None:
            # the analysis schedules its own 60 s delayed save; it must not do
            # that after the final save below (the old map would overwrite a
            # copied store, and a removed entry would resurrect its file)
            self._analysis_task.cancel()
            await asyncio.gather(self._analysis_task, return_exceptions=True)
            self._analysis_task = None
        for issue_id in list(self._issues):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        self._issues.clear()
        if self._limit_warning_active:
            from homeassistant.components import persistent_notification

            persistent_notification.async_dismiss(
                self.hass, self._limit_notification_id()
            )
            self._limit_warning_active = False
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

    def add_publisher(self, publisher: Callable[[], None]) -> Callable[[], None]:
        """Register a callback that renders the image without the throttle.

        The image ignores changes for up to 30 seconds while an import is
        running; ``async_publish_image`` is the exception an import uses when it
        has nothing left to merge.
        """
        self._publishers.append(publisher)

        def _remove() -> None:
            if publisher in self._publishers:
                self._publishers.remove(publisher)

        return _remove

    @callback
    def async_publish_image(self) -> None:
        """Let the image show what it has right now."""
        for publisher in list(self._publishers):
            publisher()

    # -- sampling -------------------------------------------------------------
    @callback
    def _async_state_changed(self, _event: Any) -> None:
        self._async_sample()

    @callback
    def _async_interval(self, _now: datetime) -> None:
        self._async_sample()
        self._check_issues()
        self._check_limit_warning()

    @callback
    def _async_sample(self) -> None:
        if not self.sampler.sample(self.hass.states.get(self.config.power_sensor)):
            return
        # crop: auto derives its window from the data, so a measurement outside
        # it would be stored but invisible until the next import or restart.
        # Only here, not in the imports: those refresh at their end, and a check
        # per imported row would re-measure the grid thousands of times.
        position = self.sampler.last_position
        if position is not None and self._window_should_follow(*position):
            # before the notify: the status sensor reads the window on notify
            self.async_refresh_suggestion()
        self.async_notify()

    @callback
    def _window_should_follow(self, azimuth: float, elevation: float) -> bool:
        """Whether a live measurement should move the auto window."""
        if self.config.crop != CROP_AUTO:
            return False
        grid = self.data.grid
        index = grid.cell(azimuth, elevation)
        if index is None:
            return False
        if not self._window_misses(index) and (
            not self._window_is_full() or self._inside_extent(index)
        ):
            # A full window is the one case where "outside the window" cannot
            # happen: a fresh entry and a reset start there, and the crop could
            # never follow live measurements. Then the stored extent is the
            # reference - a sample inside it cannot change the crop either.
            return False
        # measure() looks at the stored (rounded) maximum and ignores cells below
        # its used_threshold(): a dim sample outside the window cannot move the
        # extent and would only repeat the same full-grid measurement
        heatmap = self.data.heatmap
        reference = heatmap.reference
        if reference <= 0:
            # an all-zero map has no measured extent (measure() returns None), so
            # refreshing cannot change the crop - and 0 W is still a measurement
            return False
        return heatmap.maxima[index] >= bounds.used_threshold(reference)

    @callback
    def _window_is_full(self) -> bool:
        """Whether the image shows the whole grid."""
        return self.window.columns is None and self.window.rows is None

    @callback
    def _inside_extent(self, index: int) -> bool:
        """Whether a cell lies inside the measured box of the last refresh."""
        extent = self._extent
        if extent is None:
            return False
        grid = self.data.grid
        row, column = divmod(index, grid.columns)
        first, last = extent.columns
        if not first <= column <= last:
            return False
        first, last = extent.rows
        return first <= row <= last

    @callback
    def _window_misses(self, index: int) -> bool:
        """Whether a cell falls outside the window the image shows."""
        grid = self.data.grid
        row, column = divmod(index, grid.columns)
        if self.window.columns is not None:
            first, last = self.window.columns
            if not first <= column <= last:
                return True
        if self.window.rows is not None:
            first, last = self.window.rows
            if not first <= row <= last:
                return True
        return False

    @property
    def grid(self) -> Grid:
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
    def sensor_health(self) -> SensorHealth:
        """What the configured power sensor currently is."""
        state = self.hass.states.get(self.config.power_sensor)
        if state is None:
            return SensorHealth.MISSING
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return SensorHealth.UNAVAILABLE
        return SensorHealth.OK

    @callback
    def _handle_started(self, _event: Event) -> None:
        """The bootstrap is done; now a missing source is really missing."""
        self._start_unsub = None
        if self.entry.state is not ConfigEntryState.LOADED:
            # the entry failed or was unloaded while starting; issues raised here
            # would belong to a runtime nobody unloads any more
            return
        self._check_issues()

    def _log_health(self, health: SensorHealth) -> None:
        """One line when the sensor is lost, one when it is back.

        Only on the transition: the heartbeat runs every minute, and the status
        sensor already carries the state between the two lines.
        """
        if health is SensorHealth.OK:
            _LOGGER.info("Power sensor %s is available again", self.config.power_sensor)
        elif health is SensorHealth.MISSING:
            _LOGGER.info("Power sensor %s is missing", self.config.power_sensor)
        else:
            _LOGGER.info("Power sensor %s is unavailable", self.config.power_sensor)

    def _limit_notification_id(self) -> str:
        return f"{DOMAIN}_{self.entry.entry_id}_limit"

    @callback
    def _live_limit_exceeded(self, watt: float) -> None:
        """Start or refresh the one persistent warning for live over-limit values."""
        self._limit_last_violation = dt_util.utcnow()
        if self._limit_warning_active:
            return
        self._limit_warning_active = True
        _LOGGER.warning(
            "Power sensor %s reported %.1f W above max_power %d W; values above "
            "the limit are discarded",
            self.config.power_sensor,
            watt,
            self.config.max_power,
        )
        self.entry.async_create_background_task(
            self.hass,
            self._async_show_limit_warning(watt),
            name=f"{DOMAIN} limit warning",
        )

    async def _async_show_limit_warning(self, watt: float) -> None:
        from homeassistant.components import persistent_notification

        from . import messages

        placeholders = {
            "name": self.config.name,
            "entity": self.config.power_sensor,
            "limit": str(self.config.max_power),
            "value": format_decimal(watt, self.hass.config.language),
        }
        try:
            title = await messages.title(self.hass, "value_over_limit", **placeholders)
            body = await messages.message(self.hass, "value_over_limit", **placeholders)
            persistent_notification.async_create(
                self.hass,
                body,
                title=title,
                notification_id=self._limit_notification_id(),
            )
        except Exception:
            _LOGGER.warning(
                "Could not create the Spot of Shade limit notification", exc_info=True
            )

    @callback
    def _check_limit_warning(self) -> None:
        if not self._limit_warning_active or self._limit_last_violation is None:
            return
        if dt_util.utcnow() - self._limit_last_violation < LIMIT_WARNING_QUIET:
            return
        from homeassistant.components import persistent_notification

        self._limit_warning_active = False
        persistent_notification.async_dismiss(
            self.hass, self._limit_notification_id()
        )

    @callback
    def _check_issues(self) -> None:
        """Health and repair issues run on the 60 s heartbeat, not per event.

        A sensor that disappears mid-interval shows up in the status attribute a
        moment later; moving this into the state listener would duplicate the
        evaluation for every measurement.
        """
        if self.hass.state is not CoreState.running:
            # bootstrap (and `starting`): other integrations are still loading
            # their entities; `is_running` would already be true there
            return
        health = self.sensor_health()
        if health != self._health:
            # the status sensor derives its state from this, so tell the entities
            # even when no measurement arrives
            self._log_health(health)
            self._health = health
            self.async_notify()
        self._async_set_issue(
            ISSUE_SENSOR_MISSING, health is SensorHealth.MISSING
        )
        unit = self.sampler.unsupported_unit
        if unit != self._unsupported_unit:
            # the issue id stays, the placeholder changes: delete and re-raise
            self._async_set_issue(ISSUE_UNSUPPORTED_UNIT, False)
            self._unsupported_unit = unit
        self._async_set_issue(
            ISSUE_UNSUPPORTED_UNIT, unit is not None, unit=unit or "-"
        )
        # Health of the *sensor*, not of the heatmap: a reset must not hide a
        # sensor that has been silent for days, and a sensor that never produced
        # an accepted sample must still be reported.
        seen = self.sampler.last_seen or self.data.last_sample_at
        hours = self.config.stale_after
        stale = (
            hours > 0
            and seen is not None
            and dt_util.utcnow() - seen > timedelta(hours=hours)
        )
        # A quiet source is often normal - an idle battery, a dark spell - so this
        # is a warning, and how long is acceptable is the entry's own choice.
        self._async_set_issue(
            ISSUE_SENSOR_STALE,
            stale,
            severity=ir.IssueSeverity.WARNING,
            hours=str(hours),
        )

    @callback
    def _async_set_issue(
        self,
        key: str,
        active: bool,
        *,
        severity: ir.IssueSeverity = ir.IssueSeverity.ERROR,
        **extra: str,
    ) -> None:
        issue_id = f"{key}_{self.entry.entry_id}"
        if active and issue_id not in self._issues:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=severity,
                translation_key=key,
                translation_placeholders={
                    "name": self.config.name,
                    "entity": self.config.power_sensor,
                    **extra,
                },
            )
            self._issues.add(issue_id)
        elif not active and issue_id in self._issues:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            self._issues.discard(issue_id)

    # -- analysis -------------------------------------------------------------
    async def async_refresh_analysis(self) -> None:
        from .analysis import async_analyze

        try:
            analysis = await async_analyze(self.hass, self.config)
        except Exception:
            _LOGGER.debug("Sampling analysis failed", exc_info=True)
            return
        if analysis is None:
            return
        self.data.record_analysis(analysis.summary())
        before = self.window
        self.async_refresh_suggestion()
        if self.window != before:
            # the analysis can crop the picture without changing a pixel; the
            # image listener only rotates its token on a version bump
            self.data.pixel_version += 1
        self.async_notify()

    @callback
    def async_refresh_suggestion(self) -> None:
        """Recompute the bounds suggestion from the stored measurements.

        Coarse on purpose: it runs at setup, after an import/reset, and for a
        live sample that must move the auto window (a full window only follows a
        sample outside the stored extent).  Measuring walks the maxima twice with
        plain arithmetic and no await - 65 160 cells at bin 1, a few milliseconds
        - so it stays on the event loop; the expensive part (rendering the PNG)
        snapshots into an executor already.
        """
        extent = bounds.measure(self.data.heatmap)
        self._extent = extent
        self.extent_info = None if extent is None else extent.as_dict()
        # the same rule as the observer: a freshly created entry carries no
        # location, and without one the sun path is unknown
        latitude, _longitude, _source = effective_location(self.hass, self.config)
        self.suggestion = bounds.suggest(
            latitude=latitude, extent=extent, grid=self.data.grid
        ).as_dict()
        self.window = bounds.window_for(
            self.config.crop,
            extent=extent,
            latitude=latitude,
            grid=self.data.grid,
            manual={
                "azimuth_min": self.config.crop_azimuth_min,
                "azimuth_max": self.config.crop_azimuth_max,
                "elevation_min": self.config.crop_elevation_min,
                "elevation_max": self.config.crop_elevation_max,
            },
        )
        self.window_info = bounds.window_details(self.data.grid, self.window)

    # -- imports --------------------------------------------------------------
    @property
    def import_running(self) -> bool:
        """Whether an import task is still running."""
        return self.imports.running

    @property
    def progress(self) -> dict[str, Any] | None:
        """What the running import last reported."""
        return self.imports.progress

    async def start_import_history(
        self,
        start: datetime,
        end: datetime | None = None,
        include_lts: bool = True,
        spread_hours: bool = True,
        fill_only: bool = True,
        reset_first: bool = False,
    ) -> None:
        await self.imports.async_start_history(
            start,
            end,
            include_lts=include_lts,
            spread_hours=spread_hours,
            fill_only=fill_only,
            reset_first=reset_first,
        )

    async def start_import_csv(
        self,
        path: Path,
        *,
        cleanup: bool = False,
        reset_first: bool = False,
        spread_gaps: bool = False,
        fill_only: bool = True,
    ) -> None:
        await self.imports.start_csv(
            path,
            cleanup=cleanup,
            reset_first=reset_first,
            spread_gaps=spread_gaps,
            fill_only=fill_only,
        )

    async def async_discard_file(self, path: Path) -> None:
        """Public cleanup for a copy that never became an import."""
        await self.imports.async_discard_file(path)

    async def async_export_csv(
        self, destination: Path | None = None
    ) -> tuple[str, str]:
        """Write the CSV and return (path, short-lived download url).

        Without a destination the export gets a timestamped, unique name; a
        caller that passes one wants a fixed file an automation can read.
        """
        return await self.exporter.async_export_csv(destination)

    async def async_export_horizon(
        self,
        compare: Path | None = None,
        *,
        destination: Path | None = None,
        # fractions (0.25), not percent: the service layer converts
        share: float = horizon.THRESHOLD_SHARE,
        peak: float = horizon.PEAK_SHARE,
    ) -> dict[str, Any]:
        """Estimate a horizon from the measurements and write it.

        The default name carries no entry id: the file is meant to sit at a fixed
        path that a forecast reads, so overwriting it in place is the point.

        A percent where a fraction belongs does **not** surface as an error: the
        estimate would report "never" everywhere and the all-90 file would be
        written over the one a forecast reads. So the range is checked here, for
        the direct caller the service schema cannot see.
        """
        if not 0 < share <= 1:
            raise ValueError(
                f"share is a fraction, not percent: {share!r} is outside (0, 1]"
            )
        if not 0 <= peak <= 1:
            raise ValueError(
                f"peak is a fraction, not percent: {peak!r} is outside [0, 1]"
            )
        snapshot = export.copy_heatmap(self.data.heatmap)
        compare_text = None
        if compare is not None:
            try:
                compare_text = await self.hass.async_add_executor_job(
                    _read_text, compare
                )
            except OSError as err:
                raise BackfillError("file_unreadable") from err
        target = destination or export.default_horizon_path(
            self.hass, self.config.name
        )
        latitude, _longitude, _source = effective_location(self.hass, self.config)
        summary, payload = await self.hass.async_add_executor_job(
            functools.partial(
                export.write_horizon,
                snapshot,
                target,
                share=share,
                peak=peak,
                compare_text=compare_text,
                ignore_above=float(bounds.sun_top(latitude)),
            )
        )
        if not summary:
            raise BackfillError("horizon_empty")
        summary["url"] = self.exporter.issue_ticket(
            payload, target.name, content_type="text/plain"
        ).url(self.entry.entry_id)
        return summary

    def export_ticket(self, token: str | None) -> export.DownloadTicket | None:
        """The ticket a token still unlocks, or None.

        The ticket carries the bytes it was issued for, so reading it cannot be
        overtaken by a newer export.
        """
        return self.exporter.ticket_for(token)

    @callback
    def async_skip_standing_value(self) -> None:
        """Mark the value currently in the entity as handled.

        A reset empties the map, and the same rule as at setup applies: the value
        already there is not a measurement of the fresh map. The CSV import with
        ``reset_first`` resets on the data layer and calls this too.
        """
        self.sampler.skip(self.hass.states.get(self.config.power_sensor))

    def reset(self) -> bool:
        if self.import_running:
            # clearing the grid under a running import would silently refill it
            raise BackfillError("already_running")
        changed = self.data.reset()
        # the value standing in the entity right now is not the first measurement
        # of the fresh map - it can be much older than the reset
        self.async_skip_standing_value()
        if changed:
            self.async_refresh_suggestion()
            self.async_notify()
        return changed

