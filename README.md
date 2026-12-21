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

![The interactive card for BKW PV Input: measured power by sun position, with a colour legend and the sun near the lower solstice path](docs/images/card-bkw-pv-input.png)

*The interactive card for a PV input. Bright cells are the highest measured
power at that sun position; the orange dot is the sun at capture time, near the
lower December solstice path. The [worked
example](docs/how-it-works.md#example-forecast-pv-input-and-battery-output)
explains the shading behind the pattern.*

The heatmap is also available as a standard `image` entity, described under
[The image entity](#the-image-entity).

## The image entity

![The grey-scale image entity of a solar forecast with compass labels below the picture](docs/images/image-entity-solar-forecast.png)

*The standard image entity of a solar forecast: fixed grey-scale cells and
compass labels, without the interactive card's colours, sun marker or hover
details.*

The image is black where nothing has been measured yet, and gets brighter the
more power the installation delivered at that sun position. It is a standard
`image` entity, so any card that displays an image will work:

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

PV inputs often report voltage and current instead of power. A template sensor
can multiply the two for an input; one sensor and one service per input keep
shading sharper than a single sensor that sums the array. See
[Sensor helpers](docs/helpers.md#power-from-voltage-and-current).

You can also plot other data against the sun's position instead of a calendar:

* **PV input sensors** pinpoint shading per string.
* **Solar forecast sensors** show the expected picture.
* **Other power sensors** (battery charge or discharge, grid import) place
  household behaviour along the sun's path — making overnight off-peak EV
  charging visible after sunset.

![The Solar Forecast card: expected production by sun position](docs/images/card-solar-forecast.png)

*A solar forecast service for the same installation: the pattern the forecast
expects, not measured production. The orange dot again marks the sun at capture
time near the December solstice.*

Signed battery sensors need a small template per direction; see
[Sensor helpers](docs/helpers.md#battery-charge-and-discharge-from-one-signed-sensor).

<!-- ha-marketplace:exclude-start -->
## Installation and removal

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
   (`.storage/spot_of_shade.<entry_id>`). The integration writes no export files;
   files you saved yourself, for example through Downloader, stay where they are.
2. Remove the integration: in the Marketplace open **Spot of Shade** and uninstall it,
   or delete `custom_components/spot_of_shade` from `/config`.
3. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Quick start

After installation, *Settings → Devices & services → Add integration → Spot of
Shade* opens the setup. Most steps can keep their defaults.

1. **PV system.** Name the service, choose its power sensor and, if you know it,
   enter an upper limit slightly above the highest power that sensor can
   realistically deliver. See [Choosing a sensor](#choosing-a-sensor) for the
   sensor that gives the sharpest picture.
2. **Sun position, image, resolution.** The location is prefilled from Home
   Assistant; the image and resolution steps start with suitable defaults.
   Continue unchanged. Later, *Configure* changes the image settings and
   *Reconfigure* the sensor, location, bounds and resolution.
3. **Import history.** To start with past measurements, keep the default start a
   year back and let the import run. Otherwise skip it; the picture then grows
   from live measurements alone.
4. **Wait for the picture.** The service and its image exist when setup
   finishes. An import runs in the background and refreshes the image as it
   goes. The status sensor shows *Importing* while it runs; when it finishes, a
   notification summarizes the import, and the diagnostics download has
   detailed progress and the full import record. Most imports finish within a
   few minutes; very large imports can take longer.

Long-term statistics hold one value per hour, so an imported year starts as a
coarse, sometimes patchy band along the sun's path. Live measurements fill
empty cells and add to occupied ones over the following months. If you have a
more detailed history, for example from InfluxDB,
[import it as CSV](docs/import.md#import-a-csv) afterwards: it adds denser
points along the path, but the grid width still sets the cell size.

## Configuration reference

The steps below explain the choices in the setup; the
[quick start](#quick-start) shows the same path with the defaults.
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
Cells outside the new bounds are dropped. Exports are downloads: the integration
returns a ten-minute link and never writes an export file, so no file editor is
needed to get the data out.

### Options

The settings menu of the service has six entries. Every field is also described
in the dialog itself.

* **Image** — azimuth ticks and crop mode with manual bounds; affects only the
  picture, never the stored data. Details are in
  [How the picture works](docs/how-it-works.md#image-settings).
* **Import recorder history** — re-read the recorder from a chosen day, use
  long-term statistics, spread hourly values, fill empty cells only, or delete
  existing data first; see [Importing history](docs/import.md) for the switches.
* **Import CSV** — merge an uploaded `timestamp,watt`,
  `timestamp,azimuth,elevation,watt`, or `azimuth,elevation,watt` file, with
  optional gap filling and fill-empty/delete-first behaviour; see
  [Importing history](docs/import.md#import-a-csv).
* **Export CSV** — offer the current heatmap as a CSV download with a ten-minute
  link; no file is written; see [Data](docs/data.md).
* **Export horizon** — estimate the production-onset curve with adjustable band
  share and peak floor and offer it as a download; see
  [Horizon export](docs/horizon.md).
* **Reset data** — *Really delete* empties the heatmap and restarts the counters;
  see [Notes and limits](docs/notes-and-limits.md).

## Actions

Three admin-only actions cover automations: `import_history`, `export_csv`, and
`export_horizon`. The export actions return ten-minute download links and write
no files. See [Actions](docs/actions.md) for their parameters, YAML examples,
how to find the service's entry ID, and how to save a link with Home
Assistant's Downloader integration. Downloader is separate and must be added
and configured by the user first; Spot of Shade does not install it.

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
   URL `/spot_of_shade/spot-of-shade-card.js`, type **JavaScript module**.
   The integration serves the file with cache revalidation, so updates arrive
   on a normal reload without editing the resource URL. A query string left on
   an existing resource URL is harmless.
2. Add the card and pick **Spot of Shade**. In the visual editor, choose the
   service's status sensor; **Show code editor** switches to YAML. Or add it
   directly as YAML:

```yaml
type: custom:spot-of-shade-card
entity: sensor.east_status
```

All options and behaviour are in [The card](docs/card.md).

## Documentation

| Topic | Document |
| --- | --- |
| How values are placed, an example site, and the sun position | [How the picture works](docs/how-it-works.md) |
| Template helpers for voltage/current inputs and signed battery sensors | [Sensor helpers](docs/helpers.md) |
| Actions and YAML examples | [Actions](docs/actions.md) |
| The card: options, readings, and behaviour | [The card](docs/card.md) |
| Recorder history, long-term statistics, and CSV imports | [Importing history](docs/import.md) |
| Horizon export | [Horizon export](docs/horizon.md) |
| Data, storage, and diagnostics | [Data](docs/data.md) |
| Troubleshooting | [Troubleshooting](docs/troubleshooting.md) |
| Notes and limits | [Notes and limits](docs/notes-and-limits.md) |
| Development, tests, and release | [Development](docs/development/development.md) |

## Licence

MIT
