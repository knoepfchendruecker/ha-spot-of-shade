# Import, horizon, and storage internals

This reference collects implementation detail and design rationale that does
not belong in the user guides. Instructions for users live in
[Importing history](../import.md), [Horizon export](../horizon.md) and
[Data](../data.md).

## Import mechanics

All three import paths parse, compute sun positions and walk arcs in short
batches on an executor thread, so Home Assistant keeps serving the frontend and
its websocket connections while a large import runs; the CPU work still takes
real time. The solar position of a timestamp is computed once for both azimuth
and elevation.

The recorder part reads states one day at a time and is mostly disk I/O: on a
small virtual machine with an SSD, a one-year import took 9–20 s without
*spread hourly values*.

Spreading works on the hourly long-term statistics. It walks each hourly value
along the sun's path in time samples of at most two minutes, visiting every grid
cell the sun crosses between them, whether the cells are finally written or
already filled or lower and skipped. Its cost therefore follows mainly the
number of hourly values; a finer grid adds more cells per arc and can need more
samples. In a test with 8,524 hourly values and 79,994 raw states, the import
reported 20,039 written statistics cells and 142,491 skipped because they were
filled or already at least as high. Without spreading, the statistics contribute
one point per hour; a faster machine finishes the same work sooner.

A CSV is cheaper per row when it carries positions and costs a sun position per
row when it carries only timestamps, more with *Fill gaps between samples* on.
That spread visits every grid cell between two timestamped samples, so a
10-minute series up to the one-hour gap limit leaves no black cells on the sun's
arc even near the summer noon; measured 0 W samples stay single dots instead of
painting dark arcs.

Within one import, estimates and direct CSV samples compete by maximum in cells
that were empty at the start: direct CSV samples with `spread_gaps` estimates,
and hourly statistics estimates (spread arcs or single hour points) with each
other. A low value on one day or hour therefore does not block a higher estimate
from another. Direct recorder measurements written in the same history import
stay protected from hourly estimates. Maxima only ever grow, so an estimate
cannot lower a measurement.

Per one-day window the import prefers the raw states and falls back to the
hourly statistics for the hours without usable raw states. The notification
reports the counts separately: usable and merged values and rejected values
(outside the grid, above the configured maximum, unusable) for raw states;
hourly values, hours and cells written, filled cells skipped and rejected values
for long-term statistics; parsed and derived rows, written and spread cells and
rejected rows for CSV. An import result reports the estimate count as
`spread_cells`, and the record keeps `row_times` (first and last timestamp) only
when the CSV actually carries timestamps. Long-term statistics exist only for
sensors with a `state_class`.

## Horizon estimation internals

The thresholds are relative to two local references so that a single global
share does not overreach. Clear sky at 10° elevation is about a third of clear
sky at noon, so one global share either lets the diffuse floor through low or
lifts unshaded cells out of reach there — the first real run flipped whole
eastern bands to "never" at 20–25 % of the map's best cell while the south
followed the panorama. Against the elevation band, the share means the same
thing at every height: diffuse sky light alone gives 10–20 % of the local clear
sky, so the default 25 % measures direct sunlight and 3 % gives the onset — but
only above the peak floor.

The peak floor is relative to the array's own best cell. On a bifacial array the
rear side delivers a few percent when the sun is just above the horizon, and in
a band that an obstacle shades completely that rear-side light *is* the band's
reference, so the relative test alone cannot see it. One shape of this: a
bifacial array near the ground and facing south-west, where the low winter sun
comes in under the trees and reaches the back of the panels. It produces a little
power at azimuths where a `horizon.txt` would mark the trees as an obstacle —
and that production is genuine. A horizon file describes what stands in front of
the panel, so this export — a production onset, not a horizon — sits deliberately
below the geometric silhouette in the east. No parameter should "fix" that.

The floor is global: raising it to 20 % lifted the real western gap light from
4–7° to 22–31° without making the east honest. A floor limited to the side behind
the array was considered and rejected: a panel orientation is ambiguous to ask
for (0° means vertical in some tools and flat in others), and the reading it
would hide is not an error. 10 % stays.

Smaller guards: a noise floor (2 % of the **median** band reference — the map's
brightest cell is a raw maximum, and one spike would raise the bar for bands it
never touched), and a band reference that ignores its brightest 5 %, because
maxima are monotone and one stuck spike would otherwise hide a whole band. The
anchor of the peak floor gets the same treatment one level up: it is the 95th
percentile of the band references, so the floor follows a typical bright band
rather than the single brightest cell.

## Storage format

The heatmap lives in `.storage/spot_of_shade.<entry_id>` as deflated base64
(uint32 maximum plus uint16 count per cell; a one-degree grid over the full
circle is 65 160 cells at the default elevation floor of −90°, 6 bytes each
before the deflate). Deleting the service deletes the file. The maxima are
uint32 with `0xFFFFFFFF` reserved for "never measured", so a cell holds at most
4 294 967 294 W (about 4.29 GW). A value above that storage limit is discarded
on arrival — it is never clamped or counted. The sample counter saturates at
65 535 per cell; further valid measurements are still accepted: a higher maximum
is stored and the global sample statistics keep counting.

The last import is a nested record: `kind` plus `duration` and `finished`, a
`window` for recorder history (or `file` and optional `row_times` for a CSV with
timestamps), `options` and `counts` grouped by source (`raw`, `lts`, `csv`) with
`usable`/`merged`, written cells or hours, `outside`, `limit` and `unusable`
separately. Older flat `last_import` records are ignored on load and replaced
by the next import.

The status sensor intentionally carries only the card contract fields
(`entry_id`, `power_sensor`, `max_power`), a compact `grid` group and a `stats`
group (`filled_cells`, `samples`, `reference_watt`, `last_sample`); everything
else is in the diagnostics download.
