"""The counters that live next to the heatmap in the storage file.

``SpotOfShadeData.stats`` used to be a plain dict, and every reader had to know the
key names and the value shapes.  These classes give the same JSON a typed surface:
``to_dict()`` produces the nested counters the store, the diagnostics download and
the status sensor publish, and ``from_dict()`` reads whatever an older or newer
version wrote without ever raising - a damaged counter must not keep the heatmap
from loading.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.util import dt as dt_util


def _moment(value: Any) -> datetime | None:
    """Parse a stored ISO timestamp, None if it is unusable.

    ``parse_datetime`` raises for a string that is well formed but no real date
    ("2026-02-30T10:00:00+00:00"): its regex matches, the constructor then
    refuses.  Such a value must degrade to ``None`` like any other damage.
    """
    if not isinstance(value, str):
        return None
    try:
        return dt_util.parse_datetime(value)
    except ValueError:
        return None


def _int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    # "inf"/"nan" parse as floats and would raise OverflowError in int()
    if not math.isfinite(number):
        return default
    return int(number)


def _float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    # "inf"/"nan" parse fine and would land in the attributes and the JSON file
    return number if math.isfinite(number) else default


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: Any) -> int | None:
    return None if value is None else _int(value)


def _optional_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


@dataclass(frozen=True, slots=True)
class SampleRecord:
    """The measurement the status sensor shows as ``last_sample``."""

    at: datetime
    azimuth: float
    elevation: float
    watt: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": dt_util.as_utc(self.at).isoformat(),
            "azimuth": self.azimuth,
            "elevation": self.elevation,
            "watt": self.watt,
        }

    @classmethod
    def from_dict(cls, data: Any) -> SampleRecord | None:
        if not isinstance(data, Mapping):
            return None
        at = _moment(data.get("at"))
        if at is None:
            return None
        return cls(
            at=at,
            azimuth=_float(data.get("azimuth")),
            elevation=_float(data.get("elevation")),
            watt=_int(data.get("watt")),
        )


@dataclass(frozen=True, slots=True)
class ImportWindow:
    """The history import window that was asked for (UTC ISO strings)."""

    start: str
    end: str

    def to_dict(self) -> dict[str, str]:
        return {"start": self.start, "end": self.end}

    @classmethod
    def from_dict(cls, data: Any) -> ImportWindow | None:
        if not isinstance(data, Mapping):
            return None
        start = _text(data.get("start"))
        end = _text(data.get("end"))
        if start is None or end is None:
            return None
        return cls(start=start, end=end)


@dataclass(frozen=True, slots=True)
class RowTimes:
    """First and last timestamp found in a CSV file (UTC ISO strings)."""

    first: str
    last: str

    def to_dict(self) -> dict[str, str]:
        return {"first": self.first, "last": self.last}

    @classmethod
    def from_dict(cls, data: Any) -> RowTimes | None:
        if not isinstance(data, Mapping):
            return None
        first = _text(data.get("first"))
        last = _text(data.get("last"))
        if first is None or last is None:
            return None
        return cls(first=first, last=last)


@dataclass(frozen=True, slots=True)
class RawCounts:
    usable: int = 0
    merged: int = 0
    outside: int = 0
    limit: int = 0
    unusable: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "usable": self.usable,
            "merged": self.merged,
            "outside": self.outside,
            "limit": self.limit,
            "unusable": self.unusable,
        }

    @classmethod
    def from_dict(cls, data: Any) -> RawCounts:
        if not isinstance(data, Mapping):
            return cls()
        return cls(
            usable=_int(data.get("usable")),
            merged=_int(data.get("merged")),
            outside=_int(data.get("outside")),
            limit=_int(data.get("limit")),
            unusable=_int(data.get("unusable")),
        )


@dataclass(frozen=True, slots=True)
class LtsCounts:
    values: int = 0
    hours_written: int = 0
    cells_written: int = 0
    filled_skipped: int = 0
    outside: int = 0
    limit: int = 0
    unusable: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "values": self.values,
            "hours_written": self.hours_written,
            "cells_written": self.cells_written,
            "filled_skipped": self.filled_skipped,
            "outside": self.outside,
            "limit": self.limit,
            "unusable": self.unusable,
        }

    @classmethod
    def from_dict(cls, data: Any) -> LtsCounts:
        if not isinstance(data, Mapping):
            return cls()
        return cls(
            values=_int(data.get("values")),
            hours_written=_int(data.get("hours_written")),
            cells_written=_int(data.get("cells_written")),
            filled_skipped=_int(data.get("filled_skipped")),
            outside=_int(data.get("outside")),
            limit=_int(data.get("limit")),
            unusable=_int(data.get("unusable")),
        )


@dataclass(frozen=True, slots=True)
class CsvCounts:
    rows_parsed: int = 0
    rows_derived: int = 0
    cells_written: int = 0
    spread_cells: int = 0
    outside: int = 0
    limit: int = 0
    unusable: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "rows_parsed": self.rows_parsed,
            "rows_derived": self.rows_derived,
            "cells_written": self.cells_written,
            "spread_cells": self.spread_cells,
            "outside": self.outside,
            "limit": self.limit,
            "unusable": self.unusable,
        }

    @classmethod
    def from_dict(cls, data: Any) -> CsvCounts:
        if not isinstance(data, Mapping):
            return cls()
        return cls(
            rows_parsed=_int(data.get("rows_parsed")),
            rows_derived=_int(data.get("rows_derived")),
            cells_written=_int(data.get("cells_written")),
            spread_cells=_int(data.get("spread_cells")),
            outside=_int(data.get("outside")),
            limit=_int(data.get("limit")),
            unusable=_int(data.get("unusable")),
        )


@dataclass(frozen=True, slots=True)
class ImportRecord:
    """What the last finished import did, with counters grouped by source."""

    kind: str
    duration: float
    finished: str
    window: ImportWindow | None = None
    file: str | None = None
    row_times: RowTimes | None = None
    include_lts: bool | None = None
    spread_hours: bool | None = None
    fill_only: bool | None = None
    spread_gaps: bool | None = None
    raw: RawCounts | None = None
    lts: LtsCounts | None = None
    csv: CsvCounts | None = None

    @property
    def is_history(self) -> bool:
        return self.kind == "history"

    # Read-only views for callers that only need one number; the persisted
    # shape is the nested one written by to_dict().
    @property
    def start(self) -> str | None:
        return None if self.window is None else self.window.start

    @property
    def end(self) -> str | None:
        return None if self.window is None else self.window.end

    @property
    def raw_samples(self) -> int:
        if self.csv is not None:
            return self.csv.cells_written
        return 0 if self.raw is None else self.raw.merged

    @property
    def lts_samples(self) -> int:
        return 0 if self.lts is None else self.lts.cells_written

    @property
    def lts_hours(self) -> int:
        return 0 if self.lts is None else self.lts.hours_written

    @property
    def derived_samples(self) -> int:
        return 0 if self.csv is None else self.csv.rows_derived

    @property
    def csv_rows(self) -> int:
        return 0 if self.csv is None else self.csv.rows_parsed

    @property
    def spread_cells(self) -> int:
        if self.csv is not None:
            return self.csv.spread_cells
        return 0 if self.lts is None else self.lts.cells_written

    @property
    def outside(self) -> int:
        total = 0
        if self.raw is not None:
            total += self.raw.outside
        if self.lts is not None:
            total += self.lts.outside
        if self.csv is not None:
            total += self.csv.outside
        return total

    @property
    def limit(self) -> int:
        total = 0
        if self.raw is not None:
            total += self.raw.limit
        if self.lts is not None:
            total += self.lts.limit
        if self.csv is not None:
            total += self.csv.limit
        return total

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind}
        if self.is_history:
            if self.window is not None:
                out["window"] = self.window.to_dict()
            options: dict[str, bool] = {}
            if self.include_lts is not None:
                options["include_lts"] = self.include_lts
            if self.spread_hours is not None:
                options["spread_hours"] = self.spread_hours
            if self.fill_only is not None:
                options["fill_only"] = self.fill_only
            if options:
                out["options"] = options
            counts: dict[str, Any] = {}
            if self.raw is not None:
                counts["raw"] = self.raw.to_dict()
            if self.lts is not None:
                counts["lts"] = self.lts.to_dict()
            out["counts"] = counts
        else:
            if self.file is not None:
                out["file"] = self.file
            if self.row_times is not None:
                out["row_times"] = self.row_times.to_dict()
            options = {}
            if self.fill_only is not None:
                options["fill_only"] = self.fill_only
            if self.spread_gaps is not None:
                options["spread_gaps"] = self.spread_gaps
            if options:
                out["options"] = options
            if self.csv is not None:
                out["counts"] = {"csv": self.csv.to_dict()}
        out["duration"] = self.duration
        out["finished"] = self.finished
        return out

    @classmethod
    def from_dict(cls, data: Any) -> ImportRecord | None:
        if not isinstance(data, Mapping):
            return None
        kind = data.get("kind")
        if not isinstance(kind, str) or not kind:
            return None
        counts = data.get("counts")
        if not isinstance(counts, Mapping):
            # Old flat records have no nested counters; they are dropped cleanly.
            return None
        duration = _float(data.get("duration"))
        finished = str(data.get("finished") or "")
        if kind == "history":
            raw = (
                RawCounts.from_dict(counts.get("raw"))
                if "raw" in counts
                else None
            )
            lts = (
                LtsCounts.from_dict(counts.get("lts"))
                if "lts" in counts
                else None
            )
            options = _mapping(data.get("options"))
            return cls(
                kind=kind,
                duration=duration,
                finished=finished,
                window=ImportWindow.from_dict(data.get("window")),
                include_lts=_optional_bool(options.get("include_lts")),
                spread_hours=_optional_bool(options.get("spread_hours")),
                fill_only=_optional_bool(options.get("fill_only")),
                raw=raw,
                lts=lts,
            )
        csv_counts = counts.get("csv")
        if not isinstance(csv_counts, Mapping):
            return None
        options = _mapping(data.get("options"))
        return cls(
            kind=kind,
            duration=duration,
            finished=finished,
            file=_text(data.get("file")),
            row_times=RowTimes.from_dict(data.get("row_times")),
            fill_only=_optional_bool(options.get("fill_only")),
            spread_gaps=_optional_bool(options.get("spread_gaps")),
            csv=CsvCounts.from_dict(csv_counts),
        )


@dataclass(slots=True)
class Stats:
    """Everything the status sensor and the import messages report."""

    samples: int = 0
    last_sample: SampleRecord | None = None
    last_import: ImportRecord | None = None
    analysis: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        # ``analysis`` is written by ``SamplingAnalysis.summary()`` and only ever
        # replaced as a whole; the copy keeps a delayed save from reading a dict
        # the event loop may still swap out.
        return {
            "samples": self.samples,
            "last_sample": None
            if self.last_sample is None
            else self.last_sample.to_dict(),
            "last_import": None
            if self.last_import is None
            else self.last_import.to_dict(),
            "analysis": copy.deepcopy(self.analysis),
        }

    @classmethod
    def from_dict(cls, data: Any) -> Stats:
        if not isinstance(data, Mapping):
            return cls()
        analysis = data.get("analysis")
        return cls(
            samples=_int(data.get("samples")),
            last_sample=SampleRecord.from_dict(data.get("last_sample")),
            last_import=ImportRecord.from_dict(data.get("last_import")),
            # read any Mapping, keep a plain dict: the store can only serialize one
            analysis=copy.deepcopy(dict(analysis))
            if isinstance(analysis, Mapping)
            else None,
        )
