# The card

The integration serves an interactive Lovelace card. It reads the stored
values through the integration's WebSocket API, so it can show the value
behind a cell, the sun's path and its current position, the range between the
June and December solstices, and an optional readout of the latest value and
the stored maximum at the current position.

To overlay two services in one card, see [The duo card](duo-card.md); for
three services, see [The trio card](trio-card.md).

All three cards are an additional way to view the heatmap. The
[image entity](../README.md#the-image-entity) remains the picture for
surfaces that show the image entity instead of a card, such as notifications
and widgets.

## Adding the card

Add the card, or open the dashboard editor and pick **Spot of Shade**. The
visual editor opens with the settings on the left and a preview on the right:

![The Spot of Shade card configuration dialog: status sensor, title, palette, brightness curve, crop, azimuth labels, readings and overlays on the left, with a heatmap preview on the right](images/card-editor.png)

*The visual editor. **Status sensor** is the only required field; **Show code
editor** switches to the YAML view with the same options.*

Choose the service's **status** sensor under **Status sensor**; the card gets
the entry ID from its `entry_id` attribute. **Title** is optional. The remaining
controls set the palette, brightness curve, crop, azimuth labels, readings at
the current sun position, and which overlays to show. The preview beside the
form shows the card with the current settings.

To edit the card as YAML, open **Show code editor** in the visual editor or
switch the dashboard editor to code view. The options are:

```yaml
type: custom:spot-of-shade-card
entity: sensor.east_status
title: East
palette: solar          # solar | magma | viridis | gray
brightness: linear      # linear (default) | sqrt
crop: auto              # auto (the service's window) | full
labels: auto            # auto (the service's setting) | none | degrees | bearings
show_sun: true
show_solstice: true
show_legend: true
show_stats: true
readings: both          # none | latest | max | both
```

`brightness` maps a cell's share of the reference to brightness: `linear` is
the default and maps it proportionally, like the image entity; `sqrt` lifts
low values so faint cells stay visible. The editor calls `sqrt`
**Boost low values**. The card examples in this documentation use `linear`,
apart from the comparison below, so the shading pattern and the true share of
the maximum stay readable.

The editor screenshot above shows **Crop: As configured** because that service
uses automatic image settings, so the preview covers the measured range. The
comparison below uses a service whose [image settings](how-it-works.md#image-settings)
crop the window manually to 130° to 250° azimuth, roughly the view from the
balcony. The card follows that window with `crop: auto`; `crop: full` shows the
whole grid again.

![The same cropped card twice: linear on the left, boost low values on the right](images/card-bkw-pv-input-crop-brightness.png)

*The same data on the 1° grid and the same crop, `brightness: linear` on the
left and `sqrt` (**Boost low values**) on the right. Linear shows the shadow
pattern and the true share of the reference. Boost lifts low cells and makes
diffuse light visible, even when it reaches only a small share of the
reference. It also reduces the contrast between bright and weak periods, so
the darker hours do not dominate the overall picture as strongly.*

The inverter output card in the [worked example](how-it-works.md#example-forecast-pv-input-and-battery-output)
uses `palette: viridis`; that section explains the battery and shading pattern
behind it.

In a sections view, leave the card at `rows: auto` or give it enough rows: its
height follows its width and the window's aspect, so a small fixed row count
lets it overflow into the section below.

## Reading the card

Hover or tap a cell for its power, number of measurements and sun position.
The dashed line marks the horizon, the thin curves the June and December
solstice paths (their daylight arc above the horizon), and an open ring the
sun's current position: a larger, heavier ring above the horizon and a smaller
one below it. The ring leaves the measured cell visible beneath it and picks
gold, amber or deep brown from the measured cells under the ring band, so it
stays readable on every palette. Where no measured cell lies under the ring,
it follows the page background instead: deep brown on light themes and gold
on dark ones. Azimuth labels thin out in narrow cards; compass letters then
fall back to the four cardinal directions. The static PNG keeps its fixed
labels. The day's path runs through the whole day, also below the horizon.
Both it and the slightly fainter solstice curves stay readable over bright and
dark cells.

The optional `readings` annotates the current sun position: `latest` the
latest value of the service's source sensor, `max` the stored maximum of the
cell there, `both` both. With the legend visible it adds two small triangles,
`latest` below the bar and `max` above it; a numbers line above the legend
shows the values in every case, also when the legend is hidden. Hover or tap
a triangle for the detail the line leaves out — the number of measurements for
the maximum, the age of the last report for the latest value; a tap keeps it
open until you tap elsewhere.

The latest value is the sensor's live state: it is hidden after 30 minutes
without a report, and a user without read permission for that sensor sees `–`.
The maximum is the stored cell value and is not clipped by the service's
`max_power`; a live value above that limit is drawn hollow and marked as over
the limit. A missing value shows as `–`.

The legend keeps the room for its triangles by mode, not by the current value,
so the card does not jump when a value appears at dawn or disappears after the
30-minute gate; the space stays empty instead.

## Requirements

A measured 0 W cell is painted in the palette's lowest opaque shade; "never
measured" stays transparent. It only reads entities the signed-in user may
read: the service's status sensor, its image, and — for the latest value — the
source sensor named in the status sensor's attributes.
