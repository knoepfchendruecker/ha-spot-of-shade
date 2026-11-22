"""Tolerant CSV parsing for backfill files.

Expected content is three numbers per line: azimuth, elevation, watt.  A
leading timestamp column is accepted and ignored, so files exported from a
time series database work as well.  Delimiters may be ``,``, ``;`` or a tab,
decimal separators may be a comma (the German spreadsheet default), a BOM and
CRLF line endings are handled, and a header line is skipped.

Free of Home Assistant imports so it can be unit tested standalone.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator

BOM = "\ufeff"
DELIMITERS = (",", ";", "\t")


def _detect_delimiter(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        counts = {delimiter: stripped.count(delimiter) for delimiter in DELIMITERS}
        best = max(counts, key=lambda delimiter: counts[delimiter])
        if counts[best]:
            return best
        return ","
    return ","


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
        return float(candidate)
    except ValueError:
        return None


def parse_rows(text: str) -> Iterator[tuple[float, float, float]]:
    """Yield (azimuth, elevation, watt) triples from CSV text."""
    cleaned = text.lstrip(BOM)
    delimiter = _detect_delimiter(cleaned)
    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    for row in reader:
        cells = [cell for cell in row if cell is not None]
        if len(cells) < 3:
            continue
        numbers = [_number(cell) for cell in cells]
        if numbers[0] is None:
            # header line or a timestamp column ("2026-06-21T12:00:00")
            numbers = numbers[1:]
        if len(numbers) < 3 or any(value is None for value in numbers[:3]):
            continue
        if not 0 <= numbers[0] <= 360:
            # a numeric timestamp (epoch) in front of the triple
            numbers = numbers[1:]
            if len(numbers) < 3 or any(value is None for value in numbers[:3]):
                continue
        azimuth, elevation, watt = numbers[0], numbers[1], numbers[2]
        yield float(azimuth), float(elevation), float(watt)


def encode_rows(rows: Iterator[tuple[float, float, int, int]]) -> str:
    """Render exported rows as CSV with a header line."""
    lines = ["azimuth,elevation,watt,count"]
    for azimuth, elevation, watt, count in rows:
        lines.append(f"{azimuth},{elevation},{watt},{count}")
    return "\n".join(lines) + "\n"
