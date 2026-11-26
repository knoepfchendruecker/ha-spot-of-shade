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

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_SCALE = 10
MAX_DIMENSION = 4096
MAX_PIXELS = 12_000_000  # guards a 10x render of a deep grid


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
