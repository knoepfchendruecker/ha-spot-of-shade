"""Tolerant CSV parsing for backfill files.

Expected content is three numbers per line: azimuth, elevation, watt.  Two columns
are read as ``timestamp, watt`` - the position is then derived from the moment,
which is what a one-column export from a time series database gives.  A leading
timestamp in front of the triple is kept as the sample's time.  Delimiters may be
``,``, ``;`` or a tab, decimal separators may be a comma (the German spreadsheet
default), a BOM and CRLF line endings are handled, and a header line is skipped.

Free of Home Assistant imports so it can be unit tested standalone.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

BOM = "\ufeff"
DELIMITERS = (",", ";", "\t")
#: an epoch is only read as a moment when the result lands in this range; a bare
#: number in the first column is otherwise an azimuth or noise
EPOCH_MIN = datetime(1990, 1, 1, tzinfo=timezone.utc)
EPOCH_MAX = datetime(2100, 1, 1, tzinfo=timezone.utc)
#: seconds, milliseconds, microseconds, nanoseconds - tried in this order
EPOCH_UNITS = (1.0, 1e3, 1e6, 1e9)


@dataclass(frozen=True, slots=True)
class Row:
    """One line: a watt value at a place, or at a moment."""

    watt: float
    azimuth: float | None = None
    elevation: float | None = None
    at: datetime | None = None

    @property
    def is_positional(self) -> bool:
        return self.azimuth is not None and self.elevation is not None


def _detect_delimiter(text: str) -> str:
    """Pick the delimiter that turns the first lines into numeric columns.

    Counting occurrences is not enough: a headerless German file such as
    ``180,5;30,25;420,5`` contains more commas (the decimal separators) than
    semicolons, so the candidate is scored by how many of its fields parse as
    numbers instead.
    """
    lines: list[str] = []
    # line by line: a year of one-minute values is half a million lines, and
    # only the first ten say which delimiter the file uses
    for line in io.StringIO(text):
        if line.strip():
            lines.append(line.rstrip("\r\n"))
            if len(lines) == 10:
                break
    if not lines:
        return ","

    best = ","
    best_score = -1.0
    for delimiter in DELIMITERS:
        rows: list[list[str]] = []
        for line in lines:
            try:
                rows.append(next(csv.reader([line], delimiter=delimiter)))
            except csv.Error:
                rows = []
                break
        widths = [len(cells) for cells in rows]
        if not widths or min(widths) < 2:
            continue
        total = sum(widths)
        if not total:
            continue
        numeric = sum(
            1
            for cells in rows
            for cell in cells
            if _number(cell) is not None
        )
        score = numeric / total
        if len(set(widths)) == 1:
            score += 0.25  # splits every line the same way
        if score > best_score:
            best_score = score
            best = delimiter
    return best


def _number(value: str) -> float | None:
    candidate = value.strip().strip('"').strip("'").strip()
    if not candidate:
        return None
    if "," in candidate and "." in candidate:
        # 1.234,5 vs 1,234.5 - whichever separator comes last is the decimal one
        if candidate.rfind(",") > candidate.rfind("."):
            candidate = candidate.replace(".", "").replace(",", ".")
        else:
            candidate = candidate.replace(",", "")
    elif "," in candidate:
        candidate = candidate.replace(",", ".")
    try:
        number = float(candidate)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _triple(values: list[float | None]) -> tuple[float, float, float] | None:
    """The first three numbers, or None when the line does not carry a triple."""
    head = values[:3]
    if len(head) < 3:
        return None
    first, second, third = head
    if first is None or second is None or third is None:
        return None
    return float(first), float(second), float(third)


def _is_position(azimuth: float, elevation: float) -> bool:
    """Whether the pair can be a sun position at all.

    ``timestamp, watt, x, y`` is a plausible column order for some exports, and
    without this check it would be read as ``azimuth=watt`` - three wrong numbers
    merged into the heatmap.
    """
    return 0 <= azimuth <= 360 and -90 <= elevation <= 90


def moment(value: str) -> datetime | None:
    """A timestamp in ISO 8601, or an epoch in seconds to nanoseconds.

    A timestamp without a zone is read as UTC: that is what a time series export
    writes, and the file has no other way to say it.
    """
    candidate = value.strip().strip('"').strip("'").strip()
    if not candidate:
        return None
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        parsed = None
    if parsed is not None:
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    number = _number(candidate)
    if number is None:
        return None
    for unit in EPOCH_UNITS:
        try:
            stamp = datetime.fromtimestamp(number / unit, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            continue
        if EPOCH_MIN <= stamp <= EPOCH_MAX:
            return stamp
    return None


def parse_rows(text: str) -> Iterator[Row]:
    """Yield the rows of CSV text: a place triple, or a moment and a watt."""
    cleaned = text.lstrip(BOM)
    delimiter = _detect_delimiter(cleaned)
    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    for row in reader:
        cells = [cell for cell in row if cell is not None]
        if len(cells) < 2:
            continue
        at = moment(cells[0])
        if at is not None:
            following = [_number(cell) for cell in cells[1:]]
            triple = _triple(following)
            if triple is not None and _is_position(triple[0], triple[1]):
                yield Row(
                    watt=triple[2], azimuth=triple[0], elevation=triple[1], at=at
                )
                continue
            numbers = [value for value in following if value is not None]
            if triple is None and len(numbers) == 1:
                # the one-column export: the moment carries the position. Exactly
                # one number, so a truncated triple ("epoch,azimuth,elevation")
                # cannot pass its azimuth off as a watt value
                yield Row(watt=numbers[0], at=at)
            continue
        triple = _triple([_number(cell) for cell in cells])
        if triple is None or not _is_position(triple[0], triple[1]):
            continue
        yield Row(watt=triple[2], azimuth=triple[0], elevation=triple[1])


def encode_rows(rows: Iterator[tuple[float, float, int, int]]) -> str:
    """Render exported rows as CSV with a header line."""
    lines = ["azimuth,elevation,watt,count"]
    for azimuth, elevation, watt, count in rows:
        lines.append(f"{azimuth},{elevation},{watt},{count}")
    return "\n".join(lines) + "\n"
