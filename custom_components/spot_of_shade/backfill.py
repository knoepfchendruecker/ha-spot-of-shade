"""The import pipeline: recorder states, long term statistics, CSV files.

Three sources, tried in this order per time window:

1. the raw state history of the power sensor (exact timestamps, but limited by
   the recorder's ``purge_keep_days``),
2. the hourly long term statistics (available forever, but each value is an
   aggregation of a whole hour, so the position is smeared by up to +-7.5°),
3. a CSV file uploaded by the user (azimuth, elevation, watt per line).

All sources merge into the same heatmap with "maximum wins", so an import can
be repeated safely. Reading the recorder itself lives in ``recorder.py``.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as dt_time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .csvimport import Row, parse_rows
from .errors import BackfillError
from .heatmap import Grid
from .merge import Ingest, classify_measurement
from .planning import CachedSun, HourPlan, SpanPlan, plan_hour, plan_span
from .recorder import (
    UNUSABLE_STATES,
    async_raw_states,
    async_statistics,
    async_unit_factor,
    chunk_ranges,
    state_watts,
    statistics_point,
    validate_import_window,
)
from .stats import (
    CsvCounts,
    ImportRecord,
    ImportWindow,
    LtsCounts,
    RawCounts,
    RowTimes,
)
from .values import state_timestamp, state_value

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .runtime import SpotOfShadeRuntime

_LOGGER = logging.getLogger(__name__)

PROGRESS_MIN_INTERVAL = 0.4
#: seconds one planning batch spends in the executor before its plan is applied
#: on the event loop. The loop is free while the worker plans; this bounds how
#: long one batch can delay progress updates and how much work a cancelled
#: import still finishes in the background.
PLAN_BUDGET = 0.05
#: hard row ceiling per planning batch so a fast row cannot grow a batch without
#: bound (and a frozen clock still yields)
PLAN_BATCH_ROWS = 512


def parse_start(value: Any, time_zone: tzinfo | None = None) -> datetime:
    """Turn a date, datetime or ISO string into an aware datetime.

    A plain date means midnight at the start of that day in ``time_zone`` (the
    instance's local time zone); an explicit timestamp keeps its own zone. A
    naive timestamp is read as UTC, and without a zone a date falls back to UTC
    for callers that have no Home Assistant time zone.
    """
    if value is None:
        raise ValueError("no start date given")
    zone = time_zone or UTC
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return dt_util.as_utc(value)
    if isinstance(value, date):
        return dt_util.as_utc(datetime.combine(value, dt_time.min, tzinfo=zone))
    if isinstance(value, str):
        parsed_date = dt_util.parse_date(value)
        if parsed_date is not None:
            return dt_util.as_utc(
                datetime.combine(parsed_date, dt_time.min, tzinfo=zone)
            )
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return dt_util.as_utc(parsed)
    raise ValueError(f"cannot parse start {value!r}")


def slugify(value: str) -> str:
    characters = [
        character if (character.isalnum() or character in "-_") else "-"
        for character in value.strip().lower()
    ]
    slug = "".join(characters).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "spot-of-shade"


def _hour_bucket(moment: datetime) -> datetime:
    """Start of the UTC hour a point in time belongs to."""
    return moment.replace(minute=0, second=0, microsecond=0)


def _intersecting_hours(start: datetime, end: datetime) -> set[datetime]:
    """UTC hour buckets a chunk touches, including partial ones at its edges."""
    hours = {_hour_bucket(start)}
    moment = _hour_bucket(start) + timedelta(hours=1)
    while moment < end:
        hours.add(moment)
        moment += timedelta(hours=1)
    return hours


class _Progress:
    """Throttled progress reporting towards the status sensor."""

    def __init__(
        self,
        report: Callable[[dict[str, Any]], None] | None,
        total: int,
        source: str,
    ) -> None:
        self._report = report
        self._total = total
        self._source = source
        self._last = 0.0
        self.payload: dict[str, Any] = {
            "phase": source,
            "source": source,
            "processed": 0,
            "total": total,
            "raw_samples": 0,
            "lts_samples": 0,
            "csv_rows": 0,
            "started": dt_util.utcnow().isoformat(),
        }

    def update(self, *, processed: int | None = None, force: bool = False) -> None:
        if processed is not None:
            self.payload["processed"] = processed
        self.payload["updated"] = dt_util.utcnow().isoformat()
        now = time.monotonic()
        if not force and now - self._last < PROGRESS_MIN_INTERVAL:
            return
        self._last = now
        if self._report is not None:
            self._report(dict(self.payload))


@dataclass(frozen=True, slots=True)
class CsvOp:
    """One parsed CSV row and the planned spread arc it is merged with."""

    row: Row
    until: datetime | None
    plan: SpanPlan | None


@dataclass(frozen=True, slots=True)
class CsvBatch:
    """Rows planned in one executor call; ``exhausted`` marks the file's end."""

    ops: list[CsvOp]
    exhausted: bool


class CsvPlanner:
    """Parse and plan a CSV import in bounded batches (run in the executor).

    The parser, the one-row lookahead for ``spread_gaps`` and the sun walks all
    stay off the event loop. Only ``next_batch`` touches the generator, and the
    caller awaits one call at a time, so batches never overlap.
    """

    def __init__(
        self,
        text: str,
        grid: Grid,
        sun: Callable[[datetime], tuple[float, float]],
        *,
        spread_gaps: bool,
        budget: float = PLAN_BUDGET,
        max_rows: int = PLAN_BATCH_ROWS,
    ) -> None:
        self._text = text
        self._grid = grid
        self._sun = CachedSun(sun)
        self._spread_gaps = spread_gaps
        self._budget = budget
        self._max_rows = max_rows
        self._parsed: Iterator[Row] | None = None
        self._pending: Row | None = None

    def _op(self, row: Row, until: datetime | None) -> CsvOp:
        plan = None
        if row.at is not None and not row.is_positional:
            plan = plan_span(self._grid, self._sun, row.at, until, row.watt)
        return CsvOp(row=row, until=until, plan=plan)

    def next_batch(self) -> CsvBatch:
        """Return up to the batch limits worth of rows, in merge order."""
        if self._parsed is None:
            self._parsed = parse_rows(self._text)
        self._sun.clear()
        started = time.monotonic()
        ops: list[CsvOp] = []
        while True:
            if ops and (
                len(ops) >= self._max_rows
                or time.monotonic() - started >= self._budget
            ):
                return CsvBatch(ops=ops, exhausted=False)
            try:
                row = next(self._parsed)
            except StopIteration:
                if self._pending is not None:
                    pending = self._pending
                    self._pending = None
                    ops.append(self._op(pending, None))
                return CsvBatch(ops=ops, exhausted=True)
            if self._pending is not None:
                pending = self._pending
                self._pending = None
                ops.append(self._op(pending, row.at))
            if self._spread_gaps and row.at is not None and not row.is_positional:
                self._pending = row
            else:
                ops.append(self._op(row, None))


@dataclass(frozen=True, slots=True)
class RawRowPlan:
    """A recorder row reduced to a merge or a skip verdict."""

    verdict: str
    stamp: datetime | None = None
    watt: float = 0.0
    azimuth: float = 0.0
    elevation: float = 0.0


def _plan_raw_batch(
    rows: Sequence[Any],
    index: int,
    chunk_start: datetime,
    chunk_end: datetime,
    grid: Grid,
    sun: Callable[[datetime], tuple[float, float]],
    max_power: int,
) -> tuple[list[RawRowPlan], int]:
    """Plan the next batch of raw recorder rows off the event loop."""
    plans: list[RawRowPlan] = []
    started = time.monotonic()
    cached_sun = CachedSun(sun)
    while index < len(rows):
        if plans and (
            len(plans) >= PLAN_BATCH_ROWS
            or time.monotonic() - started >= PLAN_BUDGET
        ):
            break
        row = rows[index]
        index += 1
        if state_value(row) in UNUSABLE_STATES:
            plans.append(RawRowPlan("unusable"))
            continue
        stamp = state_timestamp(row)
        if stamp is None or not chunk_start <= stamp < chunk_end:
            plans.append(RawRowPlan("unusable"))
            continue
        watt = state_watts(row)
        if watt is None:
            plans.append(RawRowPlan("unusable"))
            continue
        azimuth, elevation = cached_sun(stamp)
        verdict = classify_measurement(grid, max_power, azimuth, elevation, watt)
        plans.append(
            RawRowPlan(
                verdict=verdict,
                stamp=stamp,
                watt=watt,
                azimuth=azimuth,
                elevation=elevation,
            )
        )
    return plans, index


@dataclass(frozen=True, slots=True)
class StatsRowPlan:
    """One statistics row reduced to its bucket value and planned hour."""

    bucket: datetime
    watt: float
    plan: HourPlan


def _plan_stats_batch(
    rows: Sequence[dict[str, Any]],
    index: int,
    grid: Grid,
    sun: Callable[[datetime], tuple[float, float]],
    unit: float,
    spread: bool,
    hours_with_raw: frozenset[datetime],
) -> tuple[list[StatsRowPlan | None], int]:
    """Plan the next batch of hourly statistics rows off the event loop.

    Buckets whose hour already has raw history are dropped before their arc is
    walked: the merge would skip them anyway.
    """
    plans: list[StatsRowPlan | None] = []
    started = time.monotonic()
    cached_sun = CachedSun(sun)
    consumed = 0
    while index < len(rows):
        if consumed and (
            consumed >= PLAN_BATCH_ROWS
            or time.monotonic() - started >= PLAN_BUDGET
        ):
            break
        row = rows[index]
        index += 1
        consumed += 1
        point = statistics_point(row)
        if point is None:
            plans.append(None)
            continue
        stamp, value = point
        bucket = _hour_bucket(stamp)
        if bucket in hours_with_raw:
            continue
        watt = value * unit
        plan = plan_hour(grid, cached_sun, bucket, spread=spread)
        plans.append(StatsRowPlan(bucket=bucket, watt=watt, plan=plan))
    return plans, index


def _filled(runtime: SpotOfShadeRuntime) -> Callable[[int], bool]:
    """Whether a cell already holds data.

    Reads the live arrays: a reset replaces them, and the import that resets
    builds its ingest before it does so.
    """
    return lambda cell: bool(runtime.data.heatmap.counts[cell])


async def async_import_history(
    runtime: SpotOfShadeRuntime,
    *,
    start: datetime,
    end: datetime | None = None,
    include_lts: bool = True,
    spread_hours: bool = True,
    fill_only: bool = True,
    progress: Callable[[dict[str, Any]], None] | None = None,
    unit: float | None = None,
) -> dict[str, Any]:
    """Import recorder history and, where missing, long term statistics."""
    hass = runtime.hass
    start, end = validate_import_window(hass, start, end)
    sensor = runtime.config.power_sensor
    ingest = Ingest(
        grid=runtime.grid,
        sun=runtime.sun.at,
        add=runtime.add_measurement,
        estimate_add=runtime.add_estimate,
        max_power=runtime.config.max_power,
        filled=_filled(runtime) if fill_only else None,
    )
    if unit is None:
        unit = await async_unit_factor(hass, sensor)
    chunks = list(chunk_ranges(start, end))
    tracker = _Progress(progress, len(chunks), "history")
    tracker.update(force=True)

    raw_usable = 0
    raw_merged = 0
    raw_outside = 0
    raw_limit = 0
    raw_unusable = 0
    lts_values = 0
    lts_cells = 0
    lts_filled_skipped = 0
    lts_outside = 0
    lts_limit = 0
    lts_unusable = 0
    lts_hours: set[datetime] = set()
    began = time.monotonic()

    for index, (chunk_start, chunk_end) in enumerate(chunks, start=1):
        rows = await async_raw_states(hass, sensor, chunk_start, chunk_end)
        hours_with_raw: set[datetime] = set()
        position = 0
        while position < len(rows):
            raw_plans, position = await hass.async_add_executor_job(
                _plan_raw_batch,
                rows,
                position,
                chunk_start,
                chunk_end,
                runtime.grid,
                runtime.sun.at,
                runtime.config.max_power,
            )
            for plan in raw_plans:
                if plan.verdict == "unusable" or plan.stamp is None:
                    raw_unusable += 1
                    continue
                stamp = plan.stamp
                raw_usable += 1
                # the hour has raw history, usable or not: an over-limit or
                # out-of-bounds value must not let the hourly statistics in, or
                # the same hour would be counted twice and painted from two sources
                hours_with_raw.add(_hour_bucket(stamp))
                if plan.verdict == "outside":
                    raw_outside += 1
                elif plan.verdict == "limit":
                    raw_limit += 1
                elif ingest.merge_raw_measurement(
                    plan.azimuth, plan.elevation, plan.watt, at=stamp
                ):
                    raw_merged += 1
                else:
                    raw_unusable += 1

        # Statistics only fill the hours the recorder no longer holds (a day is
        # usually partly retained at the purge boundary).
        if include_lts and _intersecting_hours(chunk_start, chunk_end) - hours_with_raw:
            statistics = await async_statistics(hass, sensor, chunk_start, chunk_end)
            position = 0
            while position < len(statistics):
                stat_plans, position = await hass.async_add_executor_job(
                    _plan_stats_batch,
                    statistics,
                    position,
                    runtime.grid,
                    runtime.sun.at,
                    unit,
                    spread_hours,
                    frozenset(hours_with_raw),
                )
                for item in stat_plans:
                    if item is None:
                        lts_unusable += 1
                        continue
                    bucket = item.bucket
                    lts_values += 1
                    written, verdict, skipped = ingest.merge_hour(
                        bucket, item.watt, spread=spread_hours, plan=item.plan
                    )
                    lts_filled_skipped += skipped
                    if written:
                        lts_cells += written
                        lts_hours.add(bucket)
                    elif verdict == "limit":
                        lts_limit += 1
                    elif verdict == "outside":
                        lts_outside += 1

        tracker.payload.update(
            {
                "raw_samples": raw_merged,
                "lts_samples": lts_cells,
                "outside": raw_outside + lts_outside,
                "limit": raw_limit + lts_limit,
                "current": chunk_end.isoformat(),
            }
        )
        tracker.update(processed=index)

    record = ImportRecord(
        kind="history",
        window=ImportWindow(start=start.isoformat(), end=end.isoformat()),
        include_lts=include_lts,
        spread_hours=spread_hours,
        fill_only=fill_only,
        raw=RawCounts(
            usable=raw_usable,
            merged=raw_merged,
            outside=raw_outside,
            limit=raw_limit,
            unusable=raw_unusable,
        ),
        lts=LtsCounts(
            values=lts_values,
            hours_written=len(lts_hours),
            cells_written=lts_cells,
            filled_skipped=lts_filled_skipped,
            outside=lts_outside,
            limit=lts_limit,
            unusable=lts_unusable,
        ),
        duration=round(time.monotonic() - began, 1),
        finished=dt_util.utcnow().isoformat(),
    )
    runtime.data.record_import(record)
    tracker.payload.update({"phase": "done", "processed": len(chunks)})
    tracker.update(force=True)
    return record.to_dict()


async def async_import_csv(
    runtime: SpotOfShadeRuntime,
    path: Path,
    *,
    progress: Callable[[dict[str, Any]], None] | None = None,
    reset_first: bool = False,
    spread_gaps: bool = False,
    fill_only: bool = True,
) -> dict[str, Any]:
    """Merge a CSV file with azimuth, elevation and watt per line.

    A row of ``timestamp, watt`` is placed at the sun position of that moment -
    that is what a one-column export from a time series database looks like.
    ``spread_gaps`` lets such a value fill the arc up to the next sample (at most an
    hour), which turns hourly exports into a band instead of dots.
    ``fill_only`` keeps both estimates out of cells that already hold data, so a
    finer measurement is never raised by a coarser estimate.
    ``reset_first`` empties the heatmap only once the file has been read and at
    least one row parsed: a wrong or empty file must not cost the data.
    """
    try:
        text = await runtime.hass.async_add_executor_job(_read_text, path)
    except FileNotFoundError as err:
        raise BackfillError("file_missing", path=str(path)) from err
    except (OSError, UnicodeDecodeError) as err:
        raise BackfillError("file_unreadable", path=str(path)) from err

    ingest = Ingest(
        grid=runtime.grid,
        sun=runtime.sun.at,
        add=runtime.add_measurement,
        estimate_add=runtime.add_estimate,
        max_power=runtime.config.max_power,
        filled=_filled(runtime) if fill_only else None,
    )
    planner = CsvPlanner(
        text,
        runtime.grid,
        runtime.sun.at,
        spread_gaps=spread_gaps,
    )
    batch = await runtime.hass.async_add_executor_job(planner.next_batch)
    if not batch.ops and batch.exhausted:
        raise BackfillError("empty_file", path=str(path))
    # the guarded runtime.reset() would refuse: the import that does the reset is
    # the task calling it. Use the data layer and notify the entities. The
    # standing value is marked as handled even when the map was already empty.
    if reset_first:
        changed = runtime.data.reset()
        runtime.async_skip_standing_value()
        if changed:
            # before the notify, so entities and cards see the empty window
            runtime.async_refresh_suggestion()
            runtime.async_notify()

    tracker = _Progress(progress, 0, "csv")
    tracker.update(force=True)

    rows = 0
    accepted = 0
    outside = 0
    over_limit = 0
    unusable = 0
    derived = 0
    spread_cells = 0
    first_time: datetime | None = None
    last_time: datetime | None = None
    began = time.monotonic()

    def see_time(row: Row) -> None:
        nonlocal first_time, last_time
        if row.at is None:
            return
        moment = dt_util.as_utc(row.at)
        if first_time is None or moment < first_time:
            first_time = moment
        if last_time is None or moment > last_time:
            last_time = moment

    def merge(op: CsvOp) -> None:
        nonlocal accepted, outside, over_limit, derived, spread_cells, unusable
        row = op.row
        see_time(row)
        if row.azimuth is not None and row.elevation is not None:
            verdict = ingest.classify(row.azimuth, row.elevation, row.watt)
            if verdict == "outside":
                outside += 1
            elif verdict == "limit":
                over_limit += 1
            elif ingest.merge_csv_sample(
                row.azimuth, row.elevation, row.watt, at=row.at
            ):
                accepted += 1
            else:
                unusable += 1
            return
        if row.at is None:
            return
        # a moment without a place: the sun says where it was
        derived += 1
        written, arc, verdict = ingest.merge_span(
            row.at, op.until, row.watt, plan=op.plan
        )
        accepted += written
        spread_cells += arc
        if written:
            return
        if verdict == "outside":
            outside += 1
        elif verdict == "limit":
            over_limit += 1
        else:
            unusable += 1

    while True:
        for op in batch.ops:
            rows += 1
            merge(op)
        if batch.ops:
            tracker.payload.update(
                {
                    "csv_rows": rows,
                    "raw_samples": accepted,
                    "outside": outside,
                    "limit": over_limit,
                }
            )
            tracker.update(processed=rows)
        if batch.exhausted:
            break
        batch = await runtime.hass.async_add_executor_job(planner.next_batch)
    times = (
        RowTimes(
            first=first_time.isoformat(),
            last=last_time.isoformat(),
        )
        if first_time is not None and last_time is not None
        else None
    )
    record = ImportRecord(
        kind="csv",
        file=path.name,
        row_times=times,
        fill_only=fill_only,
        spread_gaps=spread_gaps,
        csv=CsvCounts(
            rows_parsed=rows,
            rows_derived=derived,
            cells_written=accepted,
            spread_cells=spread_cells,
            outside=outside,
            limit=over_limit,
            unusable=unusable,
        ),
        duration=round(time.monotonic() - began, 1),
        finished=dt_util.utcnow().isoformat(),
    )
    runtime.data.record_import(record)
    tracker.payload.update(
        {"phase": "done", "csv_rows": rows, "raw_samples": accepted}
    )
    tracker.update(force=True)
    return record.to_dict()


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _LOGGER.warning(
            "Reading %s as Windows-1252; the file is not valid UTF-8", path
        )
        return raw.decode("cp1252")


def store_uploaded_file(hass: HomeAssistant, upload_id: str) -> Path:
    """Copy an uploaded file into the process temp directory - run in the executor.

    ``process_uploaded_file`` removes the upload when its context ends and its
    teardown must not run in the event loop, so the whole context lives inside
    this synchronous function.  The copy never lands in the config directory:
    it exists only while the import runs and the importer removes it whatever
    the outcome.
    """
    from homeassistant.components.file_upload import (
        process_uploaded_file,
    )

    with process_uploaded_file(hass, upload_id) as source:
        return _copy_upload(source)


def _copy_upload(source: Path) -> Path:
    """Copy an upload to a unique temporary CSV file."""
    handle, name = tempfile.mkstemp(prefix=f"{DOMAIN}-import-", suffix=".csv")
    os.close(handle)
    target = Path(name)
    try:
        shutil.copyfile(source, target)
    except OSError:
        # a copy that died after creating the target must not stay behind; the
        # flow cannot clean it up because the exception leaves it without a path
        try:
            target.unlink(missing_ok=True)
        except OSError:
            _LOGGER.debug("Could not remove the partial upload copy", exc_info=True)
        raise
    return target


