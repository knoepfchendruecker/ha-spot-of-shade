# Importing history

Read existing measurements into a heatmap from the recorder, the hourly
long-term statistics or a CSV file. Imports merge by maximum and are admin-only.
The action parameters and YAML examples are in [Actions](actions.md).

## History import

A start date means the whole local day in the instance's time zone (from 00:00);
an explicit timestamp with a time zone keeps its own time, and a timestamp
without a zone is read as UTC. The action and the initial import use the same
rule as the options form.

Imports run in the background. The status sensor switches to `importing` while
an import runs and keeps its compact state and summary counts; the image
refreshes as data arrives. A notification reports the finished import's summary
or an error, while detailed progress and the full import record are in the
diagnostics download. There is one notification per service, so the next import
replaces the previous one. Every completed import re-renders the image
immediately, even when it improves no maximum, because only the per-cell
counters can grow without a pixel changing. While an import runs, the picture is
refreshed at most every 30 seconds, so the browser does not refetch it for every
merged value.

An import is usually quick; the notification reports how long it really took,
and the diagnostics download keeps the full import record.

### Sources and what they look like

| Source | Range | Accuracy |
| --- | --- | --- |
| Recorder states | `purge_keep_days` (default 10 days) | exact timestamps |
| Long-term statistics | forever | one hour per value, placed at the middle of the hour (±7.5° in azimuth) |
| CSV | whatever you provide | as exact as the file |

The three sources produce visibly different pictures, which is expected:

| Source | Look |
| --- | --- |
| CSV (fine series, e.g. five minutes over a year) | detailed, structures and shadows visible |
| Recorder states (limited by `purge_keep_days`) | smooth, but only along a narrow curve |
| Long-term statistics (hourly, forever) | closed surface with *spread hourly values*, otherwise one dot per hour; bands are hour-stepped |

Switching to a finer grid does not add detail: the stored maxima keep their
coarse placement and stay brighter than their new neighbours. Either import the
history again afterwards (there is a "delete existing data first" switch for
exactly that) or accept the dots until new measurements fill the gaps. Resetting
drops the counters and the last-import record with the pixels, and it refuses to
run while an import is in progress.

A grid below the recommendation gives a finer picture where the sensor measured,
and more black cells where it did not. If those still bother after a year, import
the history again with **Spread hourly values along the sun path** on: the import
lays each hour's value over the arc of that hour, and with **Fill empty cells
only** (the default) no cell that held data before the import is touched; hourly
estimates within the same import compete by maximum. A CSV export of this
integration and a re-import does **not** help there - the export carries
positions, not timestamps, and without timestamps nothing is spread. What that
leaves is an estimate, reported in the import result.

### Import switches

**Spread hourly values along the sun path** (`spread_hours`, on by default)
applies to the hourly long-term statistics. An hourly value belongs to an
unknown moment of its hour, while the sun moves up to 15° in azimuth meanwhile.
The switch writes the value into every cell the sun crossed during that hour, so
the bright band stays continuous instead of leaving one dot per hour. That is an
estimate; recorder states are placed exactly where they were recorded.

**Fill gaps between samples** (`spread_gaps`, off by default) applies to CSV
rows with timestamps. It spreads each value along the sun's path up to the next
timestamped row, at most one hour and only above the horizon, because a value
smeared into twilight would stay there forever: maxima never decay. With it off,
every value is a single dot, which is what dense five-minute data gives anyway.
A positional row in between ends the arc. The spread never extrapolates past the
first or last timestamped row of a day, so a source without early-morning or
late-evening values leaves black cells near the horizon.

**Fill empty cells only** (`fill_only`, on by default) applies to both estimates.
They leave cells that already held data before the import untouched, so a coarse
value cannot raise an existing finer measurement and make a detailed picture
look stepped. Within one import, estimates and direct CSV samples compete by
maximum in cells that were empty at the start, so a low value on one day or hour
does not block a higher estimate from another. Direct recorder measurements
written in the same history import stay protected from hourly estimates. Turn it
off only if you want a coarser value to be able to brighten cells that already
held data.

The switches are a per-import choice, not a stored setting: they sit in the
history step of the wizard, in *Configure → Import recorder history*, and as
`spread_hours` and `fill_only` on the `spot_of_shade.import_history` action. For
CSV they sit in *Configure → Import CSV*; the CSV action has `fill_only` too and
adds `spread_gaps`, while **Delete existing data first** (`reset_first`) exists on
both actions. It empties the heatmap before merging, so a single file becomes the
whole picture instead of mixing with old values. Validation runs before the
reset, so a missing file or a refused start leaves the data alone.

An uploaded CSV is copied to the process's temporary directory while the import
runs and removed afterwards, whether the import succeeds, fails or is cancelled.
Nothing is copied into the config directory. For diagnosis, the original file
stays with the user and the import record in diagnostics keeps the counts and
error. There is no path-based CSV import action; local files are chosen through
the browser upload in the service's settings menu.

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

The import switches above control how timestamped rows and hourly values are
spread and merged with existing data.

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
file, and import it with *Delete existing data first*. A row without a position is
written where the sun was at its timestamp — for an export of one column that is
exactly what you want.
