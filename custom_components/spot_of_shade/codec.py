"""Compact storage codec for the heatmap arrays.

The heatmap of a one-degree grid over the full circle holds 65 160 cells.
Storing that as JSON numbers would bloat ``.storage``; instead the maxima
(uint32, ``0xFFFFFFFF`` marks "no data") and the counts (uint16) are packed,
deflated and base64 encoded into a single string.

Free of Home Assistant imports so it can be unit tested standalone.
"""

from __future__ import annotations

import base64
import binascii
import struct
import zlib
from collections.abc import Sequence

from .heatmap import MAX_COUNT, MAX_VALUE

CODEC_NAME = "u32u16-zlib-b64"
NO_VALUE_U32 = 0xFFFFFFFF
MAX_CATALOGUED_VALUE = MAX_VALUE
_MAX_CELLS = 2_000_000


def encode(maxima: Sequence[int], counts: Sequence[int]) -> str:
    """Pack maxima and counts into a base64 string."""
    if len(maxima) != len(counts):
        raise ValueError("maxima and counts must have the same length")
    if len(maxima) > _MAX_CELLS:
        raise ValueError(f"refusing to encode {len(maxima)} cells")

    if any(value > MAX_CATALOGUED_VALUE for value in maxima):
        raise ValueError(f"maximum above storage limit {MAX_CATALOGUED_VALUE}")
    packed_maxima = struct.pack(
        f"<{len(maxima)}I",
        *(
            NO_VALUE_U32
            if value < 0
            else int(value)
            for value in maxima
        ),
    )
    packed_counts = struct.pack(
        f"<{len(counts)}H",
        *(min(int(count), MAX_COUNT) for count in counts),
    )
    return base64.b64encode(zlib.compress(packed_maxima + packed_counts, 9)).decode(
        "ascii"
    )


def decode(payload: str, size: int) -> tuple[list[int], list[int]]:
    """Unpack a payload created by :func:`encode`.

    Any damage (bad base64, broken zlib stream, wrong length) is reported as
    ``ValueError`` so callers can decide to start over instead of failing.
    """
    expected = size * 4 + size * 2
    try:
        compressed = base64.b64decode(payload.encode("ascii"), validate=True)
        # bounded on purpose: a damaged or crafted store could otherwise expand a
        # tiny payload to megabytes before the length check gets to see it
        decompressor = zlib.decompressobj()
        raw = decompressor.decompress(compressed, expected + 1)
    except (binascii.Error, zlib.error, ValueError, UnicodeEncodeError) as err:
        raise ValueError(f"cannot decode payload: {err}") from err
    # eof is only true once zlib saw the stream's end and checked its checksum;
    # a stream that stops before the trailer delivers all bytes but is damaged
    if len(raw) != expected or decompressor.unconsumed_tail or not decompressor.eof:
        raise ValueError(f"expected {expected} bytes, got {len(raw)}")
    maxima = list(struct.unpack_from(f"<{size}I", raw, 0))
    counts = list(struct.unpack_from(f"<{size}H", raw, size * 4))
    return (
        [-1 if value == NO_VALUE_U32 else value for value in maxima],
        counts,
    )
