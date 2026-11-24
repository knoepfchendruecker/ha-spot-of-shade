"""Tests for the tolerant CSV parser and the export format."""

from __future__ import annotations

from datetime import datetime, timezone

from wattmap.csvimport import encode_rows, moment, parse_rows


def _places(text: str) -> list[tuple[float, float, float]]:
    """The positional rows as triples - the shape this file had before moments."""
    return [
        (row.azimuth, row.elevation, row.watt)
        for row in parse_rows(text)
        if row.azimuth is not None and row.elevation is not None
    ]


def _moments(text: str) -> list[tuple[datetime, float]]:
    """The timestamped rows as (moment, watt)."""
    return [(row.at, row.watt) for row in parse_rows(text) if row.at is not None]


def test_plain_three_columns() -> None:
    assert _places("180,30,420\n181,31,410\n") == [
        (180.0, 30.0, 420.0),
        (181.0, 31.0, 410.0),
    ]


def test_header_is_skipped() -> None:
    text = "azimuth,elevation,watt\n180,30,420\n"
    assert _places(text) == [(180.0, 30.0, 420.0)]


def test_semicolon_and_decimal_comma() -> None:
    text = "Azimut;Elevation;Watt\n180,5;30,25;420,5\n"
    assert _places(text) == [(180.5, 30.25, 420.5)]


def test_tab_separated_with_timestamp() -> None:
    text = "2026-06-21T12:00:00+02:00\t180\t30\t420\n"
    assert _places(text) == [(180.0, 30.0, 420.0)]


def test_comma_with_timestamp_column() -> None:
    text = '"2026-06-21T12:00:00","180","30","420"\n'
    assert _places(text) == [(180.0, 30.0, 420.0)]


def test_bom_and_crlf() -> None:
    text = '\ufeff"time","azimuth","elevation","watt"\r\n"2026-06-21T12:00:00","180","30","420"\r\n'
    assert _places(text) == [(180.0, 30.0, 420.0)]


def test_thousands_separator() -> None:
    assert _places('180,30,"1.234,5"\n') == [(180.0, 30.0, 1234.5)]
    assert _places('180,30,"1,234.5"\n') == [(180.0, 30.0, 1234.5)]


def test_broken_lines_are_skipped() -> None:
    text = "180,30,420\n\nnonsense\n180,,420\n181,31,410\n"
    assert _places(text) == [(180.0, 30.0, 420.0), (181.0, 31.0, 410.0)]


def test_negative_values_survive_parsing() -> None:
    assert _places("180,-5,-120\n") == [(180.0, -5.0, -120.0)]


def test_empty_input() -> None:
    assert _places("") == []


def test_export_round_trip() -> None:
    rows = iter([(180.5, 30.5, 420, 7), (181.5, 31.5, 410, 2)])
    text = encode_rows(rows)
    assert text.splitlines()[0] == "azimuth,elevation,watt,count"
    assert _places(text) == [(180.5, 30.5, 420.0), (181.5, 31.5, 410.0)]


def test_headerless_semicolon_with_decimal_commas() -> None:
    """The commas are decimal separators, the semicolon is the delimiter."""
    assert _places("180,5;30,25;420,5\n181,5;31,25;410,5\n") == [
        (180.5, 30.25, 420.5),
        (181.5, 31.25, 410.5),
    ]


def test_header_with_decimal_commas_only_in_data() -> None:
    text = "Azimut;Elevation;Watt\n180,5;30,25;420,5\n"
    assert _places(text) == [(180.5, 30.25, 420.5)]


def test_quoted_decimal_comma_with_comma_delimiter() -> None:
    text = '"180,5","30,25","420,5"\n'
    assert _places(text) == [(180.5, 30.25, 420.5)]


def test_timestamp_and_decimal_comma_with_semicolon() -> None:
    text = "2026-06-21T12:00:00+02:00;180,5;30,25;420,5\n"
    assert _places(text) == [(180.5, 30.25, 420.5)]


def test_non_finite_numbers_are_skipped() -> None:
    text = "180,30,nan\n180,30,inf\n180,30,-inf\n180,30,100\n"
    assert _places(text) == [(180.0, 30.0, 100.0)]


def test_a_moment_and_a_watt_become_a_row_without_a_place() -> None:
    """What a one-column export from a time series database looks like."""
    rows = _moments("2026-11-24T01:09:35Z,420\n")
    assert rows == [(datetime(2026, 11, 24, 1, 9, 35, tzinfo=timezone.utc), 420.0)]
    assert _places("2026-11-24T01:09:35Z,420\n") == []


def test_a_timestamp_without_a_zone_is_utc() -> None:
    assert moment("2026-11-24T01:09:35") == datetime(
        2026, 11, 24, 1, 9, 35, tzinfo=timezone.utc
    )


def test_nanoseconds_are_accepted() -> None:
    """Influx writes RFC3339 with nine digits; fromisoformat truncates them."""
    parsed = moment("2026-11-24T01:09:35.123456789Z")
    assert parsed == datetime(
        2026, 11, 24, 1, 9, 35, 123456, tzinfo=timezone.utc
    )


def test_epochs_in_every_unit() -> None:
    expected = datetime(2026, 11, 24, 1, 9, 35, tzinfo=timezone.utc)
    seconds = expected.timestamp()
    for unit in (1, 1e3, 1e6, 1e9):
        value = f"{int(seconds * unit)}"
        assert moment(value) == expected, unit


def test_a_small_number_is_not_a_moment() -> None:
    """180 is an azimuth, not an epoch in 1970 - and a 2-column row has no place."""
    assert moment("180") is None
    assert _moments("180,420\n") == []
    # three columns stay positional
    assert _places("180,30,420\n") == [(180.0, 30.0, 420.0)]


def test_annotations_and_header_lines_are_skipped() -> None:
    """Influx' annotated CSV: three comment lines, then a real header."""
    text = (
        "#datatype,string,long,double\n"
        "#group,false,false,false\n"
        ",result,table,_value\n"
        ",_result,0,420.5\n"
        "2026-11-24T01:09:35Z,420\n"
    )
    assert _moments(text) == [
        (datetime(2026, 11, 24, 1, 9, 35, tzinfo=timezone.utc), 420.0)
    ]


def test_a_timestamp_in_front_of_a_triple_keeps_the_moment() -> None:
    rows = list(parse_rows("2026-11-24T01:09:35Z,180,30,420\n"))
    assert len(rows) == 1
    assert (rows[0].azimuth, rows[0].elevation, rows[0].watt) == (180.0, 30.0, 420.0)
    assert rows[0].at == datetime(2026, 11, 24, 1, 9, 35, tzinfo=timezone.utc)


def test_a_truncated_triple_is_not_a_watt() -> None:
    """The watt is missing, so nothing may be merged - the azimuth is not a watt."""
    assert list(parse_rows("1700000000,180,30\n")) == []
    assert list(parse_rows("2026-11-24T01:09:35Z,180,30\n")) == []


def test_two_numbers_after_a_moment_are_not_a_watt() -> None:
    assert list(parse_rows("2026-11-24T01:09:35Z,420,1\n")) == []


def test_a_watt_column_first_is_not_mistaken_for_a_position() -> None:
    """`timestamp, watt, azimuth, elevation` must not become azimuth=watt."""
    assert list(parse_rows("2026-11-24T01:09:35Z,420,400,30\n")) == []


def test_an_impossible_position_is_dropped() -> None:
    assert _places("420,30,100\n") == []
    assert _places("180,95,100\n") == []


def test_edge_values_are_not_moments() -> None:
    for value in ("0", "2026", "-1700000000", "1e309", "nan", "180.5"):
        assert moment(value) is None, value
    # a plain date is a moment, at midnight UTC
    assert moment("2026-11-24") == datetime(2026, 11, 24, tzinfo=timezone.utc)
    # and so is the basic ISO format - which is why an 8-digit first cell with two
    # more numbers is a dropped row, not a position
    assert moment("20261124") == datetime(2026, 11, 24, tzinfo=timezone.utc)
    assert list(parse_rows("20261124,30,420\n")) == []
