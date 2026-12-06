"""The counters that live next to the heatmap in the storage file.

``SpotOfShadeData.stats`` used to be a plain dict, and every reader had to know the
key names and the value shapes (``last_sample["at"]`` is an ISO string,
``last_import["kind"]`` decides which other keys exist).  These classes give the
same JSON a typed surface: ``to_dict()`` produces exactly the shape the store,
the diagnostics download and the status sensor published before, and
``from_dict()`` reads whatever an older or newer version wrote without ever
raising - a damaged counter must not keep the heatmap from loading.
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
class ImportRecord:
    """What the last finished import did.

    A history import and a CSV import report different things, so the fields
    that only one of them fills stay ``None`` and ``to_dict()`` leaves them out -
    the published attribute keeps the shape it had as a plain dict.
    """

    kind: str
    duration: float
    finished: str
    raw_samples: int = 0
    outside: int = 0
    limit: int = 0
    # history imports
    start: str | None = None
    end: str | None = None
    lts_samples: int | None = None
    lts_hours: int | None = None
    spread_cells: int | None = None
    #: CSV rows whose position was computed from their timestamp
    derived_samples: int | None = None
    chunks: int | None = None
    include_lts: bool | None = None
    spread_hours: bool | None = None
    #: estimates only filled empty cells instead of raising occupied ones
    fill_only: bool | None = None
    # csv imports
    file: str | None = None
    csv_rows: int | None = None

    @property
    def is_history(self) -> bool:
        return self.kind == "history"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind}
        if self.is_history:
            out["start"] = self.start
            out["end"] = self.end
            out["raw_samples"] = self.raw_samples
            out["lts_samples"] = self.lts_samples
            out["lts_hours"] = self.lts_hours
            out["spread_cells"] = self.spread_cells
            out["outside"] = self.outside
            out["limit"] = self.limit
            out["chunks"] = self.chunks
            out["include_lts"] = self.include_lts
            out["spread_hours"] = self.spread_hours
            if self.fill_only is not None:
                out["fill_only"] = self.fill_only
        else:
            if self.file is not None:
                out["file"] = self.file
            if self.csv_rows is not None:
                out["csv_rows"] = self.csv_rows
            out["raw_samples"] = self.raw_samples
            out["outside"] = self.outside
            if self.derived_samples is not None:
                out["derived_samples"] = self.derived_samples
            if self.spread_cells:
                out["spread_cells"] = self.spread_cells
            if self.fill_only is not None:
                out["fill_only"] = self.fill_only
            out["limit"] = self.limit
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
        return cls(
            kind=kind,
            duration=_float(data.get("duration")),
            finished=str(data.get("finished") or ""),
            raw_samples=_int(data.get("raw_samples")),
            outside=_int(data.get("outside")),
            limit=_int(data.get("limit")),
            start=_text(data.get("start")),
            end=_text(data.get("end")),
            lts_samples=_optional_int(data.get("lts_samples")),
            lts_hours=_optional_int(data.get("lts_hours")),
            spread_cells=_optional_int(data.get("spread_cells")),
            chunks=_optional_int(data.get("chunks")),
            include_lts=_optional_bool(data.get("include_lts")),
            spread_hours=_optional_bool(data.get("spread_hours")),
            fill_only=_optional_bool(data.get("fill_only")),
            file=_text(data.get("file")),
            csv_rows=_optional_int(data.get("csv_rows")),
            derived_samples=_optional_int(data.get("derived_samples")),
        )


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: Any) -> int | None:
    return None if value is None else _int(value)


def _optional_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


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
