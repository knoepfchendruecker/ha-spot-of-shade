"""Tests for the tolerant CSV parser and the export format."""

from __future__ import annotations

from wattmap.csvimport import encode_rows, parse_rows


def test_plain_three_columns() -> None:
    assert list(parse_rows("180,30,420\n181,31,410\n")) == [
        (180.0, 30.0, 420.0),
        (181.0, 31.0, 410.0),
    ]


def test_header_is_skipped() -> None:
    text = "azimuth,elevation,watt\n180,30,420\n"
    assert list(parse_rows(text)) == [(180.0, 30.0, 420.0)]


def test_semicolon_and_decimal_comma() -> None:
    text = "Azimut;Elevation;Watt\n180,5;30,25;420,5\n"
    assert list(parse_rows(text)) == [(180.5, 30.25, 420.5)]


def test_tab_separated_with_timestamp() -> None:
    text = "2026-06-21T12:00:00+02:00\t180\t30\t420\n"
    assert list(parse_rows(text)) == [(180.0, 30.0, 420.0)]


def test_comma_with_timestamp_column() -> None:
    text = '"2026-06-21T12:00:00","180","30","420"\n'
    assert list(parse_rows(text)) == [(180.0, 30.0, 420.0)]


def test_bom_and_crlf() -> None:
    text = '\ufeff"time","azimuth","elevation","watt"\r\n"2026-06-21T12:00:00","180","30","420"\r\n'
    assert list(parse_rows(text)) == [(180.0, 30.0, 420.0)]


def test_thousands_separator() -> None:
    assert list(parse_rows('180,30,"1.234,5"\n')) == [(180.0, 30.0, 1234.5)]
    assert list(parse_rows('180,30,"1,234.5"\n')) == [(180.0, 30.0, 1234.5)]


def test_broken_lines_are_skipped() -> None:
    text = "180,30,420\n\nnonsense\n180,,420\n181,31,410\n"
    assert list(parse_rows(text)) == [(180.0, 30.0, 420.0), (181.0, 31.0, 410.0)]


def test_negative_values_survive_parsing() -> None:
    assert list(parse_rows("180,-5,-120\n")) == [(180.0, -5.0, -120.0)]


def test_empty_input() -> None:
    assert list(parse_rows("")) == []


def test_export_round_trip() -> None:
    rows = iter([(180.5, 30.5, 420, 7), (181.5, 31.5, 410, 2)])
    text = encode_rows(rows)
    assert text.splitlines()[0] == "azimuth,elevation,watt,count"
    assert list(parse_rows(text)) == [(180.5, 30.5, 420.0), (181.5, 31.5, 410.0)]


def test_headerless_semicolon_with_decimal_commas() -> None:
    """The commas are decimal separators, the semicolon is the delimiter."""
    assert list(parse_rows("180,5;30,25;420,5\n181,5;31,25;410,5\n")) == [
        (180.5, 30.25, 420.5),
        (181.5, 31.25, 410.5),
    ]


def test_header_with_decimal_commas_only_in_data() -> None:
    text = "Azimut;Elevation;Watt\n180,5;30,25;420,5\n"
    assert list(parse_rows(text)) == [(180.5, 30.25, 420.5)]


def test_quoted_decimal_comma_with_comma_delimiter() -> None:
    text = '"180,5","30,25","420,5"\n'
    assert list(parse_rows(text)) == [(180.5, 30.25, 420.5)]


def test_timestamp_and_decimal_comma_with_semicolon() -> None:
    text = "2026-06-21T12:00:00+02:00;180,5;30,25;420,5\n"
    assert list(parse_rows(text)) == [(180.5, 30.25, 420.5)]


def test_non_finite_numbers_are_skipped() -> None:
    text = "180,30,nan\n180,30,inf\n180,30,-inf\n180,30,100\n"
    assert list(parse_rows(text)) == [(180.0, 30.0, 100.0)]
