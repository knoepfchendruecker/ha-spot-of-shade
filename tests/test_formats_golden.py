"""Frozen artifact formats for the refactor safety net.

These tests pin bytes and text that already exist outside the process: the
storage codec string, the PNG writer, CSV export rows and the horizon file.
They describe the wire contract, not an implementation detail - a later change
that alters one of these values breaks existing stores, downloads or tests and
has to be a deliberate decision.
"""

from __future__ import annotations

import base64

from spot_of_shade import horizon
from spot_of_shade.codec import decode, encode
from spot_of_shade.csvimport import encode_rows
from spot_of_shade.heatmap import NO_VALUE, Grid, Heatmap
from spot_of_shade.png import encode_gray

# a wrapping arc, so the export order and anchor rounding are covered too
SAMPLE_GRID = Grid(
    azimuth_min=350,
    azimuth_span=20,
    elevation_min=-5,
    elevation_max=10,
    cell_size=1,
)


def _sample_heatmap() -> Heatmap:
    heatmap = Heatmap.empty(SAMPLE_GRID)
    for azimuth, elevation, watt, count in (
        (350, -5, 0, 1),
        (359, 0, 123, 2),
        (0, 0, 456, 7),
        (9, 3, 45, 1),
        (5, 10, 1000, 3),
    ):
        index = SAMPLE_GRID.cell(azimuth, elevation)
        assert index is not None
        heatmap.maxima[index] = watt
        heatmap.counts[index] = count
    return heatmap


def test_codec_payload_is_frozen() -> None:
    """The storage codec string is part of the compatible store format."""
    maxima = [0, 12, 345, NO_VALUE, 65_534]
    counts = [0, 1, 700, 0, 65_535]
    payload = encode(maxima, counts)
    assert payload == "eNpjYGBg4AHiSEYGhv9A8O8/kMPAyLCHCcQHAG0dCR0="
    assert decode(payload, len(maxima)) == (maxima, counts)


def test_png_encoder_output_is_frozen() -> None:
    """The PNG writer is ours; its bytes must not drift with a refactor."""
    payload = encode_gray(4, 2, bytes([0, 100, 200, 255, 1, 2, 3, 4]))
    assert base64.b64encode(payload) == (
        b"iVBORw0KGgoAAAANSUhEUgAAAAQAAAACCAAAAABawyK/AAAAEklEQVR4nGNgSDnxn4GRiZkF"
        b"AA6wAjZ05HsVAAAAAElFTkSuQmCC"
    )


def test_csv_export_format_is_frozen() -> None:
    """Rows are header plus anchor, watt and count in cell order, UTF-8."""
    text = encode_rows(_sample_heatmap().export_rows())
    assert text == (
        "azimuth,elevation,watt,count\n"
        "350,-5,0,1\n"
        "359,0,123,2\n"
        "0,0,456,7\n"
        "9,3,45,1\n"
        "5,10,1000,3\n"
    )
    assert text.encode("utf-8").startswith(b"azimuth,elevation,watt,count\n")


def test_horizon_text_format_is_frozen() -> None:
    """73 tab-separated lines from 0 to 360, one decimal, final newline."""
    estimated = horizon.estimate(_sample_heatmap())
    expected = "\n".join(
        [
            "0.0\t0.0",
            "5.0\t0.0",
            "10.0\t90.0",
            "15.0\t90.0",
            "20.0\t90.0",
            "25.0\t90.0",
            "30.0\t90.0",
            "35.0\t90.0",
            "40.0\t90.0",
            "45.0\t90.0",
            "50.0\t90.0",
            "55.0\t90.0",
            "60.0\t90.0",
            "65.0\t90.0",
            "70.0\t90.0",
            "75.0\t90.0",
            "80.0\t90.0",
            "85.0\t90.0",
            "90.0\t90.0",
            "95.0\t90.0",
            "100.0\t90.0",
            "105.0\t90.0",
            "110.0\t90.0",
            "115.0\t90.0",
            "120.0\t90.0",
            "125.0\t90.0",
            "130.0\t90.0",
            "135.0\t90.0",
            "140.0\t90.0",
            "145.0\t90.0",
            "150.0\t90.0",
            "155.0\t90.0",
            "160.0\t90.0",
            "165.0\t90.0",
            "170.0\t90.0",
            "175.0\t90.0",
            "180.0\t90.0",
            "185.0\t90.0",
            "190.0\t90.0",
            "195.0\t90.0",
            "200.0\t90.0",
            "205.0\t90.0",
            "210.0\t90.0",
            "215.0\t90.0",
            "220.0\t90.0",
            "225.0\t90.0",
            "230.0\t90.0",
            "235.0\t90.0",
            "240.0\t90.0",
            "245.0\t90.0",
            "250.0\t90.0",
            "255.0\t90.0",
            "260.0\t90.0",
            "265.0\t90.0",
            "270.0\t90.0",
            "275.0\t90.0",
            "280.0\t90.0",
            "285.0\t90.0",
            "290.0\t90.0",
            "295.0\t90.0",
            "300.0\t90.0",
            "305.0\t90.0",
            "310.0\t90.0",
            "315.0\t90.0",
            "320.0\t90.0",
            "325.0\t90.0",
            "330.0\t90.0",
            "335.0\t90.0",
            "340.0\t90.0",
            "345.0\t90.0",
            "350.0\t90.0",
            "355.0\t0.0",
            "360.0\t0.0",
        ]
    ) + "\n"
    assert estimated.as_text() == expected
    assert (estimated.measured, estimated.never, len(estimated.thin)) == (3, 69, 71)
