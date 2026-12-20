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

import asyncio
import itertools
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as dt_time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import IMPORT_SUBDIR
from .csvimport import Row, parse_rows
from .errors import BackfillError
from .heatmap import Grid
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
LTS_SPREAD_STEP = timedelta(minutes=2)
#: rows between two event-loop yields while walking the raw history. A day of
#: one-second values is 86 400 rows and every row computes the sun position, so
#: a chunk without a yield can hold the loop for seconds.
RAW_YIELD_EVERY = 2_000
#: a value says nothing about a longer gap than this, so the arc stops here
SPREAD_LIMIT = timedelta(hours=1)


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


@dataclass(frozen=True)
class Ingest:
    """Everything an import needs to place a measurement, without the runtime.

    Passing the four primitives instead of the runtime keeps this module free of
    the runtime's other responsibilities and lets a test build an ingest with a
    plain grid and a fake sink.
    """

    grid: Grid
    sun: Callable[[datetime], tuple[float, float]]
    add: Callable[..., bool]
    max_power: int = 0
    #: says whether a cell already holds data.  While set, an estimate only
    #: writes empty cells: an hourly value spread into a band must not raise the
    #: maximum of a finer measurement, which would make the picture look coarser.
    filled: Callable[[int], bool] | None = None

    def _empty(self, cell: int | None) -> bool:
        """Whether an estimated value may write this cell."""
        return cell is not None and (self.filled is None or not self.filled(cell))

    def classify(self, azimuth: float, elevation: float, watt: float) -> str:
        """Why a measurement is taken or dropped: ok, outside or limit."""
        if not self.grid.contains(azimuth, elevation):
            return "outside"
        if self.max_power and watt > self.max_power:
            return "limit"
        return "ok"

    def merge_span(
        self, start: datetime, end: datetime | None, watt: float
    ) -> tuple[int, int, str]:
        """Merge one value at a moment, optionally along the arc up to ``end``.

        The arc stops at the next sample and after ``SPREAD_LIMIT``: a value says
        nothing about a longer gap. Only cells above the horizon take part - a
        solar value spread into the twilight would stay there forever, because
        maxima never decay - while the sample itself is always written where the
        sun was.
        """
        azimuth, elevation = self.sun(start)
        written = 0
        arc = 0
        verdict = self.classify(azimuth, elevation, watt)
        # an ok arc cell makes the row "reached" even when nothing is written,
        # so a row that only touches occupied cells is neither outside nor over
        # the limit
        reached = verdict == "ok"
        if reached and self.add(azimuth, elevation, watt, at=start):
            written = 1
        if end is None or end <= start:
            return written, arc, verdict

        seen: set[int] = set()
        cell = self.grid.cell(azimuth, elevation)
        if cell is not None:
            seen.add(cell)
        stop = min(end, start + SPREAD_LIMIT)
        moment = start
        while moment + LTS_SPREAD_STEP < stop:
            moment += LTS_SPREAD_STEP
            azimuth, elevation = self.sun(moment)
            if elevation < 0:
                continue
            cell = self.grid.cell(azimuth, elevation)
            if cell is None or cell in seen:
                continue
            seen.add(cell)
            if self.classify(azimuth, elevation, watt) != "ok":
                continue
            reached = True
            if not self._empty(cell):
                continue
            if self.add(azimuth, elevation, watt, at=moment):
                written += 1
                arc += 1
        return written, arc, ("ok" if reached else verdict)

    def merge_hour(
        self, hour_start: datetime, watt: float, *, spread: bool
    ) -> tuple[int, str, int]:
        """Merge one hourly statistics value, optionally along the hour's arc.

        An hourly value belongs to one unknown moment of that hour; the sun moves
        up to 15 degrees in azimuth meanwhile.  Writing it into every cell the sun
        crosses keeps the band continuous instead of leaving one dot per hour, at
        the price of being an estimate.  Each cell is written once per
        hour, so the counter stays comparable to a real measurement per cell.

        Unlike ``merge_span`` this has no horizon guard: the hour's arc *is* the
        value's whole uncertainty range, night part included, and the statistics
        only carry hours the recorder kept. A CSV value is an instantaneous sample,
        so smearing it past sunset would invent cells that stay forever (maxima
        never decay).
        """
        midpoint = hour_start + timedelta(minutes=30)
        if not spread:
            azimuth, elevation = self.sun(midpoint)
            verdict = self.classify(azimuth, elevation, watt)
            if verdict != "ok":
                return 0, verdict, 0
            if not self._empty(self.grid.cell(azimuth, elevation)):
                return 0, "ok", 1
            self.add(azimuth, elevation, watt)
            return 1, "ok", 0

        seen: set[int] = set()
        written = 0
        skipped = 0
        verdict = "outside"
        reached = False
        moment = hour_start
        while moment < hour_start + timedelta(hours=1):
            azimuth, elevation = self.sun(moment)
            cell = self.grid.cell(azimuth, elevation)
            if cell is not None and cell not in seen:
                seen.add(cell)
                cell_verdict = self.classify(azimuth, elevation, watt)
                if cell_verdict == "ok":
                    reached = True
                    if not self._empty(cell):
                        skipped += 1
                        continue
                    if self.add(azimuth, elevation, watt):
                        written += 1
                else:
                    verdict = cell_verdict
            moment += LTS_SPREAD_STEP
        if reached:
            verdict = "ok"
        return written, verdict, skipped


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
    processed = 0

    for index, (chunk_start, chunk_end) in enumerate(chunks, start=1):
        rows = await async_raw_states(hass, sensor, chunk_start, chunk_end)
        hours_with_raw: set[datetime] = set()
        for row in rows:
            processed += 1
            if processed % RAW_YIELD_EVERY == 0:
                await asyncio.sleep(0)
            if state_value(row) in UNUSABLE_STATES:
                raw_unusable += 1
                continue
            stamp = state_timestamp(row)
            if stamp is None or not chunk_start <= stamp < chunk_end:
                # the recorder may hand back a little more than asked for
                raw_unusable += 1
                continue
            watt = state_watts(row)
            if watt is None:
                raw_unusable += 1
                continue
            raw_usable += 1
            # the hour has raw history, usable or not: an over-limit or
            # out-of-bounds value must not let the hourly statistics in, or the
            # same hour would be counted twice and painted from two sources
            hours_with_raw.add(_hour_bucket(stamp))
            azimuth, elevation = ingest.sun(stamp)
            verdict = ingest.classify(azimuth, elevation, watt)
            if verdict == "outside":
                raw_outside += 1
                continue
            if verdict == "limit":
                raw_limit += 1
                continue
            if runtime.add_measurement(azimuth, elevation, watt, at=stamp):
                raw_merged += 1
            else:
                raw_unusable += 1

        # Statistics only fill the hours the recorder no longer holds (a day is
        # usually partly retained at the purge boundary).
        if include_lts and _intersecting_hours(chunk_start, chunk_end) - hours_with_raw:
            statistics = await async_statistics(hass, sensor, chunk_start, chunk_end)
            for row in statistics:
                point = statistics_point(row)
                if point is None:
                    lts_unusable += 1
                    continue
                stamp, value = point
                bucket = _hour_bucket(stamp)
                if bucket in hours_with_raw:
                    continue
                lts_values += 1
                watt = value * unit
                written, verdict, skipped = ingest.merge_hour(
                    bucket, watt, spread=spread_hours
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
        # let the event loop breathe between chunks
        await asyncio.sleep(0)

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
        max_power=runtime.config.max_power,
        filled=_filled(runtime) if fill_only else None,
    )
    parsed = parse_rows(text)
    first = next(parsed, None)
    if first is None:
        raise BackfillError("empty_file", path=str(path))
    # the guarded runtime.reset() would refuse: the import that does the reset is
    # the task calling it. Use the data layer and notify the entities. The
    # standing value is marked as handled even when the map was already empty.
    if reset_first:
        changed = runtime.data.reset()
        runtime.async_skip_standing_value()
        if changed:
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

    def merge(row: Row, until: datetime | None) -> None:
        nonlocal accepted, outside, over_limit, derived, spread_cells, unusable
        see_time(row)
        if row.azimuth is not None and row.elevation is not None:
            verdict = ingest.classify(row.azimuth, row.elevation, row.watt)
            if verdict == "outside":
                outside += 1
            elif verdict == "limit":
                over_limit += 1
            elif runtime.add_measurement(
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
        written, arc, verdict = ingest.merge_span(row.at, until, row.watt)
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

    # one row of lookahead: a value fills the arc up to the *next* sample, and the
    # last one stays a dot - there is no next sample to bound it
    pending: Row | None = None
    for row in itertools.chain([first], parsed):
        rows += 1
        if pending is not None:
            merge(pending, row.at)
            pending = None
        if spread_gaps and row.at is not None and not row.is_positional:
            pending = row
        else:
            merge(row, None)
        if rows % 2_000 == 0:
            tracker.payload.update(
                {
                    "csv_rows": rows,
                    "raw_samples": accepted,
                    "outside": outside,
                    "limit": over_limit,
                }
            )
            tracker.update(processed=rows)
            await asyncio.sleep(0)

    if pending is not None:
        # after the loop the last moment has no next sample: it stays a dot, and
        # it has to be merged before the record is built or the counters lie
        merge(pending, None)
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


def store_uploaded_file(hass: HomeAssistant, upload_id: str, name: str) -> Path:
    """Copy an uploaded file out of the upload store - run this in the executor.

    ``process_uploaded_file`` removes the upload when its context ends and its
    teardown must not run in the event loop, so the whole context lives inside
    this synchronous function.
    """
    from homeassistant.components.file_upload import (
        process_uploaded_file,
    )

    with process_uploaded_file(hass, upload_id) as source:
        return _copy_upload(hass, source, name, upload_id)


def _copy_upload(
    hass: HomeAssistant, source: Path, name: str, upload_id: str
) -> Path:
    """Copy an upload next to the imports.

    The name carries a slice of the upload id: two uploads within the same second
    must not resolve to the same file, otherwise the first import would delete the
    second one's data when it cleans up.
    """
    import shutil

    directory = Path(hass.config.path(*IMPORT_SUBDIR))
    suffix = upload_id.replace("-", "")[:8] or "import"
    target = (
        directory / f"{slugify(name)}-{dt_util.utcnow():%Y%m%d-%H%M%S}-{suffix}.csv"
    )
    directory.mkdir(parents=True, exist_ok=True)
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


