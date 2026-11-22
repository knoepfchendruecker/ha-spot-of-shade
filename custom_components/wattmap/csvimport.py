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
import math
from collections.abc import Iterator

BOM = "\ufeff"
DELIMITERS = (",", ";", "\t")


def _detect_delimiter(text: str) -> str:
    """Pick the delimiter that turns the first lines into numeric columns.

    Counting occurrences is not enough: a headerless German file such as
    ``180,5;30,25;420,5`` contains more commas (the decimal separators) than
    semicolons, so the candidate is scored by how many of its fields parse as
    numbers instead.
    """
    lines = [line for line in text.splitlines() if line.strip()][:10]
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
        if not widths or min(widths) < 3:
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
