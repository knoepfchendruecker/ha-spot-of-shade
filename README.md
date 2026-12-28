<img src="custom_components/spot_of_shade/brand/icon.png" width="64" height="64" alt="" align="left">

# Spot of Shade

<br clear="left">

A heatmap of solar production by sun position, for Home Assistant.

Each measurement from a power sensor is placed in a cell for the sun's azimuth
and elevation at that moment. Every cell keeps the highest value it has ever
seen. The result is a grey-scale image where the x-axis is azimuth, the y-axis
is elevation, and brightness is power — a fingerprint of what the solar
installation really delivers for each patch of sky, including the shadow of
that tree to the south-west, the low winter sun, and the roof ridge that cuts
off the morning light.

* one service per image: a sensor per panel or PV input gives the sharpest
  picture; a summing sensor shows the whole system at once, at the cost of some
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

![The interactive card for BKW PV Input: measured power by sun position, with a colour legend and the sun marked by an open ring](docs/images/card-bkw-pv-input.png)

*The interactive card for a PV input on a 1° grid. Bright cells are the highest
measured power at that sun position; the open ring marks the sun.*

Over time, the picture forms a silhouette of what shades your solar panels:
walls, trees, a railing. It is like an ultra-long-exposure photograph taken over
months or years with a very low-resolution black-and-white camera. The [worked
example](docs/how-it-works.md#example-forecast-pv-input-and-battery-output)
shows how to read these patterns.

The heatmap is also available as a standard `image` entity, described under
[The image entity](#the-image-entity).

## The image entity

![The grey-scale image entity of a solar forecast with compass labels below the picture](docs/images/image-entity-solar-forecast.png)

*The standard image entity of a solar forecast on a 3° grid: fixed grey-scale
cells and compass labels, without the interactive card's colours, sun marker
or hover details.*

The image is black where nothing has been measured yet, and gets brighter the
more power the installation delivered at that sun position. A shared heatmap says
more than its dark cells suggest: its shape and axes reveal the hemisphere and
approximate latitude, and the maxima hint at the solar panels' orientation. See
[Sharing images](docs/data.md#sharing-images).

It is a standard `image` entity, so any card that displays an image will work:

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
update interval. Sensors that sum strings or the whole system work too, but more
panels per sensor and slower updates blur the result — turning a sharp shadow on
one panel into a grey veil over all panels and making the picture coarser.

PV inputs often report voltage and current instead of power. A template sensor
can multiply the two for an input; one sensor and one service per input keep
shading sharper than a single sensor that sums all panels. A battery that reports
charge and discharge in one signed value needs one helper per direction, each
with its own service. See
[Power from voltage and current](docs/helpers.md#power-from-voltage-and-current)
and [Battery charge and discharge from one signed sensor](docs/helpers.md#battery-charge-and-discharge-from-one-signed-sensor)
for the templates.

You can also plot other data against the sun's position instead of a calendar:

* **PV input sensors** pinpoint shading per string.
* **Solar forecast sensors** show the expected picture.
* **Other power sensors** (battery charge or discharge, grid import) place
  household behaviour along the sun's path — making overnight off-peak EV
  charging visible after sunset.

![The Solar Forecast card: expected production by sun position](docs/images/card-solar-forecast.png)

*A solar forecast service for the same installation, on a 3° grid: the pattern
the forecast expects, not measured production. The open ring again marks the
sun.*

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
2. **Location, image, resolution.** The location is prefilled from Home
   Assistant; the image and resolution steps start with suitable defaults.
   Continue unchanged. Later, *Configure* changes the image settings and
   *Reconfigure* the sensor, location, measurement range and resolution.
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
[quick start](#quick-start) shows the same path with the defaults. Open
*Settings → Devices & services → Add integration → Spot of Shade*.

### PV system

Name the service, choose the power sensor, and optionally set an upper limit
and an inactivity warning. The picker only lists power sensors (device class
`power`, or unit `W`/`kW`). What a sensor covers and how often it updates
determine how sharp the heatmap becomes; see [Choosing a sensor](#choosing-a-sensor).

**Upper limit.** Measurements above it are discarded; `0` means no limit. Set it
above what the installation can physically deliver so a single outlier cannot
become the brightest cell and darken the whole picture. For example, a 10 kWp
bifacial system can briefly reach around 14 kW, so 15–20 kW suits it. A live
value above the limit triggers one persistent warning notification that
disappears after 24 hours without another over-limit value. Changing the limit
does not remove stored maxima.

**Inactivity warning.** Defaults to three days: the picture is a long-term
record, not an alarm. One day is the strict choice, a week or two suits a source
that is quiet by nature, and *Never* turns the check off.

### Location

Required. Prefilled with Home Assistant's home coordinates, rounded to five
decimals (about one metre) so the form does not carry long coordinate fractions.
Change it if the panels stand somewhere else. The service stores its own copy,
so moving the home location later does not shift an existing heatmap. Exact
coordinates are not required; a location within a few kilometres is accurate
enough for the sun's position. The latitude sets the shape of the yearly sun
band; see [How latitude shapes the picture](docs/how-it-works.md#how-latitude-shapes-the-picture)
for synthetic example shapes from Iceland, Central Europe and the equator.

### Image

How the picture looks: the azimuth ticks (no labels, degrees, or compass letters
— German or English) and whether the picture is cropped to the measured area.
Both are presentation-only and can be changed in the service's options later.

### Resolution

Spot of Shade reads the sensor's history from the recorder (seven days, or less
if the recorder keeps less) and reports the number of values, the median update
interval, and how far the sun travels between two values. A gap far beyond the
typical interval counts as silence, not as the cadence, so a slow forecast or a
battery that idles still shows its real interval.

That distance is what the grid has to absorb, so the recommended grid width is
preselected; below twenty values the recommendation is a rough guess. The only
choice is the grid width (1° to 5°). A cell is the heatmap's logical pixel: one
patch of sky. The rendered image can scale each cell to several screen pixels.
The scaling factor is the whole number that brings the longer side closest to
720 px, so every grid width renders at about the same size and the height follows
the elevation range (a coarse grid hits the 20× cap). Every option shows its real
size and what its two cell arrays cost in memory.

### Import history

Optionally read the existing measurements once, starting at a date one year back
by default. The step shows how far the recorder actually reaches. It can be
skipped and repeated later from the service's options; the sources and options
are described in [Importing history](docs/import.md).

### Changing settings

**Reconfigure** in the service's menu re-runs the sensor, location, measurement
range, and resolution steps; its *Measurement range* step is where the grid
lives. **Configure** holds the actions and the image settings (crop, labels),
described under [Options](#options).

### Measurement range and the grid

A new service starts with the full range (0–360° azimuth, −90–90° elevation),
because a battery reports at night and a bound that silently drops those
measurements is a trap. South of the equator the full circle starts at south
instead of north, so the sun's arc sits in the middle of the picture rather than
on both edges — the grid keeps the same size, only its column order changes.
Restrict the measurement range only to save memory — the picture is cropped
anyway.

Changing the grid remaps the stored data by cell centre: a finer grid leaves
neighbours empty, a coarser one merges cells and loses detail, and cells outside
the new measurement range are dropped. See
[Notes and limits](docs/notes-and-limits.md).

### Exports

Exports return a download link valid for ten minutes, or until the service is
reloaded or Home Assistant restarts; the browser or a client saves the file.

### Options

The settings menu of the service has six entries. Every field is also described
in the dialog itself.

* **Image** — ticks and crop; see [How the picture works](docs/how-it-works.md#image-settings).
* **Import recorder history** — recorder or long-term statistics; see [Importing history](docs/import.md).
* **Import CSV** — CSV merge with optional gap filling; see [Importing history](docs/import.md#import-a-csv).
* **Export CSV** — current heatmap as CSV download; see [Data](docs/data.md).
* **Export horizon** — production-onset curve with thresholds; see [Horizon export](docs/horizon.md).
* **Reset data** — *Really delete* clears the heatmap; see [Notes and limits](docs/notes-and-limits.md).

## Actions

Three admin-only actions cover automations: `import_history`, `export_csv`, and
`export_horizon`. The export actions return download links valid for ten
minutes, or until the service is reloaded or Home Assistant restarts. See
[Actions](docs/actions.md) for their parameters, YAML examples, how to find the
service's entry ID, and how to save a link with Home Assistant's
[Downloader](https://www.home-assistant.io/integrations/downloader/) integration.

## Entities

| Entity | Meaning |
| --- | --- |
| `image.<name>_heatmap` | the heatmap |
| `sensor.<name>_status` | current state, counts and source information; states below, attributes in [Data](docs/data.md#status-sensor) |

**Status sensor states**

* `recording`: measurements are being recorded.
* `importing`: an import is running (see [Importing history](docs/import.md)).
* `empty`: waiting for first data after setup or reset.
* `sensor_missing`: the source sensor is gone from the registry.
* `sensor_unavailable`: the source sensor is `unavailable` or `unknown`. See
  [Troubleshooting](docs/troubleshooting.md) for what to do.

## Card

The integration serves an interactive Lovelace card: the value behind a cell on
hover, the sun's path and current position, the solstice range, and an optional
readout of the latest value and the stored maximum at the current position. The
image entity remains available for surfaces that show images rather than
Lovelace cards, such as notifications and widgets.

Add the card and pick **Spot of Shade**. In the visual editor, choose the
service's status sensor; **Show code editor** switches to YAML. Or add it
directly as YAML:

```yaml
type: custom:spot-of-shade-card
entity: sensor.east_status
```

All options and behaviour are in [The card](docs/card.md).

Two services can be overlaid in one heatmap with **Spot of Shade Duo**, for
example battery charging and discharging. It is a separate card with its own
options; see [The duo card](docs/duo-card.md).

Three services can be overlaid in the experimental **Spot of Shade Trio** card.
Each cell shows only the dominant channel; the palette is fixed and statistics
are off by default. See [The trio card](docs/trio-card.md).

## Documentation

| Topic | Document |
| --- | --- |
| How values are placed, an example site, and the sun position | [How the picture works](docs/how-it-works.md) |
| Template helpers for voltage/current inputs and signed battery sensors | [Sensor helpers](docs/helpers.md) |
| The card: options, readings, and behaviour | [The card](docs/card.md) |
| Two services overlaid in one heatmap | [The duo card](docs/duo-card.md) |
| Three services overlaid, dominant channel only (experimental) | [The trio card](docs/trio-card.md) |
| Recorder history, long-term statistics, and CSV imports | [Importing history](docs/import.md) |
| Horizon export | [Horizon export](docs/horizon.md) |
| Actions (`spot_of_shade.*`) with YAML examples | [Actions](docs/actions.md) |
| Data, storage, diagnostics, and sharing | [Data](docs/data.md) |
| Troubleshooting | [Troubleshooting](docs/troubleshooting.md) |
| Notes and limits | [Notes and limits](docs/notes-and-limits.md) |
| Development, tests, and release | [Development](docs/development/development.md) |

## Licence

MIT
