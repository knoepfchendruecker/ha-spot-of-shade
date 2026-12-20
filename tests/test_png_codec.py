"""Tests for the PNG writer and the storage codec."""

from __future__ import annotations

import struct
import zlib

import pytest
from spot_of_shade.codec import decode, encode
from spot_of_shade.heatmap import Grid
from spot_of_shade.png import encode_gray


def read_png(payload: bytes) -> tuple[int, int, bytes]:
    """Minimal PNG reader for grey-scale images (test helper)."""
    assert payload[:8] == b"\x89PNG\r\n\x1a\n"
    offset = 8
    width = height = 0
    idat = b""
    while offset < len(payload):
        (length,) = struct.unpack(">I", payload[offset : offset + 4])
        tag = payload[offset + 4 : offset + 8]
        chunk = payload[offset + 8 : offset + 8 + length]
        crc_end = offset + 12 + length
        crc = struct.unpack(">I", payload[offset + 8 + length : crc_end])[0]
        assert crc == zlib.crc32(tag + chunk) & 0xFFFFFFFF
        offset += 12 + length
        if tag == b"IHDR":
            width, height, depth, colour, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            assert depth == 8
            assert colour == 0
            assert interlace == 0
        elif tag == b"IDAT":
            idat += chunk
    raw = zlib.decompress(idat)
    pixels = bytearray()
    stride = width + 1
    for row in range(height):
        line = raw[row * stride : (row + 1) * stride]
        assert line[0] == 0  # filter type None
        pixels += line[1:]
    return width, height, bytes(pixels)


def test_default_dimensions_and_content() -> None:
    pixels = bytes([0, 100, 200, 255, 1, 2, 3, 4])
    payload = encode_gray(4, 2, pixels)
    width, height, decoded = read_png(payload)
    assert (width, height) == (4, 2)
    assert decoded == pixels


def test_scaling_duplicates_pixels() -> None:
    pixels = bytes([10, 20, 30, 40])
    payload = encode_gray(2, 2, pixels, scale=3)
    width, height, decoded = read_png(payload)
    assert (width, height) == (6, 6)
    assert decoded[0:3] == b"\x0a\x0a\x0a"
    assert decoded[0:6] == bytes([10, 10, 10, 20, 20, 20])
    assert decoded[6:12] == bytes([10, 10, 10, 20, 20, 20])


def test_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        encode_gray(2, 2, b"\x00")
    with pytest.raises(ValueError):
        encode_gray(2, 2, b"\x00\x00\x00\x00", scale=0)
    with pytest.raises(ValueError):
        encode_gray(0, 1, b"")


def test_full_size_heatmap_encodes() -> None:
    pixels = bytes(range(256)) * 135  # 34 560 bytes
    payload = encode_gray(360, 96, pixels)
    width, height, decoded = read_png(payload)
    assert (width, height) == (360, 96)
    assert decoded == pixels


def test_codec_round_trip() -> None:
    maxima = [0, 12, 345, -1, 65_534]
    counts = [0, 1, 700, 0, 65_535]
    payload = encode(maxima, counts)
    assert isinstance(payload, str)
    decoded_maxima, decoded_counts = decode(payload, len(maxima))
    assert decoded_maxima == maxima
    assert decoded_counts == counts


def test_codec_round_trip_full_grid() -> None:
    size = 360 * 96
    maxima = [i % 4000 - 1 for i in range(size)]
    counts = [i % 3 for i in range(size)]
    payload = encode(maxima, counts)
    assert len(payload) < 200_000
    assert decode(payload, size) == (maxima, counts)


def test_codec_rejects_wrong_size() -> None:
    payload = encode([1, 2, 3], [1, 1, 1])
    with pytest.raises(ValueError):
        decode(payload, 4)


def test_decode_rejects_a_truncated_stream() -> None:
    """All bytes present but the zlib trailer missing must not pass as valid."""
    import base64

    grid = Grid(
        azimuth_min=0,
        azimuth_span=2,
        elevation_min=0,
        elevation_max=1,
        cell_size=1,
    )
    payload = encode([1, 2, -1, 3], [1, 2, 0, 4])
    raw = base64.b64decode(payload)
    broken = base64.b64encode(raw[:-4]).decode()  # adler32 cut off
    with pytest.raises(ValueError):
        decode(broken, grid.size)


def test_decode_tells_zlib_how_much_output_it_may_produce(monkeypatch) -> None:
    """The bound has to reach zlib, not only the length check afterwards."""
    from spot_of_shade import codec

    real = codec.zlib.decompressobj
    seen: dict[str, int] = {}

    class Spy:
        def __init__(self, *args, **kwargs):
            self._inner = real(*args, **kwargs)

        def decompress(self, data, max_length=0):
            seen["max_length"] = max_length
            return self._inner.decompress(data, max_length)

        def __getattr__(self, name):
            return getattr(self._inner, name)

    monkeypatch.setattr(codec.zlib, "decompressobj", Spy)
    grid = Grid(
        azimuth_min=0,
        azimuth_span=2,
        elevation_min=0,
        elevation_max=1,
        cell_size=1,
    )
    decode(encode([1, 2, -1, 3], [1, 2, 0, 4]), grid.size)
    assert seen["max_length"] == grid.size * 6 + 1


def test_decode_stops_a_payload_that_expands_past_the_expected_size() -> None:
    """A damaged store must not be able to blow up memory before the length check."""
    import base64

    grid = Grid(
        azimuth_min=0,
        azimuth_span=2,
        elevation_min=0,
        elevation_max=1,
        cell_size=1,
    )
    expected = grid.size * 6
    oversized = base64.b64encode(zlib.compress(b"\x00" * (expected * 1000))).decode()
    with pytest.raises(ValueError):
        decode(oversized, grid.size)


@pytest.mark.parametrize(
    "payload",
    ["", "not base64 !!", "AAAA", "eJxjZgYAAAEAAQ=="],
)
def test_codec_reports_corruption_as_value_error(payload: str) -> None:
    with pytest.raises(ValueError):
        decode(payload, 4)


def test_encode_refuses_bad_arrays() -> None:
    from spot_of_shade import codec
    from spot_of_shade.heatmap import MAX_VALUE

    with pytest.raises(ValueError):
        encode([1], [1, 2])
    with pytest.raises(ValueError):
        too_many = codec._MAX_CELLS + 1
        encode([0] * too_many, [0] * too_many)
    with pytest.raises(ValueError):
        encode([MAX_VALUE + 1], [1])


def test_png_refuses_the_size_limits() -> None:
    from spot_of_shade.png import MAX_DIMENSION, MAX_PIXELS

    with pytest.raises(ValueError):
        encode_gray(MAX_DIMENSION, 1, b"\x00" * MAX_DIMENSION, scale=2)
    with pytest.raises(ValueError):
        width = height = 4000
        assert width * height > MAX_PIXELS
        encode_gray(width, height, b"\x00" * (width * height))
