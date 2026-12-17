# Spot of Shade

A heatmap of solar production by sun position, for Home Assistant.

Every measurement from a power sensor is binned by the sun's azimuth and elevation
at that moment, with each cell keeping the highest value it has ever seen. The
result is a grey-scale image where the x-axis is azimuth, the y-axis is elevation,
and brightness is power — a fingerprint of what the solar installation really
delivers for each patch of sky, including the shadow of that tree to the
south-west, the low winter sun, and the roof ridge that cuts off the morning
light.

<p align="center">
  <img src="custom_components/spot_of_shade/brand/logo.png" alt="Spot of Shade logo" width="360">
</p>

* one service per image: a sensor per panel or PV input gives the sharpest
  picture; a summing sensor shows the whole array at once, at the cost of some
  blur (see [Choosing a sensor](#choosing-a-sensor))
* two services can share one sensor when you want different pictures of it (for
  example, another grid or crop)
* configured entirely in the UI, including an optional history import
* an interactive [Lovelace card](#card) served by the integration: hover details,
  the sun's path and current position, the solstice range, and optional readings
  at the current position
* no third-party dependencies of its own: the PNG is written with the standard
  library, and the sun position uses `astral`, which ships with Home Assistant
* German and English UI

## What it looks like

The image is black where nothing has been measured yet, and gets brighter the more
power the installation delivered at that sun position. It is a standard `image`
entity, so any card that displays an image will work:

```yaml
type: image
entity: image.east_heatmap   # the image entity of the service named "East"
name: East
```

A `picture-elements` card can add axis labels on top of it; the image URL is
`/api/image_proxy/image.east_heatmap?token=…`, which Home Assistant fills in
automatically when you use the image entity as the card's `image`.

## Choosing a sensor

For the sharpest heatmap, use one sensor per panel or PV input with a one-minute
update interval. Sensors that sum strings or the whole array work too, but more
panels per sensor and slower updates blur the result — turning a sharp shadow on
one panel into a grey veil over the array and making the picture coarser.

You can also plot other data against the sun's position instead of a calendar:

* **PV input sensors** pinpoint shading per string.
* **Solar forecast sensors** show the expected picture.
* **Other power sensors** (battery charge or discharge, grid import) place
  household behaviour along the sun's path — making overnight off-peak EV
  charging visible after sunset.

Signed battery sensors need a small template per direction; see
[How the picture works](docs/how-it-works.md).

## Installation

### Marketplace (custom repository)

The integration is not yet in the catalog, so add it as a custom repository:

1. *Settings → Marketplace → Add from link* and enter
   `github.com/knoepfchendruecker/ha-spot-of-shade`.
2. If asked for the type, choose **Integration**, then **Add**.
3. Open **Spot of Shade**, select **Install**, and restart Home Assistant.

Installing from the catalog needs no account; a custom repository does — the
Marketplace uses GitHub device sign-in (read-only public data). The Marketplace
ships with Home Assistant 2026.11, which is also the minimum version this
integration supports (declared in `hacs.json`), so there is no HACS path for
older versions.

### Manual

Copy `custom_components/spot_of_shade` into `/config/custom_components/spot_of_shade` and
restart Home Assistant. This requires Home Assistant 2026.11 or newer, like the
Marketplace path; the schemas use `probatio`, which older versions do not ship.

### Removal

1. *Settings → Devices & services → Spot of Shade*, open the service's three-dot menu and
   delete it. That also deletes the stored heatmap
   (`.storage/spot_of_shade.<entry_id>`); exported files under `/config/spot_of_shade/`
   stay where they are.
2. Remove the integration: in the Marketplace open **Spot of Shade** and uninstall it,
   or delete `custom_components/spot_of_shade` from `/config`.
3. Restart Home Assistant.

## Configuration

*Settings → Devices & services → Add integration → Spot of Shade*, five steps:

1. **PV system** — name, the power sensor, an optional upper limit, and how long
   the sensor may stay silent before a repair appears. The picker only lists
   power sensors (device class `power`, or unit `W`/`kW`). What a sensor covers
   and how often it updates determine how sharp the heatmap becomes — see
   [Choosing a sensor](#choosing-a-sensor). Measurements above the limit are
   discarded; `0` means no limit. Set
   it above what the installation can physically deliver (for example 15–20 kW
   for a 10 kWp bifacial array, which can briefly reach around 14 kW) so a
   single outlier cannot become the brightest cell and darken the whole picture.
   A live value above the limit triggers one persistent warning notification that
   disappears after 24 hours without another over-limit value; changing the
   limit does not remove stored maxima. The
   silence warning defaults to three days: the picture is a long-term record, not
   an alarm. One day is the strict choice, a week or two suits a source that is
   quiet by nature, and *never* turns the check off.
2. **Sun position** — prefilled with Home Assistant's home coordinates. Change it
   only if the panels stand somewhere else; azimuth and elevation are then
   computed for that point, and the service keeps its own copy, so moving the
   home location later does not shift an existing heatmap.
3. **Image** — how the picture looks: the azimuth ticks (no labels, degrees, or
   compass letters — German or English) and whether the picture is cropped to the
   measured area. Both are presentation-only and can be changed in the
   service's options later.
4. **Resolution** — the step first reports the measured cadence: Spot of Shade reads
   the sensor's history from the recorder (seven days, or less if the recorder
   keeps less) and shows how many values it found, the median update interval and
   how far the sun travels between two values (a gap far beyond the typical
   interval counts as silence, not as the cadence, so a slow forecast or a
   battery that idles still shows its real interval). That distance is what the
   grid has to absorb, so the recommended grid width is preselected; below twenty
   values the step calls the recommendation a rough guess. The only choice is the
   grid width (1° to 5°): the scaling factor is the whole number that brings the
   longer side closest to 720 px, so every grid width renders at about the same
   size and the height follows the elevation range (a coarse grid hits the 20×
   cap). Every option shows the real size and what its two cell arrays cost in
   memory.
5. **Import history** — optionally read the existing measurements once, starting
   at a date one year back by default. The step shows how far the recorder
   actually reaches. Can be skipped and repeated later from the service's options;
   the sources and options are described in [Importing history](docs/import.md).

Later changes go through the service's menu: **Reconfigure** re-runs the sensor,
location, bounds, and resolution steps, and its *Bounds* step is where the grid
lives; **Configure** holds the actions and
the image settings (crop, labels), described under [Options](#options). A new
service starts with the full range (0–360° azimuth, −90–90° elevation), because a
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

The settings menu of the service has six entries. Every field is also described
in the dialog itself.

* **Image** — how the heatmap is drawn, never what is stored.
  * *Azimuth ticks*: `none`, `degrees` (language-neutral), or `bearings`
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
* **Import recorder history** — re-read the recorder since a given day.
  * *Start date*: the first day of the import at 00:00 in the instance's time
    zone; older data is left untouched.
  * *Use long-term statistics*: fill periods without raw data from the hourly
    statistics — coarser, one value per hour.
  * *Spread hourly values along the sun path*: spreads each hourly value over the
    arc the sun covered in that hour, so the band stays continuous instead of
    becoming a dotted line. Applies only to values from the statistics.
  * *Fill empty cells only* (on by default): those estimates do not raise a cell
    that already holds data, so a finer grid is not degraded by coarser values.
    Off, occupied cells are raised as well, as long as the new value is larger.
  * *Delete existing data first*: empties the heatmap before the import, so old
    values cannot stay brighter than the new ones.
* **Import CSV** — merge a file from the browser upload.
  * *CSV file*: one of three shapes per line — `timestamp,watt`,
    `timestamp,azimuth,elevation,watt`, or `azimuth,elevation,watt`; where the
    position is missing it is computed from the timestamp. A header line is fine.
    Values are watts, without a unit suffix: a kW export must be converted first.
    Azimuth must be 0–360 and elevation −90–90, and the service's upper limit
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
* **Export horizon** — writes the production-onset curve of this service to
  `/config/spot_of_shade/exports/<name>-horizon.txt`, replaces it and offers a
  ten-minute download link. The dialog names the thresholds it uses (band share
  25 %, peak floor 10 %); adjustable thresholds and an optional `compare` stay on
  the `spot_of_shade.export_horizon` action.
* **Reset data** — *Really delete* removes every measurement of this service; the
  image turns black and the counters start at zero again. Without an import a
  complete picture takes a year to grow back; the recorder and the long-term
  statistics can refill it (see [Notes and limits](docs/notes-and-limits.md)).

## Actions

All actions that change data or write a file — `import_history`, `import_csv`,
`export_csv`, `export_horizon`, and `reset` — require an administrator; a non-admin
call is refused with `Unauthorized`. The service's settings menu runs the same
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

The meaning of the curve, its thresholds, and the file format are in
[Horizon export](docs/horizon.md).

## Entities

| Entity | Meaning |
| --- | --- |
| `image.<name>_heatmap` | the heatmap |
| `sensor.<name>_status` | `recording`, `importing`, `empty`, `sensor_missing` (gone from the registry), or `sensor_unavailable` (`unavailable`/`unknown`); attributes carry the integration version, the service's `entry_id`, the source sensor, its `max_power` discard limit, a compact `grid` and `stats` group (`filled_cells`, `samples`, `reference_watt`, `last_sample`). Deep diagnostics (cadence analysis, last import, suggestion, window, and progress) live in the diagnostics download. States and what to do are in [Troubleshooting](docs/troubleshooting.md) |

## Card

The integration serves an interactive Lovelace card: the value behind a cell on
hover, the sun's path and current position, the solstice range, and an optional
readout of the latest value and the stored maximum at the current position. It
does not replace the heatmap image, which stays the picture for notifications,
the app and the watch.

1. *Settings → Dashboards → Resources → Add resource*:
   URL `/spot_of_shade/spot-of-shade-card.js?v=0.3.2`, type **JavaScript
   module**. Increase the query after an update; the browser caches the file.
2. Add the card and pick the service's status sensor:

```yaml
type: custom:spot-of-shade-card
entity: sensor.east_status
```

All options and behaviour are in [The card](docs/card.md).

## Documentation

| Topic | Document |
| --- | --- |
| How the picture is placed and the sun position | [How the picture works](docs/how-it-works.md) |
| The card: options, readings, and behaviour | [The card](docs/card.md) |
| Recorder history, long-term statistics, and CSV imports | [Importing history](docs/import.md) |
| Horizon export | [Horizon export](docs/horizon.md) |
| Data, storage, and diagnostics | [Data](docs/data.md) |
| Troubleshooting | [Troubleshooting](docs/troubleshooting.md) |
| Notes and limits | [Notes and limits](docs/notes-and-limits.md) |
| Development, tests, and release | [Development](docs/agents/development.md) |

## Licence

MIT
