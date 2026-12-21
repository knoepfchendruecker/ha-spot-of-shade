# Import, horizon, and storage internals

This reference collects implementation detail and design rationale that does
not belong in the user guides. Instructions for users live in
[Importing history](../import.md), [Horizon export](../horizon.md) and
[Data](../data.md).

## Import mechanics

### Execution and timing

- All three import paths parse, compute sun positions and walk arcs in short
  batches on an executor thread. Home Assistant keeps serving the frontend and
  its websocket connections while a large import runs; the CPU work still takes
  real time.
- The solar position of a timestamp is computed once for both azimuth and
  elevation.
- The recorder part reads states one day at a time and is mostly disk I/O: on a
  small virtual machine with an SSD, a one-year import took 9–20 s without
  *spread hourly values*. These timings depend on the hardware; a faster machine
  finishes the same work sooner.

### Hourly spreading

- With *spread hourly values* on, each hourly statistic walks the sun's path in
  time samples of at most two minutes and visits every grid cell the sun crosses
  between them. Cells are visited whether they are finally written, already
  filled, or lower and skipped. Cost follows mainly the number of hourly values;
  a finer grid adds more cells per arc and can need more samples.
- With spreading off, each hourly statistic contributes one point at the middle
  of its hour instead of an arc.
- Measured example: with 8,524 hourly values and 79,994 raw states, the import
  reported 20,039 written statistics cells and 142,491 skipped because they were
  filled or already at least as high.

### CSV gap filling

- A CSV row that carries a position needs no sun position; a timestamp-only row
  costs one sun position lookup.
- With *Fill gaps between samples* on, the spread visits every grid cell between
  two timestamped samples. A 10-minute series up to the one-hour gap limit leaves
  no black cells on the sun's arc, even near the summer noon. Measured 0 W
  samples stay single dots instead of painting dark arcs.
- A positional row in between ends the arc. The spread never extrapolates before
  the first or after the last timestamped row of a day.
- With the switch off, every value is a single dot at its own sun position.

### Merge rules

- Per one-day window, the import prefers raw states and falls back to hourly
  statistics only for hours without usable raw states.
- Within one import, estimates and direct CSV samples compete by maximum in
  cells that were empty at the start: direct CSV samples with `spread_gaps`
  estimates, and hourly statistics estimates (spread arcs or single hour points)
  with each other. A low value on one day or hour therefore does not block a
  higher estimate from another.
- Direct recorder measurements written in the same history import stay protected
  from hourly estimates.
- Maxima only ever grow, so an estimate cannot lower a measurement.

### Counters and records

- The notification reports counts by source:
  - raw states: usable and merged values, plus rejected values outside the grid,
    above the configured maximum, or unusable;
  - long-term statistics: hourly values, hours and cells written, filled cells
    skipped, and rejected values;
  - CSV: parsed and derived rows, written and spread cells, and rejected rows.
- An import result reports the estimate count as `spread_cells`.
- A CSV import records `row_times` (first and last timestamp) only when the file
  carries timestamps.
- Long-term statistics exist only for sensors with a `state_class`.

## Horizon estimation internals

### Band share

The band share is relative to the elevation band because sky brightness changes
with elevation. Clear sky at 10° elevation is about a third of clear sky at noon,
so one global share either lets the diffuse floor through low or lifts unshaded
cells out of reach there. The first real run flipped whole eastern bands to
"never" at 20–25 % of the map's best cell while the south followed the panorama.

Against the elevation band, the share means the same thing at every height:
diffuse sky light alone gives 10–20 % of the local clear sky. The default 25 %
measures direct sunlight and 3 % gives the onset, but only above the peak floor.

### Peak floor

The peak floor is relative to the array's own best cell. On a bifacial array the
rear side delivers a few percent when the sun is just above the horizon. In a
band that an obstacle shades completely, that rear-side light *is* the band's
reference, so the relative band test alone cannot see it.

One example is a bifacial array near the ground and facing south-west, where the
low winter sun comes in under the trees and reaches the back of the panels. It
produces a little power at azimuths where a `horizon.txt` would mark the trees as
an obstacle, and that production is genuine. A horizon file describes what
stands in front of the panel, so this export, a production onset rather than a
horizon, sits deliberately below the geometric silhouette in the east. No
parameter should "fix" that.

### Design notes

- The floor is global. Raising it to 20 % lifted the real western gap light from
  4–7° to 22–31° without making the east honest.
- A floor limited to the side behind the array was considered and rejected: a
  panel orientation is ambiguous to ask for (0° means vertical in some tools and
  flat in others), and the reading it would hide is not an error. The default
  10 % stays.

### Spike guards

- A noise floor of 2 % of the **median** band reference protects against a single
  spike: the map's brightest cell is a raw maximum and would raise the bar for
  bands it never touched.
- A band reference ignores its brightest 5 %; maxima are monotone and one stuck
  spike would otherwise hide a whole band.
- The peak floor anchor is the 95th percentile of the band references, so the
  floor follows a typical bright band rather than the single brightest cell.

## Storage format

### Heatmap file

- Path: `.storage/spot_of_shade.<entry_id>`. Deleting the service deletes the
  file.
- Encoding: deflated base64 with a uint32 maximum and a uint16 count per cell. A
  one-degree grid over the full circle has 65 160 cells at the default elevation
  floor of −90°, 6 bytes per cell before deflate.
- `0xFFFFFFFF` is reserved for "never measured". A cell holds at most
  4 294 967 294 W (about 4.29 GW); a value above that limit is discarded on
  arrival, never clamped or counted.
- The sample counter saturates at 65 535 per cell. Further valid measurements
  are still accepted: a higher maximum is stored and the global sample statistics
  keep counting.

### Last import record

- `kind`, `duration` and `finished`.
- `window` for recorder history, or `file` and optional `row_times` for a CSV
  with timestamps.
- `options`.
- `counts`, grouped by source `raw`, `lts` and `csv`, with `usable`/`merged`,
  written cells or hours, `outside`, `limit` and `unusable` separately.

Older flat `last_import` records are ignored on load and replaced by the next
import.

### Status sensor contract

The status sensor intentionally carries only the card contract fields
(`entry_id`, `power_sensor`, `max_power`), a compact `grid` group and a `stats`
group (`filled_cells`, `samples`, `reference_watt`, `last_sample`). Everything
else is in the diagnostics download.
