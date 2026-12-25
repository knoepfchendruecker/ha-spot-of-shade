# The trio card (experimental)

> **Experiment** marks experimental cards in Spot of Shade. The trio card is
> experimental: its options, behaviour and colours may change between releases,
> and the card itself may be removed in a future release. Changes are recorded
> in the changelog and release notes. The stored data and the other cards are
> not affected.

The trio card overlays three Spot of Shade services in one heatmap. Each
service keeps its own fixed colour and is scaled to its own reference: the
largest stored value in the current crop, or in the whole union grid with
`crop: full`. Every cell shows the dominant channel only, meaning the channel
whose stored value is the largest share of its reference at that sun position.
It is a card-only view: the three services stay independent, the stored data is
unchanged, and there is no combined image entity or PNG.

![The Spot of Shade Trio card: battery charge, direct solar power and battery discharge over the sun position, with three colour ramps and readings](images/card-trio-charge-direct-discharge.png)

*The trio card for a home battery: charging in bluish green, direct solar power
in blue and discharging in vermillion, with the dominant channel shown in each
cell. The three lines above the legend show each channel's latest reading; each
ramp shows one channel's reference.*

Typical use is a home battery: one service records charging, one records
direct solar power used in the house and one records discharging, each fed by
its own template helper (see
[Sensor helpers](helpers.md)). The card also works for any other three
services, for example three roof orientations.

## Adding the card

Pick **Spot of Shade Trio** in the dashboard editor and choose the three status
sensors. Or add it as YAML:

```yaml
type: custom:spot-of-shade-trio-card
entity: sensor.battery_charge_status
entity_second: sensor.solar_direct_status
entity_third: sensor.battery_discharge_status
title: Battery
label: Charge
label_second: Direct
label_third: Discharge
brightness: linear     # linear (default) | sqrt
crop: auto
labels: auto
show_sun: true
show_solstice: true
show_legend: true
show_stats: false
readings: both
```

`entity` is required; without `entity_second` or `entity_third` the card asks
for the missing status sensor. `title` is the card heading; without it the card
joins the three channel names with a middle dot. `label`, `label_second` and
`label_third` name the three channels in the legend, tooltip, readings and
statistics; without them each channel takes its service title.

`show_sun`, `show_solstice` and `show_legend` work as on [the single
card](card.md); the legend is the three-ramp legend described below. With
`show_stats: true` (default off) the header shows filled cells and measurements
for each channel separately in three lines. There is no combined sum: the
three services measure different flows and report at their own intervals. In
narrow cards the header lines wrap, which is why statistics are off by
default; for very narrow cards set `readings: none` as well.

`readings` works like on the single card and defaults to `both`: each channel's
bar carries an outline marker above for the stored maximum of the current cell
and a yellow marker below for the live value of its source sensor. Three lines
above the legend show each channel's live value and cell maximum, or only the
selected reading. A live value older than 30 minutes or above the service's
limit is marked the same way as on the single card. The lines stay visible when
`show_legend` is off, while the markers are hidden with the legend. The markers
have tooltips with the sample count or the age of the last report; set
`readings: none` to hide the lines and markers.

## Reading the card

Every cell has three shares, one per channel: the stored maximum divided by
that channel's reference (the largest value in the visible window, or in the
whole union grid with `crop: full`). The channel with the largest share wins
and is painted in its own colour, brighter with the curve. There is no
additive mixing and no blending when two channels are close: the second channel
is simply left out of that cell.

That means a cell where two channels were measured on different days shows
only the stronger relative value. With dense measurements, especially for
battery, solar and grid flows that report at different intervals, many cells
contain more than one channel and the losing channel can still be seen in the
tooltip. This is a known limit of the three-channel view, not a drawing error.

- no measurement or a measured 0 W in all channels: the card background
- otherwise: the dominant channel's colour, brighter with its share
- equal shares in two channels: the earlier channel in the list wins

The tooltip lists one line per channel with its stored maximum and measurement
count, or `No measurement` when the channel has no value in that cell. Channels
that are not drawn are listed too, and the cell's sun position follows at the
end. Because it floats near the pointer and grows with long channel names, it
may cover part of the heatmap in narrow cards or with long labels; use `label`,
`label_second` and `label_third` to shorten the names. The dashed horizon, the
sun path, the solstice paths and the azimuth labels work as in
[The card](card.md); the dashed horizon is drawn only where none of the three
channels has a measurement.

The legend has three separate colour ramps, one per channel. Each runs from near
black for small positive shares to the channel's colour at its reference. The
reference is the largest stored value in the current crop, shown as the number
at the end of the bar, or in the whole union grid with `crop: full`; it is per
channel, not a shared maximum. A measured 0 W adds no colour and shows the card
background.

### Colours

The colours use the Okabe-Ito palette, which stays distinguishable for common
forms of colour vision deficiency:

| Channel | Colour |
| --- | --- |
| first | bluish green `#009E73` |
| second | blue `#0072B2` |
| third | vermillion `#D55E00` |

The channel names and tooltip values give a mapping that does not rely on colour
alone. There is no colour scheme setting.

`brightness: linear` (default) maps shares proportionally and matches the
image entity; `sqrt` boosts low shares. The example above uses `linear`. See
the [brightness comparison](card.md#adding-the-card) on the single card for
what the two curves show.

## Crop

- `crop: auto` (default) shows the bounding box of the three services' own
  windows, so each service's crop setting still shapes the combined view. In
  the editor the option is called **Service crops**.
- `crop: full` shows the whole union grid of all three services.

`labels: auto` takes the azimuth label setting of the first service; the editor
calls it **Same as first service**.

## Requirements

The card derives one view grid from the three stored grids. It needs:

- the same cell size in all three services;
- bounds on the same cell lattice: the difference between their azimuth and
  elevation starts must be a multiple of the cell size;
- the same stored installation location, within `max(0.01°, cell size / 100)`
  degrees between every pair of services. A difference of that size moves only
  about one percent of the samples into a neighbouring cell.

The bounds themselves may differ. A charge service limited to −10° elevation
and a discharge service reaching −90° are combined into a grid covering both;
cells outside one service's bounds simply have no measurements for that
channel. A mismatch in cell size, lattice or location is reported in the card
instead of drawing a shifted picture; the card retries in the background, so a
corrected service appears without reloading the dashboard. For a location
mismatch, set the same location on all three services under Reconfigure →
Location. The signed-in user needs read permission for the status and image
entity of all three services.

### Aligning the grids

The simplest rule is: give all three services the same cell size and make
their lower bounds multiples of the cell size, leaving the upper bounds alone.
For a charge service with 3° cells from 40° to 320° azimuth, set the azimuth
start to 39° and keep 320°; the grid starts one degree earlier and still covers
every azimuth it accepted before. A lower elevation start is rounded down the
same way, for example −10° to −12° with 3° cells; the upper bound stays at 90°.
A full-circle grid with an unaligned anchor moves both bounds together instead,
for example 40° to 40° becomes 39° to 39°, so it stays a full circle.

The card computes this suggestion from the three status sensors when a grid
mismatch occurs and names the values to change. Reconfiguring a service regrids
its stored measurements onto the new grid by cell centre: a target cell keeps
the largest maximum of the old cells mapped to it and sums their counts. A
coarser cell size therefore merges old cells into fewer, less detailed cells;
the smaller maxima of merged cells are no longer kept separately. A finer grid
maps each old cell into one new cell without inventing detail. Cells whose
centre falls outside the new bounds are dropped; lowering a lower bound expands
the grid and therefore drops no cells.

## Limits

The card is built for exactly three channels. The [duo card](duo-card.md)
mixes the colours of its two channels additively; three or more colours mixed
additively cannot be told apart reliably, and their legend would need more than
two dimensions. The trio card therefore shows only the dominant channel per
cell. Surfaces that show an image entity instead of a Lovelace card keep showing
the single-service images. For two services use the duo card; for more than
three services use the single-service cards.
