# Spot of Shade

A heatmap of solar production over the position of the sun, for Home Assistant.

Every measurement of a power sensor is binned by the sun's azimuth and elevation
at that moment, and each cell keeps the highest value it has ever seen. The
result is a grey-scale image where the x axis is the azimuth, the y axis the
elevation and brightness is power — a fingerprint of what the installation
really delivers per patch of sky, including the shadow of that tree to the
south-west, the shallow winter sun and the roof ridge that cuts the morning.

<p align="center">
  <img src="custom_components/spot_of_shade/brand/logo.png" alt="Spot of Shade logo" width="360">
</p>

* one config entry per image: a sensor that sums the strings shows the whole array
  in one entry, and two entries may share one sensor when you want two different
  pictures of it (another grid or crop)
* configured entirely in the UI, including an optional history import
* no third-party dependencies of its own: the PNG is written with the standard
  library, and the sun position uses `astral`, which ships with Home Assistant
* German and English UI

## What it looks like

The image is drawn black where nothing was ever measured, and brighter the more
power the installation delivered at that sun position. It is a normal `image`
entity, so any card that shows an image works:

```yaml
type: image
entity: image.east_heatmap   # <entry name>_heatmap
name: East
```

A `picture-elements` card can put axis labels on top of it; the picture URL is
`/api/image_proxy/image.east_heatmap?token=…`, which Home Assistant fills in when
you use the image entity as the card's `image`.

## Installation

### Marketplace (custom repository)

The integration is not in the catalog, so add it as a custom repository:

1. *Settings → Marketplace → Add from link* and enter
   `github.com/knoepfchendruecker/ha-spot-of-shade`.
2. If the type is asked, choose **Integration**, then **Add**.
3. Open **Spot of Shade**, select **Install**, and restart Home Assistant.

Installing from the catalog needs no account; a custom repository does — the
Marketplace uses GitHub device sign-in (read-only public data). The Marketplace
ships with Home Assistant 2026.11, which is also the minimum this integration
supports (declared in `hacs.json`), so there is no HACS path for older versions.

### Manual

Copy `custom_components/spot_of_shade` into `/config/custom_components/spot_of_shade` and
restart Home Assistant. This needs Home Assistant 2026.11 or newer, like the
Marketplace path; the schemas use `probatio`, which older versions do not ship.

### Removal

1. *Settings → Devices & services → Spot of Shade*, open the entry's three-dot menu and
   delete it. That also deletes the stored heatmap
   (`.storage/spot_of_shade.<entry_id>`); exported files under `/config/spot_of_shade/`
   stay where they are.
2. Remove the integration: in the Marketplace open **Spot of Shade** and uninstall it,
   or delete `custom_components/spot_of_shade` from `/config`.
3. Restart Home Assistant.

### Upgrading from WattMap 0.1.x

0.2.0 renames the integration to **Spot of Shade**. The Home Assistant domain moves
from `wattmap` to `spot_of_shade`, and configuration entries are **not migrated
automatically**:

* **Actions** are called `spot_of_shade.import_history`, `spot_of_shade.import_csv`,
  `spot_of_shade.export_csv`, `spot_of_shade.export_horizon` and
  `spot_of_shade.reset`; automations, scripts and templates that use a `wattmap.*`
  action have to be edited.
* **Entities** get new registry rows because the domain and the unique IDs change.
  With the same entry titles the entity IDs usually come back unchanged
  (`image.<entry>_heatmap`, `sensor.<entry>_status`), but anything you set on the old
  entities is gone: reapply names, areas, icons and visibility overrides, and check
  the Energy dashboard and any card that names an entity.
* **Files** live under `/config/spot_of_shade/` (exports and imports) instead of
  `/config/wattmap/`; the store is `.storage/spot_of_shade.<entry_id>`.
* **Persistent notifications** from an import or a repair are not carried over.

Take a full backup first. The complete way to keep the measured data is a **store
copy**: note each old entry's settings and ID, remove the old entries, install 0.2.0,
create the entries again with the same titles and settings, then **disable** the new
entries (Disable unloads them), copy each old `.storage/wattmap.<old_id>` file to
`.storage/spot_of_shade.<new_id>` and **enable** them again. That keeps the pixel maxima, the
per-cell counts, `last_sample`, `last_import` and the cadence analysis. Re-importing
a CSV export is only a degraded fallback: it restores the maxima per sun position,
but no counts and no statistics. Keep the old folder and the old store files until
the new entries record and look right.

## Configuration

*Settings → Devices & services → Add integration → Spot of Shade*, five steps:

1. **PV system** — name, the power sensor, an optional upper limit and how long
   the sensor may stay silent before a repair appears. The picker only offers
   power sensors (device class `power`, or a unit of W/kW). A sensor that already
   sums your strings is fine — the entry then shows the whole array in one
   picture. Measurements above the limit are discarded; `0` means no limit. The
   silence warning defaults to three days: the picture is a long-term record, not
   an alarm. One day is the strict choice, a week or two for a source that is
   quiet by nature, and *never* turns the check off.
2. **Sun position** — prefilled with Home Assistant's home coordinates. Change it
   only if the panels stand somewhere else; azimuth and elevation are then
   computed for that point, and the entry keeps its own copy, so moving the
   home location later does not shift an existing heatmap.
3. **Image** — how the picture looks: the azimuth ticks (no labels, degrees, or
   compass letters — German or English) and whether the picture is cropped to the
   measured area. Both are presentation only and can be changed in the
   entry's options later.
4. **Resolution** — the step first reports the measured cadence: Spot of Shade reads
   the sensor's history from the recorder (seven days, or less when the recorder
   keeps less) and shows how many values it found, the median update interval and
   how far the sun travels between two values (a gap far beyond the typical
   interval counts as silence, not as the cadence, so a slow forecast or a
   battery that idles still shows its real interval). That distance is what the
   grid has to absorb, so the recommended grid width is preselected; below twenty
   values the step calls the recommendation a rough guess. Only the grid
   width (1° to 5°) is a question: the scaling factor is the whole number that
   brings the longer side closest to 720 px, so every grid width renders about
   the same size and the height follows the elevation range (a coarse grid hits
   the 20× cap). Every option shows the real size and what its two cell arrays
   cost in memory.
5. **Import history** — optionally read the existing measurements once, starting
   at a date one year back by default. The step shows how far the recorder
   actually reaches.
   Can be skipped and repeated later from the entry's options.

Later changes go through the entry's menu: **Reconfigure** re-runs the sensor,
location, bounds and resolution steps, and its *Bounds* step is where the grid
lives; **Configure** holds the actions and
the image settings (crop, labels), described under [Options](#options). A new
entry starts with the full range (0–360° azimuth, −90–90° elevation), because a
battery reports at night and a bound that silently drops those measurements is a
trap. South of the equator the full circle starts at south instead of north, so
the sun's arc sits in the middle of the picture rather than on both edges — the
grid keeps the same size, only its column order changes. Restrict the bounds only
to save memory — the picture is cropped anyway. Changing the grid remaps the
stored data: every occupied cell moves by its centre into one cell of the new
grid — a finer grid leaves its neighbours empty until measurements fill them, a
coarser one merges cells and loses detail (see [Notes and limits](#notes-and-limits)).
Cells outside the new bounds are dropped. The export writes the file to
`/config/spot_of_shade/exports/` and offers a ten-minute download link, so no file
editor is needed to get the data out.

### Options

The settings menu on the entry has six entries. Every field is also described
in the dialog itself.

* **Image** — how the heatmap is drawn, never what is stored.
  * *Azimuth ticks*: `none`, `degrees` (language neutral), or `bearings`
    (compass letters — German uses `O` for east, every other language the
    English letters).
  * *Crop*: `auto` follows the measurements; with too little data it falls back to
    the sun's arc for a PV sensor and keeps the full azimuth otherwise; `sun`
    uses that arc alone; `off` shows the whole grid; `manual` uses the four
    fields.
  * *Crop from/to azimuth* and *from/to elevation*: the frame for `manual`. The
    whole circle is a minimum of 0 with a maximum of 360; clearing a field keeps
    the stored value. A frame that would cross the grid's seam — north on a
    0–360 grid, south on one that starts at 180 — is not cropped in azimuth; its
    elevation is still cropped.
    Enlarging the frame brings back cells it had trimmed away.
* **Import recorder history** — re-read the recorder since a day.
  * *Start date*: the day the import begins; older data is left untouched.
  * *Use long term statistics*: fill periods without raw data from the hourly
    statistics — coarser, one value per hour.
  * *Spread hourly values along the sun path*: spreads each hourly value over the
    arc the sun covered in that hour, so the band stays continuous instead of
    becoming a dotted line. Applies only to values from the statistics.
  * *Fill empty cells only* (on by default): those estimates do not raise a cell
    that already holds data, so a finer grid is not degraded by coarser values.
    Off, occupied cells are raised as well, as far as the new value is larger.
  * *Delete existing data first*: empties the heatmap before the import, so old
    values cannot stay brighter than the new ones.
* **Import CSV** — merge a file from the browser upload.
  * *CSV file*: one of three shapes per line — `timestamp,watt`,
    `timestamp,azimuth,elevation,watt`, or `azimuth,elevation,watt`; where the
    position is missing it is computed from the timestamp. A header line is fine.
    Values are watts, without a unit suffix: a kW export must be converted first.
    Azimuth must be 0–360 and elevation −90–90, and the entry's upper limit
    (`max_power`, `0` = none, at most 1 MW) discards larger values. Examples are
    under [CSV format](#csv-format).
  * *Fill gaps between samples*: spreads each timestamped value over the arc up to
    the next one, at most an hour, and only above the horizon. An estimate, and
    pointless for files without timestamps.
  * *Fill empty cells only* and *Delete existing data first*: as in the recorder
    import.
* **Export CSV** — writes the current heatmap to `/config/spot_of_shade/exports/` with a
  timestamped name and shows a download link valid for ten minutes. A fixed name
  for an automation comes from the action's optional `path`, which replaces that
  file instead.
* **Export horizon** — writes the production-onset curve of this service to
  `/config/spot_of_shade/exports/<name>-horizon.txt`, replaces it and offers a
  ten-minute download link. The dialog names the thresholds it uses (band share
  25 %, peak floor 10 %); adjustable thresholds and an optional `compare` stay on
  the `spot_of_shade.export_horizon` action.
* **Reset data** — *Really delete* removes every measurement of this service; the
  image turns black and the counters start at zero again. Without an import a
  complete picture takes a year to grow back; the recorder and the long term
  statistics can refill it (see [Notes and limits](#notes-and-limits)).

## How a value is placed

* Each new value of the sensor is recorded at the sun position of that moment,
  at most once per minute — faster values would land in the same cell and only
  inflate its counter.
* Azimuth and elevation are rounded to whole degrees and then binned; azimuth
  `360°` is `0°`. Only positions inside the configured bounds are accepted.
* A cell stores the **maximum** of all measurements that landed in it, plus the
  number of measurements (shown on the status sensor).
* Brightness is relative to the largest maximum in the image: the brightest cell
  is white, everything else is scaled linearly. A measured `0 W` cell is drawn
  with brightness 1 so it stays distinguishable from "never measured" — those
  cells are pure black.
* A **negative** value is stored as a measured `0 W` cell; nothing is inverted or
  taken as an absolute value. A sensor that reports both directions in one signed
  number therefore shows only the positive one.
* Nothing decays. A single outlier keeps its cell bright until the data is reset
  (or an import runs with "delete existing data first"), which is why the export
  exists.

A battery that reports charge and discharge in one signed value (charge
positive, discharge negative) needs a template sensor in front of the entry. A
helper of type *Template → Sensor* with the unit `W`, the device class `power`
and the state class `measurement` gives one direction as a positive number.
Create one helper per direction you want to map, and one entry per helper; this
is the whole state template of the discharge helper:

```jinja
{{ max(0, -(states('sensor.battery_power') | float(0))) }}
```

and this the one of the charge helper:

```jinja
{{ max(0, states('sensor.battery_power') | float(0)) }}
```

The parentheses around the filtered value matter: `-states(...) | float(0)`
tries to negate the string. The direction a helper does not measure reports
`0 W`, so the discharge map shows measured `0 W` cells at the sun positions
where the battery was charging - faint, and honest: the sun was there, nothing
was discharged.

## Sun position

Azimuth and elevation are computed with `astral` at the moment of each
measurement, for Home Assistant's coordinates (or the location you configured).
That is the same calculation the `sun` integration uses, but without its
2–4 minute refresh interval — which would be too coarse for one-degree bins.
Only latitude and longitude enter the angle. The observer's height above sea level
would matter for sunrise and sunset times, which Spot of Shade does not compute — the
entry has no elevation field.

## History import

Imports run in the background; progress and result appear on the status sensor and
in a notification. There is one notification per entry, so the next import
replaces the previous result. Every completed import re-renders the image
immediately - even when it improves no maximum, because only the per-cell counters
can grow without a pixel changing. While an import runs, the picture is refreshed
at most every 30 seconds, so the browser does not refetch it for every merged
value.

An import is quick. As a reference, a history import over one year takes about a
minute on a small virtual machine with the database on an SSD: without *spread
hourly values* it is 9–20 s, because the recorder is asked one day at a time, and
the spread adds roughly half a millisecond per written cell — over a year that is
30–60 s. A CSV is cheaper per row when it carries positions (about 160,000 rows
take 15 s) and costs a sun position per row when it carries only timestamps:
17,000 rows take 4 s, 25–35 s with the hourly spread. The result notification
ends with the seconds the import really took, and the status sensor keeps it in
`last_import.duration`. A slower machine takes longer mainly in the spread, which
is arithmetic; the recorder part is disk-bound.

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
cell that already holds data is touched. A CSV export of this integration and a
re-import does **not** help there - the export carries positions, not timestamps,
and without timestamps nothing is spread. What that leaves is an estimate, reported
as `spread_cells` in the import result.

Per one-day window the import prefers the raw states and falls back to the
hourly statistics for the hours without usable raw states. Both are
merged with "maximum wins", so an import can be repeated without changing the
result. The notification reports how many values came from which source, how many
fell outside the grid (below the lower bound or outside a restricted arc), and
how many exceeded the configured maximum. Long term statistics exist only for sensors with a
`state_class`.

Uploads are copied to `/config/spot_of_shade/imports/` while the import runs (the file
name carries a slice of the upload id, so two uploads never collide) and the copy
is removed once it succeeded; a failed or cancelled import keeps it for
diagnosis. Files
you place in that folder yourself are never touched, so they can be imported with
the action (below) and stay where they are. Exports accumulate in
`/config/spot_of_shade/exports/` under a generated name, kept deliberately; an export
with a fixed `path` replaces that file instead.

### Import a CSV

The file needs three values per line — azimuth, elevation and watt — or only
**a timestamp and a watt value**, in which case the sun position is computed from
the timestamp. Values are watts: a unit suffix is not read, so a kW export must be
converted first. That is the form a one-column export from InfluxDB or another time
series database gives: a single complete timestamp column is easy to produce, while
a second column immediately raises the question of how it interacts with a grouping
(a `mean()` across azimuth, elevation and watt would be meaningless). A header line
is allowed, as is an optional timestamp in front of the triple; delimiters may be
`,` `;` or a tab, and a decimal comma is understood.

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
the hourly arc and the `spread_gaps` arc write only into cells that hold no data
yet, so a coarse value can never raise a finer measurement and make a detailed
picture look stepped. Maxima only ever grow, so an estimate cannot lower a
measurement - it can only raise one, which is exactly what turned a fine gradient
stepped. Turn it off only if you want the old behaviour, in which a coarser value
may brighten measured cells.

The switches are a per-import choice, not a stored setting: they sit in the history
step of the wizard, in *Configure → Import recorder history*, and as
`spread_hours` and `fill_only` on the `spot_of_shade.import_history` action. *Delete
existing data first* next to them is per import as well, and the CSV step has the
same switches (plus `spread_gaps` and `reset_first` on both import actions): it
empties the heatmap before merging, so a single file becomes the whole picture
instead of mixing with old values. Validation runs before the reset, so a missing
file or a refused start leaves the data alone.

### CSV format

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
can be imported again unchanged. A row without a position is written where the sun
was at its timestamp — for an export of one column that is exactly what you want.

## Actions

All actions that change data or write a file — `import_history`, `import_csv`,
`export_csv`, `export_horizon` and `reset` — require an administrator; a non-admin
call is refused with `Unauthorized`. The entry's settings menu runs the same
operations and Home Assistant shows *Settings* to administrators only, so the UI
cannot bypass the gate. Both import actions take `reset_first`, and
both validate before they reset: a refused start never clears anything. A failure
*after* a reset (recorder error mid-import, cancellation) does leave an empty
heatmap — the import is the only source you asked for, so import again or restore
from a CSV export.

```yaml
# re-read the recorder history since a date
action: spot_of_shade.import_history
data:
  entry_id: 01JABCDEF...
  start: "2026-01-01"
  include_lts: true

# merge a CSV file (path relative to the config directory)
action: spot_of_shade.import_csv
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/imports/pv-2026.csv

# write the current heatmap as CSV, returns {"path": ..., "url": ...}
# (the url is absolute and carries a token valid for ten minutes).
# Without `path` the file gets a timestamped name; with it, that file is replaced
action: spot_of_shade.export_csv
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/exports/latest.csv
response_variable: result

# estimate the production-onset curve from the measurements and write it as
# "azimuth<TAB>elevation" per 5 degrees; returns {"path": ..., "url": ...} with a
# ten-minute download link like the CSV export. `path` is where a forecast reads
# it, `compare` an existing horizon file in that same shape, `share` the band
# share and `peak` the peak floor
action: spot_of_shade.export_horizon
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/exports/horizon-balkon.txt
  compare: custom_components/open_meteo_solar_forecast/horizon.txt
  # share: 25 (the default) follows direct sunlight; 3 is the onset curve
response_variable: result

# delete every measurement (needs confirm)
action: spot_of_shade.reset
data:
  entry_id: 01JABCDEF...
  confirm: true
```

### Horizon export

`export_horizon` writes a curve of **production onset** per 5° of azimuth: the
lowest elevation at which the array produced enough to count. The action writes
`/config/spot_of_shade/exports/<name>-horizon.txt` unless you name a `path`, and the
entry's settings menu runs the same export without arguments. "Enough" has two
components, and both are needed:

- **relative to the elevation band.** Clear sky at 10° elevation is about a third
  of clear sky at noon, so one global share either lets the diffuse floor through
  low or lifts unshaded cells out of reach there — the first real run flipped whole
  eastern bands to "never" at 20–25 % of the map's best cell while the south
  followed the panorama. Against the band, the share means the same thing at every
  height: diffuse sky light alone gives 10–20 % of the local clear sky, so the
  default **25 %** measures direct sunlight and 3 % gives the onset — but only
  *above* the peak floor, which is the next point.
- **relative to the array's own best cell** (default **10 %**, `peak`). It trims the
  faintest cells, not wrong ones. On a bifacial array the rear side delivers a few
  percent when the sun is just above the horizon, and in a band that an obstacle
  shades completely that rear-side light *is* the band's reference — so the
  relative test alone cannot see it. One shape of this: a bifacial array near the
  ground and facing south-west, where the low winter sun comes in under the trees
  and reaches the back of the panels. It produces a little power at azimuths where
  a `horizon.txt` would mark the trees as an obstacle — **and that production is
  genuine.** A
  horizon file, however, describes what stands *in front of* the panel, so this
  export — a production onset, not a horizon — sits deliberately below the
  geometric silhouette in the east. No parameter should "fix" that.

  The floor is global: raising it to 20 % lifted the real western gap light from
  4–7° to 22–31° without making the east honest. A floor limited to the side behind
  the array was considered and **rejected**: a panel orientation is ambiguous to ask
  for (0° means vertical in some tools and flat in others), and the reading it
  would hide is not an error. 10 % stays.

Smaller guards: a noise floor (2 % of the **median** band reference — the map's
brightest cell is a raw maximum, and one spike would raise the bar for bands it
never touched), and a band reference that ignores its brightest 5 %, because
maxima are monotone and one stuck spike would otherwise hide a whole band. The
anchor of the peak floor gets the same treatment one level up: it is the 95th
percentile *of the band references*, so the floor follows a typical bright band
rather than the single brightest cell.

A `compare` run reports where the two curves differ and **which way**:

| `reason` | meaning |
| --- | --- |
| `thin` | nothing was measured below our value (or nothing at all) — no evidence |
| `below` | we saw production under the given obstacle: back light, or a gap under something |
| `above` | we claim an obstacle where the given horizon has open sky |

A `below` is not a defect in either curve. Production can also sit under an
obstacle: at some azimuths the low sun shines *under* the trees and hits a panel
near the ground, so the heatmap shows individual bright cells where the panorama
shows the trees. A
horizon file carries **one** elevation per azimuth, so it can only write the
lowest — and for a forecast that means "everything above is free", which is
wrong. The summary therefore counts `notched_buckets`: azimuths where production
rises, drops into shadow and comes back. That information cannot be expressed in
the file format; the heatmap is the right model for it.

The mirror case is not counted, and cannot be: production that starts under an
obstacle's edge and simply stops when the sun climbs behind it — no return — is
not a notch, but it misleads a forecast the same way. The counter only reports
dips that come back; a bucket that ends in shadow is left to the `below` reason and
to the heatmap.

Two limits stay, and both would need a model rather than data: the panel's own
orientation is inside the curve (a south-facing array produces little in the east
at the same elevation), and a cell keeps its best moment, so shading that happens
only sometimes — leaves, a railing — leaves a producing cell behind.

So this is a **cross-check**, not a replacement for a horizon derived from a site
survey or panorama: it answers "does the array produce where the horizon says it
should", using no model and no weather data.

A direction the grid never covered is written as `90.0` (the format has no
"unknown") but reported as `thin`. A `compare` file without a usable line, or
without a single shared azimuth, is an error rather than agreement — and the
comparison is read and checked **before** the target is replaced, so a typo in
the panorama path cannot cost the file a forecast is reading.

The file is written **atomically** to the path you name: it appears complete or
not at all. Azimuths where nothing ever produced get `90.0` ("never unshaded"),
and elevations are clamped at `0.0` — a panel produces a little below the
geometric horizon, but a negative horizon is nothing a forecast can use.

## Entities

| Entity | Meaning |
| --- | --- |
| `image.<name>_heatmap` | the heatmap |
| `sensor.<name>_status` | `recording`, `importing`, `empty`, `sensor_missing` (gone from the registry) or `sensor_unavailable` (`unavailable`/`unknown`); attributes carry the integration version, the configuration entry's `entry_id`, the grid, the filled cells, the reference power, the last sample, the cadence analysis and the last import |

## Notes and limits

* The maximum per cell is monotone by design — compare `1°` and `3°` images or
  two entries rather than expecting a time series.
* Cloud integrations report with a delay of minutes. The value is placed where
  the sun stood when the update arrived — a little further along its path, i.e.
  later in the day. In the afternoon that shifts the band westward; in the morning
  it moves toward the meridian (south on the northern hemisphere, north on the
  southern). Nothing compensates for it.
* A sensor that publishes only every five minutes cannot fill one-degree bins
  near the horizon, where the azimuth changes fast. The cadence analysis in the
  resolution step measures exactly that.
* The scaling factor only changes the rendered PNG, never the stored grid. It
  keeps the image sharp when the card is wider than the native pixel count;
  1× is fine for a small tile.
* Recorder retention applies to the raw part of an import. Raising
  `purge_keep_days` does not bring back values that were already purged, and a raw
  state history grown to a year is expensive to keep and expensive to shrink
  again. For a year of history, import the long term statistics (accuracy drops to
  one value per hour) or a CSV from a time series database, if you have one.
  Otherwise: have patience and wait a year for the image to fill.
* A grid change does not resample the data. Every occupied cell moves by its
  centre into exactly one cell of the new grid: a **finer** grid leaves the
  neighbours empty, so the band turns dotted or checkered until new measurements
  fill it — nothing is lost, and re-importing the long term statistics with
  *spread hourly values along the sun path* refills it at once (`fill only` keeps
  the measured cells). A **coarser** grid merges cells and keeps the maximum of
  each, which loses detail by design. Cells outside changed bounds are dropped.
* A device that reports `unknown` or `unavailable` while it sleeps (a battery
  inverter at night, for example) makes the status sensor say
  `sensor_unavailable` until the first value comes back. That is not a fault;
  the repair issue only appears after the configured silence has passed (three
  days by default), and it is a warning: a source that is quiet by nature can be
  allowed a week or two, or no warning at all.

## Troubleshooting

* **The status sensor says `sensor_unavailable`.** The source sensor is
  `unknown` or `unavailable` right now — normal for a battery inverter at night
  or a cloud integration between polls. Recording resumes with the first usable
  value; nothing is lost, the status keeps the last one.
* **The status sensor says `sensor_missing`.** The entity no longer exists: it
  was renamed, deleted, or its integration was removed. Pick the new entity under
  *Reconfigure*, or the entry stays silent.
* **The status sensor says `empty` — *Waiting for first data*.** The source sensor
  is available, but Spot of Shade records only values it sees *change*: the sample's time
  is the state's own `last_changed`, so the value that is already sitting in the
  entity never becomes a measurement, and neither does a poll that repeats the same
  number (a plateau). After a reset, or with a sensor that rarely changes, the map
  therefore stays empty until its first real value — possibly longer than the
  sensor's own update interval.
* **An import changed nothing visible.** The per-cell maximum never decreases,
  so an import only shows up when it finds a value larger than the one already in
  a cell. The *samples* attribute of the status sensor grows even when the image
  does not — that is not a failed import.
* **The picture is not cropped to the data.** Crop `auto` follows the
  measurements; with too few it falls back to the sun's arc for a PV sensor and
  keeps the full azimuth otherwise. With `manual`, 0 to 360 is the whole circle.
  A frame that would cross the grid's seam is not cropped in azimuth and keeps
  its full width; the elevation is still cropped.
* **The picture stays black.** The status sensor tells why: `empty` (waiting for
  its first value, above), `sensor_missing`, `sensor_unavailable` (above), or a
  sensor whose values were all rejected — check the unit, the upper limit and the
  grid bounds under *Reconfigure*.
* **An action is refused.** Everything that changes data or writes a file
  (`import_history`, `import_csv`, `export_csv`, `export_horizon`, `reset`) is
  admin-only; a non-admin call fails with `Unauthorized`.
* **First step for anything else:** download the diagnostics (see [Data](#data)).
  It names the configuration, the grid counters, the last import, the crop mode
  and the location the sun path was computed for, so most questions are answered
  there without a log search.

## Data

The heatmap lives in `.storage/spot_of_shade.<entry_id>` as deflated base64 (uint32
maximum plus uint16 count per cell; about 40–80 KiB for a one-degree grid).
Deleting the entry deletes the file. The maxima are uint32 with `0xFFFFFFFF`
reserved for "never measured", so a cell holds at most 4 294 967 294 W (about
4.3 GW); anything above is clamped on arrival. The sample counter saturates at
65 535 per cell.

An export from the UI, or an action call without `path`, is named
`<entry>-<timestamp>-<id>.csv`: the entry id keeps two entries with the same name
apart, the timestamp and a random suffix keep two exports within one second from
overwriting each other, and the download link serves exactly that file, not a
fresh snapshot. With `path`, the export writes to that file and replaces it — that
is the form an automation wants.

`export_horizon` writes `/config/spot_of_shade/exports/<name>-horizon.txt` (the
service name, not the entry id) unless a `path` is given. The file is meant to sit at a fixed place that a forecast reads,
so it is replaced in place on every run; the action and the settings menu both
return a ten-minute download link for it. One link per entry is valid at a time -
the next export replaces it.

### Download diagnostics

The entry's three-dot menu in *Settings → Devices & services* offers **Download
diagnostics**: one JSON with the configuration, the grid and its counters, the
last import, the cadence analysis, the crop mode with its manual bounds, the
measured box the suggestion rests on, the suggestion, the resulting window and the
location the sun path was computed for.
It does **not** contain the pixel matrix. It is the first thing to look at when the
picture is not cut as expected or an import seems to have done nothing — and it
still works while the status sensor says `sensor_missing`.

The file names the location, rounded to two decimals — about a kilometre, enough
for a sun path, and both copies are rounded (the effective one and the one stored
in the config). `location.source` says whether it came from the entry or from Home
Assistant. That is still your area, so don't paste the file into a public issue
without a look.

## Development

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python pytest   # pure logic tests, no Home Assistant

# integration tests: Home Assistant 2026.x runs on Python 3.14
uv venv --python 3.14 .venv-ha
uv pip install --python .venv-ha/bin/python -r requirements_test.txt

scripts/check.sh                      # both suites, ruff, mypy --strict, whitespace
```

`tests/test_contracts.py` reads the source instead of running it: every form field a
step reads has to be declared in that step's schema, and every key an action handler
reads in its schema. Two dead toggles in this project's history would have failed
there before anyone clicked them.

The icon in `custom_components/spot_of_shade/brand/` is AI-generated artwork: the
illustration came out of Google Gemini, was cut out and prepared in GIMP, and is
shipped as `icon.png` (256²) and `icon@2x.png` (512²). `logo.png` (512×256) and
`logo@2x.png` (1024×512) put the **Spot of Shade** wordmark under the same motif.
Home Assistant serves the brand folder for this integration since 2026.3, and the
Marketplace reads it from there before an install. Keep the sizes exactly as they are;
the browser caches them for a week.

## Licence

MIT
