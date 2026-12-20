"""Which bounds are worth configuring.

Two sources answer two different questions and a good suggestion needs both:

* the **annual sun path** says where the sun can be at all.  It comes from the
  latitude alone, so it is season-proof - a ten day window in November would
  otherwise recommend a frame that cuts the June evening off.
* the **measurements** say where this sensor actually reports.  That range may
  leave the sun path entirely: an inverter fed by a battery keeps delivering
  after sunset, which shows up as power at negative elevation.

The suggestion is a union, never an intersection: a recommendation that drops
cells the user already has is worse than a frame that is a little too large.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import acos, cos, degrees, radians, sin
from typing import Final

from .heatmap import NO_VALUE, Grid, Heatmap, round_degrees

AXIAL_TILT: Final = 23.44
#: from here towards the polar circle the extreme azimuths come from the
#: grazing moments, not from sunrise: the sun stays up north of the zenith at
#: local midnight, and the sunrise formula cannot see that. The arc is nearly
#: the whole circle anyway, so "no restriction" is the honest answer.
PATH_LIMIT: Final = 62
#: degrees of room left around the measured data, so its edge never sits on the
#: bound (the same rounding that makes a measurement land in a cell twice)
ARC_PADDING: Final = 3
#: a gap this small means the data covers the circle. An inverter that reports all
#: night produced a 12 degree gap here, and the result was a nonsense bound "62 to
#: 50" that is 348 degrees wide but claims to restrict something
FULL_CIRCLE_GAP: Final = 30
#: a cell counts as "used" from this share of the brightest cell upwards; below
#: it the value is noise of a sensor that never really saw the sun
USED_SHARE: Final = 0.02
#: below this elevation there is no light an array can still use: direct light
#: ends at the horizon, the diffuse rest fades out around civil twilight. The
#: band down to 0 degrees produces for every panel, so counting it as "night"
#: made a forecast sensor look like a battery as soon as the grid reached below
#: zero - the arc's feet at -5 to -12 degrees are dusk, not discharge.
NIGHT_LEVEL: Final = -10
#: share of the used cells below the horizon from which the sensor is not a PV
#: sensor (battery, inverter, consumption meter)
NIGHT_SHARE: Final = 0.05


@dataclass(frozen=True, slots=True)
class SunArc:
    """Azimuths the sun passes while it is above the horizon."""

    azimuth_min: int
    azimuth_max: int

    @property
    def span(self) -> int:
        return (self.azimuth_max - self.azimuth_min) % 360


def sun_arc(latitude: float) -> SunArc | None:
    """The azimuth arc of the sun over a year, or None for the full circle.

    ``None`` means "no useful restriction": between the tropics the sun passes
    every azimuth, and inside the polar circles it circles the sky.
    """
    lat = abs(latitude)
    if lat <= AXIAL_TILT:
        # the sun crosses the zenith: it rises and sets at every azimuth
        return None
    if lat >= PATH_LIMIT:
        # midnight sun / polar night, or close enough that the grazing moments
        # decide the extremes
        return None
    ratio = sin(radians(AXIAL_TILT)) / cos(radians(lat))
    offset = degrees(acos(max(-1.0, min(1.0, ratio))))
    if offset <= ARC_PADDING:
        # the sun misses only a sliver over north; a padded arc would wrap into
        # that sliver and claim to be a 6 degree restriction of the full circle
        return None
    # south of the equator the path runs over north, i.e. the same arc rotated
    # by 180 degrees; astral confirms it (at -34: 241..119 instead of 61..299)
    shift = 180 if latitude < 0 else 0
    return SunArc(
        azimuth_min=(round_degrees(offset - ARC_PADDING) + shift) % 360,
        azimuth_max=(round_degrees(360 - offset + ARC_PADDING) + shift) % 360,
    )


def azimuth_anchor(latitude: float) -> int:
    """Where a full-circle grid starts: the seam opposite the noon sun.

    North of the equator the arc sits over the south, so the grid starts at north
    (0, the historic default). South of it the arc runs over north, and a grid
    anchored at 0 would split the band across both edges of the picture. The full
    circle is kept either way - only the column order changes.
    """
    return 180 if latitude < 0 else 0


def full_circle_bounds(latitude: float) -> tuple[int, int]:
    """The (start, end) pair that stores a full circle at the anchored seam."""
    anchor = azimuth_anchor(latitude)
    return anchor, 360 if anchor == 0 else anchor


def sun_top(latitude: float) -> int:
    """Highest elevation the sun reaches at this latitude (summer solstice)."""
    return round_degrees(min(90.0, 90.0 - abs(latitude) + AXIAL_TILT))


def covering_arc(points: Iterable[float]) -> tuple[int, int] | None:
    """Smallest azimuth arc that contains all points, wrap included.

    The arc is the complement of the largest gap between two neighbouring
    points on the circle, so a sensor that reports from 280° to 20° yields
    ``(280, 21)`` - a bound pair that runs over north, exactly the convention
    the grid and the flow already use.

    The end is **exclusive**, because ``Grid.from_bounds`` treats it that way
    (``azimuth_max`` is where the frame stops): returning the last measured
    azimuth would put that whole column outside the suggested frame, and a
    regrid would then drop it for good.
    """
    values = sorted({round_degrees(point) % 360 for point in points})
    if not values:
        return None
    if len(values) == 1:
        return values[0], (values[0] + 1) % 360
    best_gap, best_index = -1, 0
    for index, value in enumerate(values):
        following = values[(index + 1) % len(values)]
        gap = (following - value) % 360
        if gap > best_gap:
            best_gap, best_index = gap, index
    if best_gap <= FULL_CIRCLE_GAP:
        # no real gap left: the data covers the circle
        return None
    start = values[(best_index + 1) % len(values)]
    return start, (values[best_index] + 1) % 360


@dataclass(frozen=True, slots=True)
class Extent:
    """Where the stored heatmap actually has usable measurements."""

    azimuth_min: int
    azimuth_max: int
    elevation_min: int
    elevation_max: int
    used_cells: int
    night_share: float
    #: the numerator behind ``night_share``: published so a reader can recompute
    #: the classification exactly instead of from a rounded ratio
    night_cells: int = 0
    #: used cells above the horizon; a real panel always has some
    sunlit_cells: int = 0
    #: the data covers the circle, so ``(0, 360)`` is not a real arc
    full_circle: bool = False
    #: sides where a used cell touches the current bound, i.e. data may be cut
    clipped: tuple[str, ...] = field(default=())
    #: cell range that carries data, inclusive on both ends
    columns: tuple[int, int] = (0, 0)
    rows: tuple[int, int] = (0, 0)

    def as_dict(self) -> dict[str, object]:
        """The measured box with the numbers the classification rests on.

        The elevation bounds carry the ``ARC_PADDING`` a cell gets on top of the
        highest and lowest measurement; the azimuth bounds are the raw covering
        arc, end-exclusive. ``night_cells`` is published because the rounded share
        at the threshold could otherwise contradict ``is_pv``.
        """
        return {
            "azimuth_min": self.azimuth_min,
            "azimuth_max": self.azimuth_max,
            "elevation_min": self.elevation_min,
            "elevation_max": self.elevation_max,
            "used_cells": self.used_cells,
            "night_share": round(self.night_share, 4),
            "night_cells": self.night_cells,
            "sunlit_cells": self.sunlit_cells,
            "full_circle": self.full_circle,
            "columns": list(self.columns),
            "rows": list(self.rows),
            "clipped": list(self.clipped),
            "is_pv": self.is_pv,
        }

    @property
    def is_pv(self) -> bool:
        # without a single cell above the horizon nothing ever saw the sun: a
        # battery that discharges through dusk only must not pass as a panel
        return self.sunlit_cells > 0 and self.night_share < NIGHT_SHARE


def used_threshold(reference: float) -> int:
    """Minimum maximum that still counts as a used cell.

    Shared with the live crop check so a change to the measure() rule cannot
    make the refresh gate disagree with what measure() actually sees.
    """
    return max(1, int(reference * USED_SHARE))


def measure(heatmap: Heatmap) -> Extent | None:
    """Bounding box of the cells that carry a meaningful maximum.

    Cells above ``USED_SHARE`` of the brightest cell count; the rest is noise
    from a sensor that reports values it never really saw.  ``None`` when
    nothing is usable (an empty map).
    """
    reference = heatmap.reference
    if reference <= 0:
        return None
    threshold = used_threshold(reference)
    grid = heatmap.grid
    azimuths: list[float] = []
    elevations: list[float] = []
    night = 0
    sunlit = 0
    used = 0
    min_column = max_column = None
    min_row = max_row = None
    for index, value in enumerate(heatmap.maxima):
        if value == NO_VALUE or value < threshold:
            continue
        row, column = divmod(index, grid.columns)
        used += 1
        azimuth, elevation = grid.coordinates(index)
        azimuths.append(azimuth)
        elevations.append(elevation)
        if elevation < NIGHT_LEVEL:
            night += 1
        elif elevation > 0:
            sunlit += 1
        min_column = column if min_column is None else min(min_column, column)
        max_column = column if max_column is None else max(max_column, column)
        min_row = row if min_row is None else min(min_row, row)
        max_row = row if max_row is None else max(max_row, row)
    if not azimuths:
        return None
    arc = covering_arc(azimuths)
    azimuth_min, azimuth_max = arc or (0, 360)
    full_circle = arc is None
    clipped: list[str] = []
    if min_column is not None and min_column == 0:
        clipped.append("azimuth_min")
    if max_column is not None and max_column == grid.columns - 1:
        clipped.append("azimuth_max")
    if min_row is not None and min_row == 0:
        clipped.append("elevation_min")
    if max_row is not None and max_row == grid.rows - 1:
        clipped.append("elevation_max")
    if full_circle:
        # a full circle has no azimuth edge to be cut at: the first and last
        # column are neighbours, not a bound
        clipped = [side for side in clipped if not side.startswith("azimuth")]
    return Extent(
        azimuth_min=azimuth_min,
        azimuth_max=azimuth_max,
        elevation_min=round_degrees(min(elevations) - ARC_PADDING),
        elevation_max=round_degrees(max(elevations) + ARC_PADDING),
        used_cells=used,
        night_share=night / used,
        night_cells=night,
        sunlit_cells=sunlit,
        full_circle=full_circle,
        columns=(
            min_column if min_column is not None else 0,
            max_column if max_column is not None else 0,
        ),
        rows=(
            0 if min_row is None else min_row,
            0 if max_row is None else max_row,
        ),
        clipped=tuple(clipped),
    )


#: how much of the sun path the measured box has to cover before the crop may
#: follow the data. Below it the frame stays at the sun path: a December install
#: with three days of measurements would otherwise be cropped to a sliver that
#: hides where the June data will land.
CROP_MIN_SHARE: Final = 0.4


@dataclass(frozen=True, slots=True)
class Window:
    """What part of the grid the picture shows; None means the whole axis."""

    columns: tuple[int, int] | None = None
    rows: tuple[int, int] | None = None

    @property
    def crops(self) -> bool:
        return self.columns is not None or self.rows is not None

    def as_dict(self) -> dict[str, object]:
        return {
            "columns": list(self.columns) if self.columns else None,
            "rows": list(self.rows) if self.rows else None,
        }


def _column_of(grid: Grid, azimuth: float) -> int:
    return min(
        grid.columns - 1,
        max(0, int(((azimuth - grid.azimuth_min) % 360) // grid.cell_size)),
    )


def _row_of(grid: Grid, elevation: float) -> int:
    return min(
        grid.rows - 1,
        max(0, int((elevation - grid.elevation_min) // grid.cell_size)),
    )


def _cells_between(
    grid: Grid, azimuth_min: float, azimuth_max: float
) -> tuple[int, int] | None:
    """Columns an arc covers, or None when it would be two strips.

    Works in offsets from the grid's start.  Mapping the degrees with a plain
    modulo folded an arc that ends at 360 - or that lies before a grid starting
    elsewhere - onto the opposite end and produced an inverted range, which the
    renderer turned into a negative width.
    """
    span = grid.azimuth_span
    lo = (azimuth_min - grid.azimuth_min) % 360
    hi = (azimuth_max - grid.azimuth_min) % 360
    pieces: list[tuple[float, float]] = []
    if hi > lo:
        if lo < span:
            pieces.append((lo, min(hi, span)))
    else:
        # the arc runs over the grid's wrap point: two pieces, or one if the
        # grid itself is shorter than the arc
        if lo < span:
            pieces.append((lo, span))
        if 0 < hi <= span:
            pieces.append((0.0, hi))
    usable = [piece for piece in pieces if piece[1] > piece[0]]
    if len(usable) != 1:
        return None
    start, end = usable[0]
    first = max(0, int(start // grid.cell_size) - 1)
    last = min(grid.columns - 1, int((end - 1) // grid.cell_size) + 1)
    if last < first:
        return None
    return first, last


def _rows_between(
    grid: Grid, elevation_min: float, elevation_max: float
) -> tuple[int, int]:
    return (
        max(0, _row_of(grid, elevation_min) - 1),
        min(grid.rows - 1, _row_of(grid, elevation_max) + 1),
    )


def auto_window(
    *, extent: Extent | None, latitude: float | None, grid: Grid
) -> Window:
    """The crop the data deserves: tight where it is populated, safe where not."""
    if extent is None:
        return Window()
    top = grid.elevation_max
    if latitude is not None:
        top = min(top, sun_top(latitude))
    bottom = min(0, extent.elevation_min)
    rows = _rows_between(grid, bottom, top)

    if extent.full_circle:
        columns = None
    else:
        arc = sun_arc(latitude) if latitude is not None else None
        span = (extent.azimuth_max - extent.azimuth_min) % 360
        share = span / (arc.span if arc and arc.span else 360)
        if share >= CROP_MIN_SHARE:
            start, end = extent.columns
            columns = (max(0, start - 1), min(grid.columns - 1, end + 1))
        elif extent.is_pv and arc is not None:
            # a panel cannot see outside the sun path, so a short window is safe
            columns = _cells_between(grid, arc.azimuth_min, arc.azimuth_max)
        else:
            # a nightly sensor reports where the sun is *not*: a battery
            # discharging into the evening sits over the north, outside the sun
            # path, and cropping to it would hide exactly those cells
            columns = None
    return Window(columns=columns, rows=rows)


def manual_window(
    *,
    azimuth_min: int,
    azimuth_max: int,
    elevation_min: int,
    elevation_max: int,
    grid: Grid,
) -> Window:
    """The window a user typed. A wrapping arc is not cropped: that would be two
    strips with a seam, and the wrap case is rare enough to leave it whole."""
    span = (azimuth_max - azimuth_min) % 360
    columns: tuple[int, int] | None = None
    if 0 < span < 360:
        columns = _cells_between(grid, azimuth_min, azimuth_max)
    rows: tuple[int, int] | None = None
    if elevation_min < elevation_max:
        rows = _rows_between(grid, elevation_min, elevation_max)
    return Window(columns=columns, rows=rows)


def sun_window(*, latitude: float | None, grid: Grid) -> Window:
    """The astronomical day: the sun path, from the horizon to its top."""
    arc = sun_arc(latitude) if latitude is not None else None
    top = sun_top(latitude) if latitude is not None else grid.elevation_max
    columns = (
        _cells_between(grid, arc.azimuth_min, arc.azimuth_max) if arc else None
    )
    return Window(columns=columns, rows=_rows_between(grid, 0, top))


def window_details(grid: Grid, window: Window) -> dict[str, int | bool]:
    """The window in degrees and cells, for the status sensor and the flows."""
    if window.columns:
        first, last = window.columns
        azimuth_min = (grid.azimuth_min + first * grid.cell_size) % 360
        # a span not divisible by the bin leaves a narrower final column; never
        # report degrees beyond the grid's own arc
        end = min((last + 1) * grid.cell_size, grid.azimuth_span)
        azimuth_max = (grid.azimuth_min + end) % 360 or 360
        columns = last - first + 1
    else:
        # no crop: the grid's own range. Only the default grid spans the full
        # circle; a restricted arc (e.g. 300..60) must not be reported as 0..360.
        azimuth_min = grid.azimuth_min
        azimuth_max = (grid.azimuth_min + grid.azimuth_span) % 360 or 360
        columns = grid.columns
    if window.rows:
        first, last = window.rows
        elevation_min = grid.elevation_min + first * grid.cell_size
        elevation_max = min(
            grid.elevation_max, grid.elevation_min + (last + 1) * grid.cell_size
        )
        rows = last - first + 1
    else:
        elevation_min = grid.elevation_min
        elevation_max = grid.elevation_max
        rows = grid.rows
    return {
        "azimuth_min": azimuth_min,
        "azimuth_max": azimuth_max,
        "elevation_min": elevation_min,
        "elevation_max": elevation_max,
        "columns": columns,
        "rows": rows,
        "cropped": window.crops,
    }


def window_for(
    mode: str,
    *,
    extent: Extent | None,
    latitude: float | None,
    grid: Grid,
    manual: dict[str, int] | None = None,
) -> Window:
    """The window for a mode.  Manual without values is no crop, not auto."""
    if mode == "manual":
        if not manual:
            return Window()
        return manual_window(grid=grid, **manual)
    if mode == "off":
        return Window()
    if mode == "sun":
        return sun_window(latitude=latitude, grid=grid)
    return auto_window(extent=extent, latitude=latitude, grid=grid)


@dataclass(frozen=True, slots=True)
class Suggestion:
    """What the flow and the status sensor should propose."""

    azimuth_min: int
    azimuth_max: int
    elevation_min: int
    elevation_max: int
    kind: str  # "pv", "mixed" or "unknown"
    clipped: tuple[str, ...] = field(default=())

    @property
    def is_full_circle(self) -> bool:
        return self.azimuth_min % 360 == self.azimuth_max % 360

    def as_dict(self) -> dict[str, object]:
        return {
            "azimuth_min": self.azimuth_min,
            "azimuth_max": self.azimuth_max,
            "elevation_min": self.elevation_min,
            "elevation_max": self.elevation_max,
            "kind": self.kind,
            "clipped": list(self.clipped),
        }


def suggest(
    *, latitude: float | None, extent: Extent | None, grid: Grid
) -> Suggestion:
    """Combine the sun path with what was measured into one proposal.

    * PV sensors get the sun path: it is season-proof and the panels cannot be
      hit by a sun outside it.
    * Everything else keeps everything it reports - the measured box - because
      an inverter at night is data, not noise.
    """
    arc = sun_arc(latitude) if latitude is not None else None
    top = sun_top(latitude) if latitude is not None else grid.elevation_max
    if extent is None:
        return Suggestion(
            azimuth_min=arc.azimuth_min if arc else 0,
            azimuth_max=arc.azimuth_max if arc else 360,
            elevation_min=max(-90, grid.elevation_min),
            elevation_max=min(89, top),
            kind="unknown",
        )
    if extent.is_pv:
        # only widen downwards when data really sits on the bound: otherwise keep
        # the configured dusk band instead of nudging it by a degree
        elevation_min = grid.elevation_min
        if "elevation_min" in extent.clipped:
            elevation_min = min(elevation_min, extent.elevation_min)
        elif grid.elevation_min <= NIGHT_LEVEL:
            # a full-sky grid has no dusk band to keep, and offering its bottom
            # would propose 90 degrees of empty frame around a panel that stops
            # at dusk. Follow the data down to the night level instead - deep
            # enough for a discharge at dusk, far from the whole sky.
            elevation_min = max(
                grid.elevation_min, min(extent.elevation_min, NIGHT_LEVEL)
            )
        return Suggestion(
            azimuth_min=arc.azimuth_min if arc else 0,
            azimuth_max=arc.azimuth_max if arc else 360,
            elevation_min=max(-90, elevation_min),
            elevation_max=min(89, top),
            kind="pv",
            clipped=extent.clipped,
        )
    if extent.full_circle:
        # padding "0 to 360" would wrap into a six degree sliver over north
        azimuth_min, azimuth_max = 0, 360
    else:
        azimuth_min = (extent.azimuth_min - ARC_PADDING) % 360
        azimuth_max = (extent.azimuth_max + ARC_PADDING) % 360
    return Suggestion(
        azimuth_min=azimuth_min,
        azimuth_max=azimuth_max,
        elevation_min=max(-90, extent.elevation_min),
        elevation_max=min(89, max(extent.elevation_max, 0)),
        kind="mixed",
        clipped=extent.clipped,
    )
