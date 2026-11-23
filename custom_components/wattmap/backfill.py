"""History backfill: recorder states, long term statistics, CSV files.

Three sources, tried in this order per time window:

1. the raw state history of the power sensor (exact timestamps, but limited by
   the recorder's ``purge_keep_days``),
2. the hourly long term statistics (available forever, but each value is an
   aggregation of a whole hour, so the position is smeared by up to +-7.5°),
3. a CSV file uploaded by the user (azimuth, elevation, watt per line).

All sources merge into the same heatmap with "maximum wins", so an import can
be repeated safely.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import math
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import EXPORT_SUBDIR, IMPORT_SUBDIR, RECORDER_DOMAIN
from .csvimport import encode_rows, parse_rows
from .heatmap import Grid
from .stats import ImportRecord
from .values import state_timestamp, state_value, unit_factor, unit_is_supported

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .runtime import WattMapRuntime

_LOGGER = logging.getLogger(__name__)

CHUNK = timedelta(days=1)
PROGRESS_MIN_INTERVAL = 0.4
UNUSABLE_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN, "none", ""}
STATISTIC_TYPES = {"max", "mean"}


class BackfillError(HomeAssistantError):
    """Raised when an import cannot run, carrying a translation key."""

    def __init__(self, translation_key: str, **placeholders: str) -> None:
        super().__init__(translation_key)
        self.translation_key = translation_key
        self.placeholders = placeholders


def recorder_available(hass: HomeAssistant) -> bool:
    return RECORDER_DOMAIN in hass.config.components


def parse_start(value: Any) -> datetime:
    """Turn a date, datetime or ISO string into an aware datetime."""
    if value is None:
        raise ValueError("no start date given")
    if isinstance(value, datetime):
        return dt_util.as_utc(value)
    if isinstance(value, date):
        return dt_util.as_utc(datetime.combine(value, dt_time.min))
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            return dt_util.as_utc(parsed)
        parsed_date = dt_util.parse_date(value)
        if parsed_date is not None:
            return dt_util.as_utc(datetime.combine(parsed_date, dt_time.min))
    raise ValueError(f"cannot parse start {value!r}")


def validate_import_window(
    hass: HomeAssistant, start: datetime, end: datetime | None = None
) -> tuple[datetime, datetime]:
    """Check an import can run at all, without touching any data."""
    if not recorder_available(hass):
        raise BackfillError("recorder_unavailable")
    start_utc = dt_util.as_utc(start)
    end_utc = dt_util.as_utc(end or dt_util.utcnow())
    if start_utc >= end_utc:
        raise BackfillError("invalid_range")
    return start_utc, end_utc


def purge_keep_days(hass: HomeAssistant) -> int | None:
    """How long the recorder keeps raw states, None when it is not loaded."""
    if not recorder_available(hass):
        return None
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415

    keep_days = getattr(get_instance(hass), "keep_days", None)
    try:
        return int(keep_days) if keep_days is not None else None
    except (TypeError, ValueError):
        return None


def slugify(value: str) -> str:
    characters = [
        character if (character.isalnum() or character in "-_") else "-"
        for character in value.strip().lower()
    ]
    slug = "".join(characters).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "wattmap"


# --- recorder access ---------------------------------------------------------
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


async def _async_raw_states(
    hass: HomeAssistant, entity_id: str, start: datetime, end: datetime
) -> list[Any]:
    """Query raw states on the recorder's executor (Home Assistant requires it)."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415

    return await get_instance(hass).async_add_executor_job(
        _query_raw_states, hass, entity_id, start, end
    )


async def _async_statistics(
    hass: HomeAssistant, statistic_id: str, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    """Query statistics on the recorder's executor."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415

    return await get_instance(hass).async_add_executor_job(
        _query_statistics, hass, statistic_id, start, end
    )


def _query_raw_states(
    hass: HomeAssistant, entity_id: str, start: datetime, end: datetime
) -> list[Any]:
    from homeassistant.components.recorder.history import (  # noqa: PLC0415
        state_changes_during_period,
    )

    result = state_changes_during_period(
        hass,
        start,
        end,
        entity_id,
        no_attributes=True,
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
    from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
        statistics_during_period,
    )

    try:
        result = statistics_during_period(
            hass,
            start,
            end,
            {statistic_id},
            "hour",
            None,
            STATISTIC_TYPES,
        )
    except TypeError:
        # older signature without the units argument
        result = statistics_during_period(
            hass, start, end, {statistic_id}, "hour", STATISTIC_TYPES
        )
    if not isinstance(result, dict):
        return []
    for key in (statistic_id, statistic_id.lower()):
        if key in result:
            return list(result[key])
    for rows in result.values():
        return list(rows)
    return []


def _statistics_point(row: dict[str, Any]) -> tuple[datetime, float] | None:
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


def _chunks(start: datetime, end: datetime) -> Iterator[tuple[datetime, datetime]]:
    cursor = start
    while cursor < end:
        following = min(cursor + CHUNK, end)
        yield cursor, following
        cursor = following


LTS_SPREAD_STEP = timedelta(minutes=2)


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

    def classify(self, azimuth: float, elevation: float, watt: float) -> str:
        """Why a measurement is taken or dropped: ok, outside or limit."""
        if not self.grid.contains(azimuth, elevation):
            return "outside"
        if self.max_power and watt > self.max_power:
            return "limit"
        return "ok"

    def merge_hour(
        self, hour_start: datetime, watt: float, *, spread: bool
    ) -> tuple[int, str]:
        """Merge one hourly statistics value, optionally along the hour's arc.

        An hourly value belongs to one unknown moment of that hour; the sun moves
        up to 15 degrees in azimuth meanwhile.  Writing it into every cell the sun
        crosses keeps the ridge continuous instead of leaving a dot every fifth
        cell, at the price of being an estimate.  Each cell is written once per
        hour, so the counter stays comparable to a real measurement per cell.
        """
        midpoint = hour_start + timedelta(minutes=30)
        if not spread:
            azimuth, elevation = self.sun(midpoint)
            verdict = self.classify(azimuth, elevation, watt)
            if verdict != "ok":
                return 0, verdict
            self.add(azimuth, elevation, watt, at=midpoint)
            return 1, "ok"

        seen: set[int] = set()
        written = 0
        verdict = "outside"
        moment = hour_start
        while moment < hour_start + timedelta(hours=1):
            azimuth, elevation = self.sun(moment)
            cell = self.grid.cell(azimuth, elevation)
            if cell is not None and cell not in seen:
                seen.add(cell)
                cell_verdict = self.classify(azimuth, elevation, watt)
                if cell_verdict == "ok":
                    verdict = "ok"
                    if self.add(azimuth, elevation, watt, at=midpoint):
                        written += 1
                else:
                    verdict = cell_verdict
            moment += LTS_SPREAD_STEP
        if written:
            verdict = "ok"
        return written, verdict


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


async def async_import_history(
    runtime: WattMapRuntime,
    *,
    start: datetime,
    end: datetime | None = None,
    include_lts: bool = True,
    spread_hours: bool = True,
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
    )
    if unit is None:
        unit = await async_unit_factor(hass, sensor)
    chunks = list(_chunks(start, end))
    tracker = _Progress(progress, len(chunks), "history")
    tracker.update(force=True)

    raw_samples = 0
    lts_samples = 0
    spread_cells = 0
    outside = 0
    over_limit = 0
    lts_hours: set[datetime] = set()
    began = time.monotonic()

    for index, (chunk_start, chunk_end) in enumerate(chunks, start=1):
        rows = await _async_raw_states(hass, sensor, chunk_start, chunk_end)
        hours_with_raw: set[datetime] = set()
        for row in rows:
            if state_value(row) in UNUSABLE_STATES:
                continue
            stamp = state_timestamp(row)
            if stamp is None or not chunk_start <= stamp < chunk_end:
                # the recorder may hand back a little more than asked for
                continue
            watt = _state_watts(row, unit)
            if watt is None:
                continue
            azimuth, elevation = ingest.sun(stamp)
            verdict = ingest.classify(azimuth, elevation, watt)
            if verdict == "outside":
                outside += 1
                continue
            if verdict == "limit":
                over_limit += 1
                continue
            hours_with_raw.add(_hour_bucket(stamp))
            if runtime.add_measurement(azimuth, elevation, watt, at=stamp):
                raw_samples += 1

        # Statistics only fill the hours the recorder no longer holds (a day is
        # usually partly retained at the purge boundary).
        if include_lts and _intersecting_hours(chunk_start, chunk_end) - hours_with_raw:
            statistics = await _async_statistics(hass, sensor, chunk_start, chunk_end)
            for row in statistics:
                point = _statistics_point(row)
                if point is None:
                    continue
                stamp, value = point
                bucket = _hour_bucket(stamp)
                if bucket in hours_with_raw:
                    continue
                watt = value * unit
                written, verdict = ingest.merge_hour(
                    bucket, watt, spread=spread_hours
                )
                if written:
                    lts_samples += written
                    lts_hours.add(bucket)
                    if spread_hours:
                        spread_cells += written
                elif verdict == "limit":
                    over_limit += 1
                else:
                    outside += 1

        tracker.payload.update(
            {
                "raw_samples": raw_samples,
                "lts_samples": lts_samples,
                "outside": outside,
                "limit": over_limit,
                "current": chunk_end.isoformat(),
            }
        )
        tracker.update(processed=index)
        # let the event loop breathe between chunks
        await asyncio.sleep(0)

    record = ImportRecord(
        kind="history",
        start=start.isoformat(),
        end=end.isoformat(),
        raw_samples=raw_samples,
        lts_samples=lts_samples,
        lts_hours=len(lts_hours),
        spread_cells=spread_cells,
        outside=outside,
        limit=over_limit,
        chunks=len(chunks),
        include_lts=include_lts,
        spread_hours=spread_hours,
        duration=round(time.monotonic() - began, 1),
        finished=dt_util.utcnow().isoformat(),
    )
    runtime.data.record_import(record)
    tracker.payload.update({"phase": "done", "processed": len(chunks)})
    tracker.update(force=True)
    return record.to_dict()


async def async_import_csv(
    runtime: WattMapRuntime,
    path: Path,
    *,
    progress: Callable[[dict[str, Any]], None] | None = None,
    reset_first: bool = False,
) -> dict[str, Any]:
    """Merge a CSV file with azimuth, elevation and watt per line.

    ``reset_first`` empties the heatmap only once the file has been read and at
    least one row parsed: a wrong or empty file must not cost the data.
    """
    if not path.exists():
        raise BackfillError("file_missing", path=str(path))

    try:
        text = await runtime.hass.async_add_executor_job(_read_text, path)
    except (OSError, UnicodeDecodeError) as err:
        raise BackfillError("file_unreadable", path=str(path)) from err

    ingest = Ingest(
        grid=runtime.grid,
        sun=runtime.sun.at,
        add=runtime.add_measurement,
        max_power=runtime.config.max_power,
    )
    parsed = parse_rows(text)
    first = next(parsed, None)
    if first is None:
        raise BackfillError("empty_file", path=str(path))
    if reset_first:
        # the guarded runtime.reset() would refuse: the import that does the reset
        # is the task calling it. Use the data layer and notify the entities.
        if runtime.data.reset():
            runtime.async_notify()

    tracker = _Progress(progress, 0, "csv")
    tracker.update(force=True)

    rows = 0
    accepted = 0
    outside = 0
    over_limit = 0
    began = time.monotonic()
    for azimuth, elevation, watt in itertools.chain([first], parsed):
        rows += 1
        verdict = ingest.classify(azimuth, elevation, watt)
        if verdict == "outside":
            outside += 1
        elif verdict == "limit":
            over_limit += 1
        elif runtime.add_measurement(azimuth, elevation, watt):
            accepted += 1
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

    record = ImportRecord(
        kind="csv",
        file=path.name,
        csv_rows=rows,
        raw_samples=accepted,
        outside=outside,
        limit=over_limit,
        duration=round(time.monotonic() - began, 1),
        finished=dt_util.utcnow().isoformat(),
    )
    runtime.data.record_import(record)
    tracker.payload.update(
        {"phase": "done", "csv_rows": rows, "raw_samples": accepted}
    )
    tracker.update(force=True)
    return record.to_dict()


def csv_bytes(heatmap: Any) -> bytes:
    """Render a heatmap snapshot as CSV bytes (run this off the event loop)."""
    return encode_rows(heatmap.export_rows()).encode("utf-8")


async def async_export_csv(
    runtime: WattMapRuntime, heatmap: Any, filename: str
) -> str:
    """Write a heatmap snapshot as CSV and return the path."""
    directory = Path(runtime.hass.config.path(*EXPORT_SUBDIR))
    target = directory / filename

    def _write() -> str:
        directory.mkdir(parents=True, exist_ok=True)
        target.write_bytes(csv_bytes(heatmap))
        return str(target)

    return await runtime.hass.async_add_executor_job(_write)


# --- helpers -----------------------------------------------------------------
def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def store_uploaded_file(hass: HomeAssistant, upload_id: str, name: str) -> Path:
    """Copy an uploaded file out of the upload store - run this in the executor.

    ``process_uploaded_file`` removes the upload when its context ends and its
    teardown must not run in the event loop, so the whole context lives inside
    this synchronous function.
    """
    from homeassistant.components.file_upload import (  # noqa: PLC0415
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
    import shutil  # noqa: PLC0415

    directory = Path(hass.config.path(*IMPORT_SUBDIR))
    suffix = upload_id.replace("-", "")[:8] or "import"
    target = (
        directory / f"{slugify(name)}-{dt_util.utcnow():%Y%m%d-%H%M%S}-{suffix}.csv"
    )
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return target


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
    rows = await _async_raw_states(hass, entity_id, start, end)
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


async def async_unit_factor(hass: HomeAssistant, entity_id: str) -> float:
    """Factor that turns the sensor's unit into watts.

    Falls back to the unit stored in the statistics metadata while the sensor
    itself is unavailable; refuses to guess, because guessing would store
    kilowatts as watts.
    """
    state = hass.states.get(entity_id)
    unit = None if state is None else state.attributes.get("unit_of_measurement")
    if not unit_is_supported(unit):
        raise BackfillError("unit_unknown", entity=entity_id)
    if unit is not None:
        return unit_factor(unit)

    from homeassistant.components.recorder import get_instance  # noqa: PLC0415

    metadata = await get_instance(hass).async_add_executor_job(
        _query_statistic_unit, hass, entity_id
    )
    if metadata is None:
        raise BackfillError("unit_unknown", entity=entity_id)
    return unit_factor(metadata)


def _query_statistic_unit(
    hass: HomeAssistant, entity_id: str
) -> str | None:
    from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
        get_metadata,
    )

    metadata = get_metadata(hass, statistic_ids={entity_id})
    entry = metadata.get(entity_id)
    if entry is None:
        return None
    return entry[1].get("unit_of_measurement")


def _state_watts(row: Any, unit: float) -> float | None:
    """Numerical value of a recorded state scaled to watts."""
    try:
        value = float(state_value(row))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value * unit
