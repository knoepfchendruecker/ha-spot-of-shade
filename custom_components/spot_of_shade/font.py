"""A 5x7 bitmap font, because the image is drawn with the standard library only.

The integration ships no image library, so labels on the heatmap need their own
glyphs.  Five by seven pixels is the classic terminal size: enough for digits and
for the four compass letters, small enough to stay readable when it is scaled
with the image.

A glyph is rows of ``#`` (ink) and ``.`` (nothing), top row first.
"""

from __future__ import annotations

from collections.abc import Iterable

from .const import LABELS_BEARINGS, LABELS_NONE

GLYPH_WIDTH = 5
GLYPH_HEIGHT = 7
GLYPH_GAP = 1

_GLYPHS: dict[str, tuple[str, ...]] = {
    "0": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": ("..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "°": ("##...", "##...", ".....", ".....", ".....", ".....", "....."),
    "-": (".....", ".....", ".....", "#####", ".....", ".....", "....."),
    " ": (".....", ".....", ".....", ".....", ".....", ".....", "....."),
}

#: compass letters per language.  German names east "Ost", so the abbreviation is
#: ``O`` where English has ``E`` - the one letter that really differs.
BEARINGS: dict[str, tuple[str, ...]] = {
    "de": ("N", "NO", "O", "SO", "S", "SW", "W", "NW"),
    "en": ("N", "NE", "E", "SE", "S", "SW", "W", "NW"),
}


def bearings(language: str) -> tuple[str, ...]:
    """The compass letters a language renders (English for anything unknown)."""
    return BEARINGS.get(language.split("-")[0].lower(), BEARINGS["en"])


def bearing_label(azimuth: int, language: str) -> str:
    """Compass name of one of the eight principal directions."""
    return bearings(language)[round(azimuth / 45) % 8]


#: gap between the tick band and the label line
LABEL_PAD = 2


def label_scale(scale: int) -> int:
    """Glyph size for this zoom: the label has to grow with the picture."""
    return max(1, scale // 2)


def label_height(scale: int, labels: str) -> int:
    """Rows the label line adds below the picture (0 when there is no label)."""
    if labels == LABELS_NONE:
        return 0
    # band gap, the glyphs, and the same margin the picture has on its other sides
    return LABEL_PAD + text_height(label_scale(scale)) + 3


def label_step(cell_size: int, scale: int, labels: str) -> int:
    """Degrees between two labelled ticks, widened until the labels fit.

    Ticks and labels use the same step: dropping every other label while the
    ticks stay put looks like a rendering bug, not like a decision.
    """
    base = 45 if labels == LABELS_BEARINGS else 30
    sample = "NW" if labels == LABELS_BEARINGS else "330\u00b0"
    needed = text_width(sample, label_scale(scale)) + 4
    step = base
    while step < 360 and step * scale / cell_size < needed:
        step += base
    return step


def text_width(text: str, scale: int) -> int:
    if not text:
        return 0
    return (len(text) * (GLYPH_WIDTH + GLYPH_GAP) - GLYPH_GAP) * scale


def text_height(scale: int) -> int:
    return GLYPH_HEIGHT * scale


def fits(text: str) -> bool:
    return all(character in _GLYPHS for character in text)


def draw_text(
    buffer: bytearray,
    width: int,
    height: int,
    x: int,
    y: int,
    text: str,
    grey: int,
    scale: int = 1,
) -> None:
    """Paint ``text`` into a ``width`` x ``height`` grey buffer, clipped.

    Every set glyph pixel becomes a ``scale`` x ``scale`` block, so the label
    grows with the image instead of shrinking to nothing at high zoom.
    """
    cursor = x
    for character in text:
        glyph = _GLYPHS.get(character)
        if glyph is None:
            cursor += (GLYPH_WIDTH + GLYPH_GAP) * scale
            continue
        for row, line in enumerate(glyph):
            for column, ink in enumerate(line):
                if ink != "#":
                    continue
                left = cursor + column * scale
                top = y + row * scale
                for dy in range(scale):
                    target_row = top + dy
                    if not 0 <= target_row < height:
                        continue
                    base = target_row * width
                    for dx in range(scale):
                        target = left + dx
                        if 0 <= target < width:
                            buffer[base + target] = grey
        cursor += (GLYPH_WIDTH + GLYPH_GAP) * scale


def missing_glyphs(texts: Iterable[str]) -> set[str]:
    """Characters the font cannot draw - a test uses this instead of a surprise."""
    return {
        character
        for text in texts
        for character in text
        if character not in _GLYPHS
    }
