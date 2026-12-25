# The duo card

The duo card overlays two Spot of Shade services in one heatmap. Each service
keeps its own colour, and a cell where both have measurements shows the mixed
colour. It is a card-only view: the two services stay independent, the stored
data is unchanged, and there is no combined image entity or PNG.

Typical use is a battery: one service records charging, the other discharging,
each fed by its own template helper (see
[Battery charge and discharge from one signed sensor](helpers.md#battery-charge-and-discharge-from-one-signed-sensor)).
The card also works for any other pair of services, for example two roof
orientations or import and export.

![The Spot of Shade Duo card: battery charge and discharge over the sun position, with per-channel statistics, reading markers and two legend ramps](images/card-duo-charge-discharge.png)

*The duo card for battery charging and discharging: charge in teal, discharge
in amber, mixed where both were measured at the same sun position. The two
ramps show each channel's reference; the markers show the latest value and the
cell maximum at the current sun position.*

## Adding the card

Pick **Spot of Shade Duo** in the dashboard editor and choose the two status
sensors. Or add it as YAML:

```yaml
type: custom:spot-of-shade-duo-card
entity: sensor.battery_charge_status
entity_second: sensor.battery_discharge_status
title: Battery
label: Charge
label_second: Discharge
colors: teal-amber
scale: channel
brightness: linear     # linear (default) | sqrt
crop: auto
labels: auto
show_sun: true
show_solstice: true
show_legend: true
show_stats: true
readings: both
```

`entity` is required; without `entity_second` the card asks for a second
status sensor. `title` is the card heading; without it the card joins the two
channel names. `label` and `label_second` name the
two channels in the legend, the tooltip and the statistics; without them each
channel takes its service title.

`show_sun`, `show_solstice` and `show_legend` work as on [the single
card](card.md); the legend is the two-ramp legend described below. With
`show_stats` (default) the header shows filled cells and measurements for each
channel separately. There is no combined sum: the two services measure
different directions and report at their own intervals.

`readings` works like on the single card and defaults to `both`: each channel's
bar carries an outline marker above for the stored maximum of the current cell
and a yellow marker below for the live value of its source sensor. Two lines
above the legend show each channel's live value and cell maximum, or only the
selected reading. A live value older than 30 minutes or above the service's
limit is marked the same way as on the single card. The lines stay visible when
`show_legend` is off, while the markers are hidden with the legend. The markers
have tooltips with the sample count or the age of the last report; set
`readings: none` to hide the lines and markers.

## Reading the card

Every cell has two shares, one per channel. The first channel is drawn in the
first colour, the second channel in the second colour, and the two add up:

- no measurement or a measured 0 W in both channels: the card background
- only the first channel: the first colour, brighter with its share
- only the second channel: the second colour, brighter with its share
- both channels: the mixed colour, for example yellow for teal and amber

The mixed colour means both channels were measured at the same sun position,
usually on different days. It does not mean both happened at the same moment.
A measured 0 W contributes no colour; the tooltip still tells it apart from
"no measurement".

Hover or tap a cell for one line per channel with its stored maximum and
measurement count, or `No measurement` when the channel has no value in that
cell. The cell's sun position follows at the end. Because it floats near the
pointer and grows with long channel names, it may cover part of the heatmap in
narrow cards or with long labels; use `label` and `label_second` to shorten the
names.
The dashed horizon, the sun path, the solstice paths and the azimuth labels work
as in [The card](card.md); the dashed horizon is drawn only where neither
channel has a measurement.

The legend has two separate colour ramps, one per channel. Each runs from near
black for small positive shares to the channel's colour at its reference, shown
as the number at the end of the bar. A measured 0 W adds no colour and shows the
card background.

### Brightness scale

`scale: channel` is the default. Each channel is scaled to its own largest
value in the visible window, so both directions use the full colour range. This
matters when the directions differ by an order of magnitude, as they do on a
battery: charging may reach 10 kW while discharging stays near 1 kW. The axis
bars of the legend name each channel's reference in watts. The cost is that
brightness means "share of this channel's own maximum", not absolute power;
the tooltip and the legend values give the real values. In this mode the mixed
colour means both channels are near their own maxima, not equal watts.

`scale: shared` scales both channels to the largest value of either channel, so
brightness is directly comparable between them. The weaker direction then
stays correspondingly dim, especially with `brightness: linear`.

`brightness: linear` (default) maps shares proportionally and matches the
image entity; `sqrt` boosts low shares within each channel. The example above
uses `linear`. See the [brightness comparison](card.md#adding-the-card) on the
single card for what the two curves show.

## Colours

`colors` picks a tested pair whose additive mix is a colour of its own:

| Value | First channel | Second channel | Mixed |
| --- | --- | --- | --- |
| `teal-amber` | teal | amber | pale yellow |
| `blue-orange` | blue | orange | pale pink |
| `green-magenta` | green | magenta | pale blue |

Swap the two services to swap the colours.

## Crop

- `crop: auto` (default) shows the bounding box of the two services' own
  windows, so each service's crop setting still shapes the combined view. In
  the editor the option is called **Service crops**.
- `crop: full` shows the whole union grid of both services.

`labels: auto` takes the azimuth label setting of the first service; the editor
calls it **Same as first service**.

## Requirements

The card derives one view grid from the two stored grids. It needs:

- the same cell size in both services;
- bounds on the same cell lattice: the difference between their azimuth and
  elevation starts must be a multiple of the cell size;
- the same stored installation location, within `max(0.01°, cell size / 100)`
  degrees. A difference of that size moves only about one percent of the
  samples into a neighbouring cell.

The bounds themselves may differ. A charge service limited to −10° elevation
and a discharge service reaching −90° are combined into a grid covering both;
cells outside one service's bounds simply have no measurements for that
channel. A mismatch in cell size, lattice or location is reported in the card
instead of drawing a shifted picture; the card retries in the background, so a
corrected service appears without reloading the dashboard. For a location
mismatch, set the same location on both services under Reconfigure → Location.
The signed-in user needs read permission for the status and image entity of
both services.

### Aligning the grids

The simplest rule is: give both services the same cell size and make both
lower bounds multiples of the cell size, leaving the upper bounds alone. For a
charge service with 3° cells from 40° to 320° azimuth, set the azimuth start to
39° and keep 320°; the grid starts one degree earlier and still covers every
azimuth it accepted before. A lower elevation start is rounded down the same
way, for example −10° to −12° with 3° cells; the upper bound stays at 90°. A
full-circle grid with an unaligned anchor moves both bounds together instead,
for example 40° to 40° becomes 39° to 39°, so it stays a full circle.

The card computes this suggestion from the two status sensors when a grid
mismatch occurs and names the values to change. Reconfiguring a service regrids
its stored measurements onto the new grid by cell centre: a target cell keeps
the largest maximum of the old cells mapped to it and sums their counts. A
coarser cell size therefore merges old cells into fewer, less detailed cells;
the smaller maxima of merged cells are no longer kept separately. A finer grid
maps each old cell into one new cell without inventing detail. Cells whose
centre falls outside the new bounds are dropped; lowering a lower bound expands
the grid and therefore drops no cells.

## Limits

The card is built for exactly two channels. Three or more colours mixed
additively cannot be told apart reliably, their legend would need more than two
dimensions, and the flows of a real battery depend on its state of charge,
which a sun-position map does not show. For further flows use another card or
the individual service cards.

Three services can be combined in the experimental [trio card](trio-card.md),
which shows only the dominant channel per cell.

Surfaces that show an image entity instead of a Lovelace card keep showing the
single-service images.
