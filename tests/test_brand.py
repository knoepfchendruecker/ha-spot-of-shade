"""The brand pictures are a contract with Home Assistant, not a preference.

Home Assistant reads ``icon.png`` at 256 px and looks for a doubled ``@2x`` variant
next to it; a picture of the wrong size is not rejected, it just renders blurred or
cropped somewhere. The sizes are read from the PNG header so these tests run
without Pillow, which neither the integration nor the harness depends on.
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

BRAND = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "spot_of_shade"
    / "brand"
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

#: name -> (width, height), the sizes the brand folder is specified for
SPEC = {
    "icon.png": (256, 256),
    "icon@2x.png": (512, 512),
    "logo.png": (512, 256),
    "logo@2x.png": (1024, 512),
}
#: Home Assistant needs these two; the doubled variants are optional
REQUIRED = ("icon.png", "logo.png")


def _size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == PNG_SIGNATURE, f"{path.name} is not a PNG"
    assert header[12:16] == b"IHDR", f"{path.name} does not start with IHDR"
    width, height = struct.unpack(">II", header[16:24])
    return width, height


@pytest.mark.parametrize("name", REQUIRED)
def test_the_required_brand_pictures_exist(name: str) -> None:
    assert (BRAND / name).is_file(), f"brand/{name} is missing"


@pytest.mark.parametrize("name", sorted(SPEC))
def test_a_brand_picture_has_the_specified_size(name: str) -> None:
    path = BRAND / name
    if not path.is_file():
        if name in REQUIRED:
            pytest.fail(f"brand/{name} is missing")
        pytest.skip(f"brand/{name} is optional and not in this tree")
    assert _size(path) == SPEC[name], f"brand/{name} has the wrong size"
