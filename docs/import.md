# Importing history

Read existing measurements into a heatmap from the recorder, the hourly long
term statistics or a CSV file. Imports merge by maximum and are admin-only. The
action parameters and YAML examples are in [Actions](actions.md).

## History import

A start date means the whole local day in the instance's time zone (from 00:00); an explicit timestamp with a time zone keeps its own time, and a timestamp without a zone is read as UTC. The action and the initial import use the same rule as the options form.

Imports run in the background. The status sensor switches to `importing` while
an import runs and keeps its compact state and summary counts; the image
refreshes as data arrives. A notification reports the finished import's summary
or an error, while detailed progress and the full import record are in the
diagnostics download. There is one notification per service, so the next import
replaces the previous one. Every completed import re-renders the image
immediately - even when it improves no maximum, because only the per-cell counters
can grow without a pixel changing. While an import runs, the picture is refreshed
at most every 30 seconds, so the browser does not refetch it for every merged
value.

An import is usually quick; the notification ends with the seconds it really
took, and the diagnostics download keeps the full import record
(`stats.last_import.duration`). The recorder part reads states one day at a
time and is mostly disk I/O: on a small virtual machine with an SSD, a
one-year import took 9–20 s without *spread hourly values*.

Spreading works on the hourly long-term statistics. It walks each hourly value
along the sun's path in time samples of at most two minutes, visiting every grid
cell the sun crosses between them, whether the cells are finally written or
already filled or lower and skipped. Its cost therefore follows mainly the
number of hourly values; a finer grid adds more cells per arc and can need more
samples. In a test with 8,524 hourly values and 79,994 raw states, the import
reported 20,039 written statistics cells and 142,491 skipped because they were
filled or already at least as high. Without spreading, the statistics contribute
one point per hour; a faster machine finishes the same work sooner.

All three import paths parse, compute sun positions and walk arcs in short
batches on an executor thread, so Home Assistant keeps serving the frontend and
its websocket connections while a large import runs; the CPU work still takes
real time. The solar position of a timestamp is computed once for both azimuth
and elevation.

A CSV is cheaper per row when it carries positions and costs a sun position per
row when it carries only timestamps, more with *Fill gaps between samples* on.
That spread visits every grid cell between two timestamped samples, so a
10-minute series up to the one-hour gap limit leaves no black cells on the sun's
arc even near the summer noon; measured 0 W samples stay single dots instead of
painting dark arcs. It never extrapolates past the first or last timestamped row
of a day: a source without early-morning or late-evening values therefore leaves
black cells near the horizon even where the sun was already up, because those
samples simply are not in the source.

| Source | Range | Accuracy |
| --- | --- | --- |
| Recorder states | `purge_keep_days` (default 10 days) | exact timestamps |
| Long term statistics | forever | one hour per value, placed at the middle of the hour (±7.5° in azimuth) |
| CSV | whatever you provide | as exact as the file |

The three sources produce visibly different pictures, which is expected:

| Source | Look |
| --- | --- |
| CSV (fine series, e.g. five minutes over a year) | detailed, structures and shadows visible |
| Recorder states (limited by `purge_keep_days`) | smooth, but only along a narrow curve |
| Long term statistics (hourly, forever) | closed surface with *spread hourly values*, otherwise one dot per hour; bands are hour-stepped |

Switching to a finer grid does not add detail: the stored maxima keep their
coarse placement and stay brighter than their new neighbours. Either import the
history again afterwards (there is a "delete existing data first" switch for
exactly that) or accept the dots until new measurements fill the gaps. Resetting
drops the counters and the last-import record with the pixels, and it refuses to
run while an import is in progress.

A grid below the recommendation gives a finer picture where the sensor measured,
and more black pixels where it did not. If those still bother after a year, import
the history again with **spread hourly values** on: the import lays each hour's
value over the arc of that hour, and with *fill empty cells only* (the default) no
cell that held data before the import is touched; hourly estimates within the
same import compete by maximum. A CSV export of this integration and a re-import
does **not** help there - the export carries positions, not timestamps, and
without timestamps nothing is spread. What that leaves is an estimate, reported
as `spread_cells` in the import result.

Per one-day window the import prefers the raw states and falls back to the
hourly statistics for the hours without usable raw states. Both are
merged with "maximum wins", so an import can be repeated without changing the
result. The notification reports the counts separately: usable and merged values and
rejected values (outside the grid, above the configured maximum, unusable) for
raw states; hourly values, hours and cells written, filled cells skipped and
rejected values for long-term statistics; parsed and derived rows, written and
spread cells and rejected rows for CSV. Long term statistics exist only for sensors with a
`state_class`.

Uploads are copied to `/config/spot_of_shade/imports/` while the import runs (the file
name carries a slice of the upload id, so two uploads never collide) and the copy
is removed once it succeeded; a failed or cancelled import keeps it for
diagnosis. Files
you place in that folder yourself are never touched, so they can be imported with
the action (below) and stay where they are. Exports accumulate in
`/config/spot_of_shade/exports/` under a generated name, kept deliberately; an export
with a fixed `path` replaces that file instead.

## Import a CSV

The file needs three values per line — azimuth, elevation and watt — or only
**a timestamp and a watt value**, in which case the sun position is computed from
the timestamp. Values are watts: a unit suffix is not read, so a kW export must be
converted first. That is the form a one-column export from InfluxDB or another time
series database gives: a single complete timestamp column is easy to produce, while
a second column immediately raises the question of how it interacts with a grouping
(a `mean()` across azimuth, elevation and watt would be meaningless). A header line
is allowed, as is an optional timestamp in front of the triple; delimiters may be
`,` `;` or a tab, and a decimal comma is understood. Files are read as UTF-8
(with or without BOM), falling back to Windows-1252 for exports from German
Excel.

A timestamp row with three more numbers is always read as *azimuth, elevation,
watt* — column order matters, so a `watt, azimuth, elevation` export must be
reordered or use the two-column form instead. A header line is skipped, not used
to reorder the columns.

Timestamps may be ISO 8601 (with `Z`, an offset, or up to nine fractional digits)
or an epoch in seconds, milliseconds, microseconds or nanoseconds; a timestamp
without a zone is read as **UTC**. An epoch is only accepted when it lands between
1990 and 2100 — anything else is dropped, so a wildly wrong epoch behaves like an
empty file rather than filling the heatmap. A fraction written with a comma
(`…T01:09:35,123Z`) needs quotes on a comma-delimited file, because the comma is
the delimiter. Rows are merged by maximum, like everything else.

**Fill gaps between samples** (`spread_gaps`, off by default) spreads each
timestamped value over the arc up to the very next row — provided that row carries
a timestamp too, so a positional row in between ends the arc. At most an hour, and
only above the horizon, because a solar value smeared into the twilight would stay there
forever: maxima never decay. With it off, every value is a single dot, which is what
dense five-minute data gives anyway; with hourly values it is the difference between
dots and a band.

An hourly value belongs to one unknown moment of its hour, while the sun moves up
to 15° in azimuth meanwhile. With **spread hourly values** enabled (the default)
the value is written into every cell the sun crossed during that hour, which keeps
the bright band continuous instead of leaving one dot per hour.
That is an estimate, and it only affects values from the hourly statistics —
recorder states are placed exactly where they were recorded, and a CSV row either
carries its position or gets it from its timestamp.

**Fill empty cells only** (`fill_only`, on by default) applies to both estimates:
the hourly arc and the `spread_gaps` arc leave cells that already held data before
the import untouched, so a coarse value can never raise an existing finer
measurement and make a detailed picture look stepped. Within one import,
estimates and direct CSV samples compete by maximum in cells that were empty at
the start: direct CSV samples with `spread_gaps` estimates, and hourly
statistics estimates (spread arcs or single hour points) with each other. A low
value on one day or hour therefore does not block a higher estimate from another.
Direct recorder measurements written in the same history import stay protected
from hourly estimates. Maxima only ever grow, so an estimate cannot lower a
measurement - it can only raise one, which is exactly what turned a fine gradient
stepped. Turn it off only if you want the old behaviour, in which a coarser value
may brighten cells that already held data.

The switches are a per-import choice, not a stored setting: they sit in the history
step of the wizard, in *Configure → Import recorder history*, and as
`spread_hours` and `fill_only` on the `spot_of_shade.import_history` action. For CSV
they sit in *Configure → Import CSV*; the CSV action has `fill_only` too and adds
`spread_gaps`, while *Delete existing data first* (`reset_first`) exists on both
actions. It empties the heatmap before merging, so a single file becomes the whole
picture instead of mixing with old values. Validation runs before the reset, so a
missing file or a refused start leaves the data alone.

A CSV import records `row_times` (first and last timestamp) only when the file
actually carries timestamps; pure `azimuth,elevation,watt` files have none.
The CSV parser reads numbers only and treats every value as watts; the live and recorder paths refuse long unit names such as `kilowatt`.

## CSV format

A header line is skipped, `,`, `;` and tab work as delimiter, a decimal comma is
understood, and UTF-8 with or without BOM and CRLF line endings are fine.

```csv
azimuth,elevation,watt
94.0,12.5,86
95.0,13.0,101
```

```csv
2026-11-24T01:09:35Z,86
```

```csv
2026-11-24T01:09:35Z,94.0,12.5,86
```

All numbers are watts; a unit suffix is not read, and a decimal comma works.

An export carries a fourth column, the number of samples in that cell:

```csv
azimuth,elevation,watt,count
94.0,12.5,86,3
```

Imports read the first three columns and ignore the fourth, so an exported file
can be imported again unchanged — its maxima and positions stay, but every
remaining cell is counted once per row rather than with its old count. That is
also the way to remove a single outlier: export, delete or correct the row in the
file, and import it with *Delete existing data first*. A row without a position is written where the sun
was at its timestamp — for an export of one column that is exactly what you want.

