"""Merge policy of the import pipeline.

The planner decides where and when an imported value lands; this module decides
whether it is written into the heatmap: real measurements versus estimates,
protection of pre-existing cells, competition between estimates of one import,
and the CSV span / hourly arc merge loops.  It is free of Home Assistant
imports so tests can drive it with a plain grid and fake sinks.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from .heatmap import Grid

if TYPE_CHECKING:
    from .backfill import HourPlan, SpanPlan

#: a value says nothing about a longer gap than this, so the arc stops here
SPREAD_LIMIT = timedelta(hours=1)


def classify_measurement(
    grid: Grid, max_power: int, azimuth: float, elevation: float, watt: float
) -> str:
    """Why a measurement is taken or dropped: ok, outside or limit."""
    if not grid.contains(azimuth, elevation):
        return "outside"
    if max_power and watt > max_power:
        return "limit"
    return "ok"


@dataclass(frozen=True)
class Ingest:
    """Everything an import needs to place a measurement, without the runtime.

    Passing these fields instead of the runtime keeps this module free of the
    runtime's other responsibilities and lets a test build an ingest with a plain
    grid and a fake sink.
    """

    grid: Grid
    sun: Callable[[datetime], tuple[float, float]]
    add: Callable[..., bool]
    max_power: int = 0
    #: writer for estimates, when the caller separates them from real
    #: measurements (defaults to ``add`` for plain callers/tests)
    estimate_add: Callable[..., bool] | None = None
    #: says whether a cell already holds data.  While set, an estimate only
    #: writes empty cells: an hourly value spread into a band must not raise the
    #: maximum of a finer measurement, which would make the picture look coarser.
    filled: Callable[[int], bool] | None = None
    #: cells this ingest wrote when they were empty, with the highest value
    #: written there so far (direct sample or spread estimate).  Within one CSV
    #: import these compete by maximum; cells that held data before stay
    #: protected by ``filled``.
    _owned: dict[int, float] = field(
        default_factory=dict, repr=False, compare=False
    )

    def merge_csv_sample(
        self,
        azimuth: float,
        elevation: float,
        watt: float,
        *,
        at: datetime | None = None,
    ) -> bool:
        """Write a direct CSV sample, competing in cells that were empty."""
        cell = self.grid.cell(azimuth, elevation)
        if cell is None:
            return False
        owned = cell in self._owned
        had_data = False if owned or self.filled is None else self.filled(cell)
        if not self.add(azimuth, elevation, watt, at=at):
            return False
        if self.filled is not None and (owned or not had_data):
            self._owned[cell] = max(self._owned.get(cell, -math.inf), watt)
        return True

    def merge_raw_measurement(
        self,
        azimuth: float,
        elevation: float,
        watt: float,
        *,
        at: datetime | None = None,
    ) -> bool:
        """Write a direct recorder measurement that hourly estimates leave alone."""
        if not self.add(azimuth, elevation, watt, at=at):
            return False
        cell = self.grid.cell(azimuth, elevation)
        if self.filled is not None and cell is not None:
            # fine measurement: no later hourly estimate may raise it
            self._owned.pop(cell, None)
        return True

    def _write_estimate(
        self,
        cell: int,
        azimuth: float,
        elevation: float,
        watt: float,
        *,
        at: datetime | None = None,
    ) -> bool:
        """Write a spread estimate; cells this ingest owns compete by maximum."""
        if self.filled is not None:
            previous = self._owned.get(cell)
            if previous is None:
                if self.filled(cell):
                    # the cell held data before the import or was written by a
                    # path outside this ingest
                    return False
            elif watt <= previous:
                return False
        writer = self.estimate_add or self.add
        if writer(azimuth, elevation, watt, at=at):
            if self.filled is not None:
                self._owned[cell] = max(
                    self._owned.get(cell, -math.inf), watt
                )
            return True
        return False

    def classify(self, azimuth: float, elevation: float, watt: float) -> str:
        """Why a measurement is taken or dropped: ok, outside or limit."""
        return classify_measurement(
            self.grid, self.max_power, azimuth, elevation, watt
        )

    def merge_span(
        self,
        start: datetime,
        end: datetime | None,
        watt: float,
        *,
        plan: SpanPlan | None = None,
    ) -> tuple[int, int, str]:
        """Merge one value at a moment, optionally along the arc up to ``end``.

        The arc stops at the next sample and after ``SPREAD_LIMIT``: a value says
        nothing about a longer gap. Only cells above the horizon take part - a
        solar value spread into the twilight would stay there forever, because
        maxima never decay - while the sample itself is always written where the
        sun was.
        """
        if plan is None:
            from .backfill import _plan_span

            plan = _plan_span(self.grid, self.sun, start, end, watt)
        azimuth, elevation = plan.azimuth, plan.elevation
        written = 0
        arc = 0
        verdict = self.classify(azimuth, elevation, watt)
        # an ok arc cell makes the row "reached" even when nothing is written,
        # so a row that only touches occupied cells is neither outside nor over
        # the limit
        reached = verdict == "ok"
        cell = self.grid.cell(azimuth, elevation)
        if reached and self.merge_csv_sample(
            azimuth, elevation, watt, at=start
        ):
            written = 1
        if end is None or end <= start:
            return written, arc, verdict
        if watt <= 0:
            # a zero watt sample is a real dot, but spreading it would invent
            # dark cells that never recover where no higher estimate reaches
            return written, arc, ("ok" if reached else verdict)

        seen: set[int] = set()
        if cell is not None:
            seen.add(cell)
        stop = min(end, start + SPREAD_LIMIT)
        if stop <= start:
            return written, arc, ("ok" if reached else verdict)
        for at, label_azimuth, label_elevation in plan.cells:
            azimuth_value = float(label_azimuth)
            elevation_value = float(label_elevation)
            cell = self.grid.cell(azimuth_value, elevation_value)
            if cell is None or cell in seen:
                continue
            seen.add(cell)
            if self.classify(azimuth_value, elevation_value, watt) != "ok":
                continue
            reached = True
            if self._write_estimate(
                cell, azimuth_value, elevation_value, watt, at=at
            ):
                written += 1
                arc += 1
        return written, arc, ("ok" if reached else verdict)

    def merge_hour(
        self,
        hour_start: datetime,
        watt: float,
        *,
        spread: bool,
        plan: HourPlan | None = None,
    ) -> tuple[int, str, int]:
        """Merge one hourly statistics value, optionally along the hour's arc.

        An hourly value belongs to one unknown moment of that hour; the sun moves
        up to 15 degrees in azimuth meanwhile.  Writing it into every cell the sun
        crosses keeps the band continuous instead of leaving one dot per hour, at
        the price of being an estimate.  Each cell is written once per
        hour, so the counter stays comparable to a real measurement per cell.

        Unlike ``merge_span`` this has no horizon guard: the hour's arc *is* the
        value's whole uncertainty range, night part included, and the statistics
        only carry hours the recorder kept. A CSV value is an instantaneous sample,
        so smearing it past sunset would invent cells that stay forever (maxima
        never decay).
        """
        if plan is None or (plan.midpoint is None) != spread:
            # a plan built for the other mode does not describe this merge
            from .backfill import _plan_hour

            plan = _plan_hour(self.grid, self.sun, hour_start, spread=spread)
        if not spread:
            midpoint = plan.midpoint
            if midpoint is None:  # defensive; the rebuilt plan always has one
                midpoint = self.sun(hour_start + timedelta(minutes=30))
            azimuth, elevation = midpoint
            verdict = self.classify(azimuth, elevation, watt)
            if verdict != "ok":
                return 0, verdict, 0
            cell = self.grid.cell(azimuth, elevation)
            if cell is None:
                return 0, "ok", 1
            if self._write_estimate(cell, azimuth, elevation, watt):
                return 1, "ok", 0
            return 0, "ok", 1

        seen: set[int] = set()
        written = 0
        skipped = 0
        verdict = "outside"
        reached = False
        for _at, label_azimuth, label_elevation in plan.cells:
            azimuth = float(label_azimuth)
            elevation = float(label_elevation)
            cell = self.grid.cell(azimuth, elevation)
            if cell is not None and cell not in seen:
                seen.add(cell)
                cell_verdict = self.classify(azimuth, elevation, watt)
                if cell_verdict == "ok":
                    reached = True
                    if self._write_estimate(cell, azimuth, elevation, watt):
                        written += 1
                    else:
                        skipped += 1
                else:
                    verdict = cell_verdict
        if reached:
            verdict = "ok"
        return written, verdict, skipped
