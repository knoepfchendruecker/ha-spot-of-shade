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
   actually reaches. Can be skipped and repeated later from the entry's options;
   the sources and options are in [Importing history](docs/import.md).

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
coarser one merges cells and loses detail (see [Notes and limits](docs/notes-and-limits.md)).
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
    under [CSV format](docs/import.md#csv-format).
  * *Fill gaps between samples*: spreads each timestamped value over the arc up to
    the next one, at most an hour, and only above the horizon. An estimate, and
    pointless for files without timestamps.
  * *Fill empty cells only* and *Delete existing data first*: as in the recorder
    import.
* **Export CSV** — writes the current heatmap to `/config/spot_of_shade/exports/` with a
  timestamped name and shows a download link valid for ten minutes. A fixed name
  for an automation comes from the action's optional `path`, which replaces that
  file instead.
* **Export horizon** — writes the production-onset curve of this entry to
  `/config/spot_of_shade/exports/<name>-horizon.txt`, replaces it and offers a
  ten-minute download link. The dialog names the thresholds it uses (band share
  25 %, peak floor 10 %); adjustable thresholds and an optional `compare` stay on
  the `spot_of_shade.export_horizon` action.
* **Reset data** — *Really delete* removes every measurement of this entry; the
  image turns black and the counters start at zero again. Without an import a
  complete picture takes a year to grow back; the recorder and the long term
  statistics can refill it (see [Notes and limits](docs/notes-and-limits.md)).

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
  path: spot_of_shade/exports/horizon-example.txt
  compare: custom_components/open_meteo_solar_forecast/horizon.txt
  # share: 25 (the default) follows direct sunlight; 3 is the onset curve
response_variable: result

# delete every measurement (needs confirm)
action: spot_of_shade.reset
data:
  entry_id: 01JABCDEF...
  confirm: true
```

The meaning of the curve, its thresholds and the file format are in
[Horizon export](docs/horizon.md).

## Entities

| Entity | Meaning |
| --- | --- |
| `image.<name>_heatmap` | the heatmap |
| `sensor.<name>_status` | `recording`, `importing`, `empty`, `sensor_missing` (gone from the registry) or `sensor_unavailable` (`unavailable`/`unknown`); attributes carry the integration version, the configuration entry's `entry_id`, the source sensor and its `max_power` discard limit, the grid, the filled cells, the reference power, the last sample, the cadence analysis and the last import. States and what to do are in [Troubleshooting](docs/troubleshooting.md) |

## Card

The integration serves an interactive Lovelace card. It reads the stored
values through the integration's WebSocket API, so it can show the values
behind a cell, the sun's path and its current position, and the range between
the June and December solstices.

1. *Settings → Dashboards → Resources → Add resource*:
   URL `/spot_of_shade/spot-of-shade-card.js?v=0.3.0`, type **JavaScript
   module**. Increase the query after an update; the browser caches the file.
2. Add the card, or open the dashboard editor and pick **Spot of Shade**:

```yaml
type: custom:spot-of-shade-card
entity: sensor.east_status
title: East
palette: solar          # solar | magma | viridis | gray
scale: sqrt             # linear | sqrt
crop: auto              # auto (the entry's window) | full
labels: auto            # auto (the entry's setting) | none | degrees | bearings
show_sun: true
show_solstice: true
show_legend: true
show_stats: true
readings: both          # none | latest | max | both
```

`entity` is the entry's **status** sensor; the card gets the entry ID from its
`entry_id` attribute. The visual editor offers the same fields. Hover or tap a
cell for its power, number of measurements and sun position. The card needs
the card API version 1; an older integration shows a hint instead of an empty
picture. It does not replace the heatmap image, which stays the picture for
notifications, the app and the watch.

The optional `readings` option (on by default) annotates the current sun
position: `latest` the latest value of the entry's source sensor, `max` the
stored maximum of the cell there, `both` both. With the legend visible it adds
two small triangles, `latest` below the bar and `max` above it; a numbers line
above the legend shows the values in every case, also when the legend is hidden. The
latest value is the sensor's live state: it is hidden after 30 minutes without
a report, and a user without read permission for that sensor sees `–`. The
maximum is the stored cell value and is not clipped by the entry's `max_power`;
a live value above that limit is drawn hollow and marked as over the limit.

## Documentation

| Topic | Document |
| --- | --- |
| How the picture is placed and the sun position | [How the picture works](docs/how-it-works.md) |
| Recorder history, long-term statistics and CSV imports | [Importing history](docs/import.md) |
| Horizon export | [Horizon export](docs/horizon.md) |
| Data, storage and diagnostics | [Data](docs/data.md) |
| Troubleshooting | [Troubleshooting](docs/troubleshooting.md) |
| Notes and limits | [Notes and limits](docs/notes-and-limits.md) |
| Development, tests and release | [Development](docs/agents/development.md) |

## Licence

MIT
