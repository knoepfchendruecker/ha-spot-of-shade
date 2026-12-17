"""Unit tests for the nested import-record models and their defensive readers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

pytest.importorskip(
    "pytest_homeassistant_custom_component",
    reason="install pytest-homeassistant-custom-component (see README)",
)

from custom_components.spot_of_shade.stats import (
    CsvCounts,
    ImportRecord,
    ImportWindow,
    LtsCounts,
    RawCounts,
    RowTimes,
    SampleRecord,
)


def test_window_and_row_times_reject_damaged_shapes() -> None:
    assert ImportWindow.from_dict(None) is None
    assert ImportWindow.from_dict([]) is None
    assert ImportWindow.from_dict({"start": "2026-06-21T10:00:00+00:00"}) is None
    assert ImportWindow.from_dict({"start": 1, "end": "b"}) is None
    assert ImportWindow.from_dict({"start": "a", "end": "b"}) == ImportWindow(
        start="a", end="b"
    )

    assert RowTimes.from_dict(None) is None
    assert RowTimes.from_dict("x") is None
    assert RowTimes.from_dict({"first": "a"}) is None
    assert RowTimes.from_dict({"first": "a", "last": 2}) is None
    assert RowTimes.from_dict({"first": "a", "last": "b"}) == RowTimes(
        first="a", last="b"
    )


def test_count_groups_default_for_non_mappings_and_bad_numbers() -> None:
    assert RawCounts.from_dict(None) == RawCounts()
    assert RawCounts.from_dict([]) == RawCounts()
    assert RawCounts.from_dict(
        {
            "usable": True,
            "merged": "nan",
            "outside": "inf",
            "limit": "12",
            "unusable": None,
        }
    ) == RawCounts(limit=12)

    assert LtsCounts.from_dict(None) == LtsCounts()
    assert LtsCounts.from_dict("x") == LtsCounts()
    assert LtsCounts.from_dict(
        {
            "values": True,
            "hours_written": "2",
            "cells_written": "bad",
            "filled_skipped": "inf",
            "outside": "3",
            "limit": "4",
            "unusable": True,
        }
    ) == LtsCounts(hours_written=2, outside=3, limit=4)

    assert CsvCounts.from_dict(None) == CsvCounts()
    assert CsvCounts.from_dict(17) == CsvCounts()
    assert CsvCounts.from_dict(
        {
            "rows_parsed": True,
            "rows_derived": "1",
            "cells_written": "2",
            "spread_cells": "3",
            "outside": "4",
            "limit": "5",
            "unusable": "6",
        }
    ) == CsvCounts(
        rows_derived=1,
        cells_written=2,
        spread_cells=3,
        outside=4,
        limit=5,
        unusable=6,
    )


def test_sample_record_rejects_bools_and_non_finite_numbers() -> None:
    sample = SampleRecord.from_dict(
        {
            "at": "2026-06-21T12:00:00+00:00",
            "azimuth": True,
            "elevation": "inf",
            "watt": True,
        }
    )
    assert sample == SampleRecord(
        at=datetime(2026, 6, 21, 12, 0, tzinfo=UTC),
        azimuth=0.0,
        elevation=0.0,
        watt=0,
    )


def test_import_record_from_dict_handles_missing_groups_and_bad_csv() -> None:
    assert ImportRecord.from_dict(None) is None
    assert ImportRecord.from_dict({}) is None
    assert ImportRecord.from_dict({"kind": ""}) is None
    assert ImportRecord.from_dict({"kind": "history"}) is None
    assert ImportRecord.from_dict({"kind": "csv", "counts": {"csv": "bad"}}) is None

    history = ImportRecord.from_dict(
        {
            "kind": "history",
            "duration": "inf",
            "finished": None,
            "counts": {},
            "options": {
                "include_lts": True,
                "spread_hours": False,
                "fill_only": True,
            },
            "window": {"start": "s", "end": "e"},
        }
    )
    assert history == ImportRecord(
        kind="history",
        duration=0.0,
        finished="",
        window=ImportWindow(start="s", end="e"),
        include_lts=True,
        spread_hours=False,
        fill_only=True,
    )

    partial = ImportRecord.from_dict(
        {
            "kind": "history",
            "duration": 1.5,
            "finished": "now",
            "counts": {"raw": {"merged": 3}},
        }
    )
    assert partial is not None
    assert partial.raw == RawCounts(merged=3)
    assert partial.lts is None

    csv = ImportRecord.from_dict(
        {
            "kind": "csv",
            "duration": 2,
            "finished": "done",
            "counts": {"csv": {"rows_parsed": 2, "rows_derived": 1}},
            "file": 123,
            "row_times": {"first": "a"},
            "options": None,
        }
    )
    assert csv == ImportRecord(
        kind="csv",
        duration=2.0,
        finished="done",
        row_times=None,
        csv=CsvCounts(rows_parsed=2, rows_derived=1),
    )


def test_import_record_view_properties_cover_empty_and_nested_records() -> None:
    empty = ImportRecord(kind="history", duration=0.0, finished="")
    assert empty.start is None
    assert empty.end is None
    assert empty.raw_samples == 0
    assert empty.lts_samples == 0
    assert empty.lts_hours == 0
    assert empty.derived_samples == 0
    assert empty.csv_rows == 0
    assert empty.spread_cells == 0
    assert empty.outside == 0
    assert empty.limit == 0

    history = ImportRecord(
        kind="history",
        duration=1.0,
        finished="done",
        window=ImportWindow(start="s", end="e"),
        raw=RawCounts(usable=5, merged=4, outside=2, limit=3, unusable=1),
        lts=LtsCounts(
            values=6,
            hours_written=2,
            cells_written=7,
            filled_skipped=1,
            outside=1,
            limit=2,
        ),
    )
    assert history.start == "s"
    assert history.end == "e"
    assert history.raw_samples == 4
    assert history.lts_samples == 7
    assert history.lts_hours == 2
    assert history.derived_samples == 0
    assert history.csv_rows == 0
    assert history.spread_cells == 7
    assert history.outside == 3
    assert history.limit == 5

    csv = ImportRecord(
        kind="csv",
        duration=1.0,
        finished="done",
        file="a.csv",
        row_times=RowTimes(first="f", last="l"),
        csv=CsvCounts(
            rows_parsed=9,
            rows_derived=4,
            cells_written=5,
            spread_cells=2,
            outside=6,
            limit=7,
            unusable=8,
        ),
    )
    assert csv.start is None
    assert csv.end is None
    assert csv.raw_samples == 5
    assert csv.lts_samples == 0
    assert csv.lts_hours == 0
    assert csv.derived_samples == 4
    assert csv.csv_rows == 9
    assert csv.spread_cells == 2
    assert csv.outside == 6
    assert csv.limit == 7
