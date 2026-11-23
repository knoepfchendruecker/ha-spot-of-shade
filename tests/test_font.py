"""The bitmap font: glyph shape, width arithmetic, clipping, compass names."""

from __future__ import annotations

import pytest
from wattmap import font


def test_every_glyph_is_five_by_seven() -> None:
    for character, rows in font._GLYPHS.items():
        assert len(rows) == font.GLYPH_HEIGHT, character
        for row in rows:
            assert len(row) == font.GLYPH_WIDTH, (character, row)
            assert set(row) <= {"#", "."}, (character, row)


def test_labels_never_use_a_missing_glyph() -> None:
    labels = ["0", "90°", "135°", "270°", "-"]
    labels += [name for table in font.BEARINGS.values() for name in table]
    assert font.missing_glyphs(labels) == set()


def test_text_width_scales_with_the_scale() -> None:
    assert font.text_width("", 3) == 0
    assert font.text_width("9", 1) == font.GLYPH_WIDTH
    assert font.text_width("90", 1) == 2 * font.GLYPH_WIDTH + font.GLYPH_GAP
    assert font.text_width("90", 2) == 2 * (2 * font.GLYPH_WIDTH + font.GLYPH_GAP)


def test_draw_text_paints_the_glyph() -> None:
    width, height = 12, 10
    buffer = bytearray(width * height)
    font.draw_text(buffer, width, height, 0, 0, "1", 200, 1)
    # "1" has its ink in the middle column of the first rows
    assert buffer[0 * width + 2] == 200
    assert buffer[0 * width + 1] == 0
    assert sum(1 for value in buffer if value == 200) > 0


def test_draw_text_clips_instead_of_raising() -> None:
    buffer = bytearray(4 * 4)
    font.draw_text(buffer, 4, 4, -3, -3, "80°", 200, 1)
    font.draw_text(buffer, 4, 4, 3, 3, "80°", 200, 1)
    assert all(value in (0, 200) for value in buffer)


def test_draw_text_scales_every_pixel() -> None:
    width, height = 20, 20
    buffer = bytearray(width * height)
    font.draw_text(buffer, width, height, 0, 0, "1", 255, 3)
    # the middle column of row 0 is a solid 3x3 block
    for dy in range(3):
        for dx in range(3):
            assert buffer[dy * width + 6 + dx] == 255


@pytest.mark.parametrize(
    ("azimuth", "language", "expected"),
    [
        (0, "de", "N"),
        (90, "de", "O"),
        (90, "en", "E"),
        (225, "de", "SW"),
        (315, "en", "NW"),
        (90, "de-DE", "O"),
        (90, "fr", "E"),  # unknown language falls back to the English table
    ],
)
def test_bearing_label(azimuth: int, language: str, expected: str) -> None:
    assert font.bearing_label(azimuth, language) == expected
