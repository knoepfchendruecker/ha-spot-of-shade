"""Minimal PNG writer for 8-bit grey-scale images.

Standard library only: Home Assistant does not ship an image library, and a
grey-scale heatmap needs nothing more than ``zlib`` and ``struct``.

The image is written with colour type 0 (grey-scale), bit depth 8 and no
interlacing, which every browser decodes.  ``scale`` upsamples with
nearest-neighbour, i.e. every pixel becomes a ``scale`` x ``scale`` block.
"""

from __future__ import annotations

import struct
import zlib

from . import font
from .const import IMAGE_MARGIN, LABELS_DEGREES, MAX_SCALE

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_DIMENSION = 4096
MAX_PIXELS = 12_000_000  # guards a 20x render of a deep grid


def image_size(
    columns: int, rows: int, scale: int, labels: str = LABELS_DEGREES
) -> tuple[int, int]:
    """Pixels of the rendered image: the grid, the frame band, the label line."""
    return (
        columns * scale + 2 * IMAGE_MARGIN,
        rows * scale + 2 * IMAGE_MARGIN + font.label_height(scale, labels),
    )


def encodable_scale(
    columns: int, rows: int, labels: str = LABELS_DEGREES
) -> int:
    """The largest factor whose picture the writer accepts.

    A factor derived by the flow is always below this; the guard is for a stored
    or hand-edited value, so a bad number cannot leave the entry without a
    picture.
    """
    for factor in range(MAX_SCALE, 0, -1):
        width, height = image_size(columns, rows, factor, labels)
        if (
            width <= MAX_DIMENSION
            and height <= MAX_DIMENSION
            and width * height <= MAX_PIXELS
        ):
            return factor
    return 1


def _chunk(tag: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + tag
        + payload
        + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    )


def encode_gray(
    width: int,
    height: int,
    pixels: bytes,
    scale: int = 1,
    compress_level: int = 6,
) -> bytes:
    """Encode grey-scale pixels (row major, top row first) as PNG bytes."""
    if width < 1 or height < 1:
        raise ValueError(f"invalid image size {width}x{height}")
    if len(pixels) != width * height:
        raise ValueError(
            f"expected {width * height} pixels, got {len(pixels)}"
        )
    if not 1 <= scale <= MAX_SCALE:
        raise ValueError(f"scale must be 1..{MAX_SCALE}, got {scale}")
    if width * scale > MAX_DIMENSION or height * scale > MAX_DIMENSION:
        raise ValueError(f"scaled image exceeds {MAX_DIMENSION}px")
    if width * height * scale * scale > MAX_PIXELS:
        raise ValueError(f"scaled image exceeds {MAX_PIXELS} pixels")

    if scale == 1:
        scanlines = [
            b"\x00" + pixels[y * width : (y + 1) * width] for y in range(height)
        ]
        raw = b"".join(scanlines)
    else:
        rows: list[bytes] = []
        for y in range(height):
            row = pixels[y * width : (y + 1) * width]
            stretched = b"".join(row[i : i + 1] * scale for i in range(width))
            line = b"\x00" + stretched
            rows.extend([line] * scale)
        raw = b"".join(rows)

    header = struct.pack(
        ">IIBBBBB",
        width * scale,
        height * scale,
        8,  # bit depth
        0,  # colour type: grey-scale
        0,  # compression
        0,  # filter
        0,  # interlace
    )
    return (
        PNG_SIGNATURE
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw, compress_level))
        + _chunk(b"IEND", b"")
    )
