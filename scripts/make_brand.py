"""Generate the brand images (icon and logo) with the integration's own PNG writer.

Run from the repository root:

    python scripts/make_brand.py

The motif is the product: a dark sky with the path of the sun drawn as a grid
whose brightness follows the elevation - exactly what WattMap renders.

The module is loaded directly from its file, so the script works without Home
Assistant (and therefore without voluptuous) being installed.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PNG_MODULE = ROOT / "custom_components" / "wattmap" / "png.py"

_spec = importlib.util.spec_from_file_location("wattmap_png", PNG_MODULE)
assert _spec is not None and _spec.loader is not None
_png = importlib.util.module_from_spec(_spec)
sys.modules["wattmap_png"] = _png
_spec.loader.exec_module(_png)
encode_gray = _png.encode_gray

BRAND_DIR = ROOT / "custom_components" / "wattmap" / "brand"

BACKGROUND = 8
GRID_LINE = 26


def sun_path(x: float) -> float:
    """Normalised elevation of a sun path across the image (0..1)."""
    return max(0.0, math.sin(math.pi * min(max(x, 0.0), 1.0)))


def draw(width: int, height: int, *, cells_x: int, cells_y: int, margin: int) -> bytes:
    pixels = bytearray([BACKGROUND]) * (width * height)

    inner_w = width - 2 * margin
    inner_h = height - 2 * margin
    cell_w = inner_w / cells_x
    cell_h = inner_h / cells_y

    for x in range(width):
        for y in range(height):
            pixels[y * width + x] = BACKGROUND

    # horizontal grid lines
    for row in range(cells_y + 1):
        y = margin + int(row * cell_h)
        if 0 <= y < height:
            for x in range(margin, width - margin):
                pixels[y * width + x] = GRID_LINE
    for column in range(cells_x + 1):
        x = margin + int(column * cell_w)
        if 0 <= x < width:
            for y in range(margin, height - margin):
                pixels[y * width + x] = GRID_LINE

    # the heatmap itself: two sun paths (summer high, winter low) as a ridge
    def paint(column: int, elevation: float, strength: float) -> None:
        if elevation <= 0.02:
            return
        row = round((1 - elevation) * (cells_y - 1))
        for offset, factor in ((0, 1.0), (1, 0.45), (-1, 0.28)):
            target = row + offset
            if not 0 <= target < cells_y:
                continue
            value = int(28 + 227 * strength * factor)
            x0 = margin + int(column * cell_w) + 1
            x1 = margin + int((column + 1) * cell_w)
            y0 = margin + int(target * cell_h) + 1
            y1 = margin + int((target + 1) * cell_h)
            for y in range(y0, min(y1, height - margin)):
                base = y * width
                for x in range(x0, min(x1, width - margin)):
                    pixels[base + x] = max(pixels[base + x], min(255, value))

    for column in range(cells_x):
        x_centre = (column + 0.5) / cells_x
        summer = sun_path(x_centre)
        paint(column, summer, 0.45 + 0.55 * summer)
        paint(column, summer * 0.55, 0.22 + 0.2 * summer)

    # the sun as a filled disc at the peak
    centre_x = width / 2
    centre_y = margin + (1 - sun_path(0.5)) * inner_h
    radius = max(3.0, min(width, height) * 0.055)
    for y in range(
        max(0, int(centre_y - radius)), min(height, int(centre_y + radius) + 1)
    ):
        for x in range(
            max(0, int(centre_x - radius)), min(width, int(centre_x + radius) + 1)
        ):
            if (x - centre_x) ** 2 + (y - centre_y) ** 2 <= radius**2:
                pixels[y * width + x] = 255

    return bytes(pixels)


def main() -> None:
    BRAND_DIR.mkdir(parents=True, exist_ok=True)

    icon = draw(256, 256, cells_x=9, cells_y=7, margin=26)
    (BRAND_DIR / "icon.png").write_bytes(encode_gray(256, 256, icon))

    logo = draw(512, 256, cells_x=13, cells_y=7, margin=22)
    (BRAND_DIR / "logo.png").write_bytes(encode_gray(512, 256, logo))

    print(f"written to {BRAND_DIR}")


if __name__ == "__main__":
    main()
