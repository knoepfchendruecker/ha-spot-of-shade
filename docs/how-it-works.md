# How the picture works

This guide explains where measurements are placed, which values are kept, how
sun positions are computed, and why the picture looks the way it does.

## How a value is placed

* Changed values are sampled at most once per minute. Each accepted sample is
  recorded at the sun position of that moment and raises the counter of its
  cell.
* Azimuth and elevation select the cell for that sun position; azimuth `360°` is
  `0°`. Only positions inside the configured bounds are accepted.
* A cell stores the **maximum** of all measurements that landed in it, plus the
  number of measurements (shown on the status sensor).
* In the image entity, brightness is relative to the largest maximum in the
  image: the brightest cell is white, everything else is scaled linearly. A
  measured `0 W` cell is drawn with grey value 1 on a 0–255 scale; a
  never-measured cell is pure black (grey value 0). The difference is kept in
  the stored data and shown in the card tooltip, but at these grey values it is
  practically invisible in the PNG. Cards use their own `brightness` setting
  and default to linear; see [The card](card.md).
* A **negative** value is stored as a measured `0 W` cell, so a sensor that
  reports both directions in one signed number shows only the positive one.
* Nothing decays. A single outlier keeps its cell bright until you reset the data
  or import a corrected CSV with *Delete existing data first*; see
  [Notes and limits](notes-and-limits.md).

Each cell is one logical pixel of the heatmap: one patch of sky. Rendering can
scale a cell to several screen pixels.

Sensors report power in `W` or `kW`; a sensor without a unit counts as watts.
Template helpers for PV inputs that report voltage and current, and for a
battery that reports charge and discharge in one signed value, are described
under [Sensor helpers](helpers.md).

## Sun position

Azimuth and elevation are computed for the installation location stored with the
service at the moment of each measurement. The setup form is prefilled with
Home Assistant's coordinates; a later move of the home location does not change
that stored location. Only latitude and longitude enter the calculation.

## How latitude shapes the picture

The sun's path follows the stored installation location. Latitude sets how high
the sun climbs and which part of the azimuth circle it crosses over the year, so
the same sensor produces differently shaped heatmaps. The three pictures below
are synthetic: every cell the sun reaches above the horizon between the June and
December solstices is filled with a value proportional to the sine of its
elevation, on the same full-azimuth 3° grid, shown from −9° to 90° elevation.
Brightness follows the same linear scale as the image entity, with each
picture's brightest cell as white. They show the geometry, not measurements from
a real installation.

![Synthetic yearly sun band for Iceland at 64 degrees north: a wide arch over the south](images/sun-band-iceland.png)

*Iceland (64° N): the sun climbs less high than at the other latitudes; the band
is a single wide arch over the south, from near the horizon in winter to about
49° in summer.*

![Synthetic yearly sun band for Central Europe at 49 degrees north: a single arch over the south](images/sun-band-central-europe.png)

*Central Europe (49° N): a single arch over the south; summer reaches about 64°,
while the winter noon sun stays low.*

![Synthetic yearly sun band at the equator: a broad bright cap near the top with dark north and south wedges](images/sun-band-equator.png)

*Equator (0°): the sun crosses overhead during the year; the paths lie on both
sides of the zenith, so the band fills a broad cap at the top with dark wedges
to the north and south.*

## Example: forecast, PV input and battery output

The three cards below come from one installation: a two-panel balcony solar
system (BKW in the card titles). They show what a forecast expects, what the
panels actually deliver, and what the inverter supplies after the battery. The
patterns belong to this site, not to every installation.

On all three cards the dashed line is the horizon, the thin curves are the June
and December solstice paths, and the open ring marks the sun. They show the
share of the reference directly.

![The Solar Forecast card: expected production by sun position](images/card-solar-forecast.png)

*Expected production by sun position from a solar forecast service for the
installation, on a 3° grid.*

![The BKW PV Input card: measured production shaped by shading](images/card-bkw-pv-input.png)

*Measured PV input before the battery on a 1° grid: stored maxima over time,
not the output of one day.*

![The BKW Inverter Output card in the viridis palette](images/card-bkw-inverter-output.png)

*Inverter output after the battery, in the viridis palette, on a 3° grid.*

### Reading the cards together

The forecast card shows what the forecast expects rather than what the panels
produced. The PV input card shows what the panels actually deliver before the
battery: compared with the forecast, the bright band is shifted and narrowed.
The inverter output card shows what reaches the household after storage. Read it
together with the PV input card: both show the same site and the same shading,
but the battery sits between them.

In summer the inverter output follows the upper, June solstice edge once the
battery is full at azimuth 200 to 220°. From about 220 to 240° the south-west
shading visible in the PV input card takes over. The battery stays full, but the
panels receive only diffuse light and the inverter lowers its output noticeably.
Around 250 to 270° the battery switches to discharging and supplies the inverter
with as much power as the household is using, up to 800 W.

That discharge curve lies below the horizon, at night. In summer it follows the
night towards midnight; in winter the shorter charge and the early sunset leave
only a few hours. The stored maxima in the pictures therefore include both the
summer band and the night-time discharge.

### The site behind the patterns

The installation sits at latitude 49°, with its two panels facing south-west and
tilted about 30°. Obstacles around the panels differ by azimuth:

* below about 150°, to the east: a house wall, then several trees; they block the
  low morning sun.
* about 160 to 170°: mostly open sky, so measurements reach close to the horizon
  there.
* around 180°: a deciduous tree, with a building a little to its right; the
  crown gives a soft boundary, the building a sharp edge.
* from about 230°: deciduous trees, with the sun setting behind the building and
  the trees; a soft shadow that changes with the seasons.

The broadleaf trees lose their leaves in autumn. More sunlight can then
theoretically reach the panels, but the sun is lower at the same time. The
crowns therefore do not form a fixed edge: their shadow differs through the year
and appears as a soft, seasonally changing area in the stored maxima.

## Image settings

The image settings in the service's options only change how the picture is drawn,
never what is stored.

* *Azimuth labels*: **No labels (ticks only)** (`none`), **Degrees (90°)**
  (`degrees`, language-neutral), or **Compass letters** (`bearings` — German
  uses `O` for east, every other language the English letters).
* *Crop*: **Automatic** (`auto`) follows the measurements; with too little data
  it falls back to the sun's arc for a PV sensor and keeps the full azimuth
  otherwise. **Sun path (day only)** (`sun`) uses that arc alone; **Off (whole
  grid)** (`off`) shows the whole grid; **Manual** (`manual`) uses the four
  fields.
* *Crop from/to azimuth* and *from/to elevation*: the frame for **Manual**
  (`manual`). The whole circle is a minimum of 0 with a maximum of 360; clearing
  a field keeps the stored value. A frame crossing the grid's seam (north on a
  0–360° grid, south on one starting at 180°) is not cropped in azimuth; the
  elevation is still cropped. Enlarging the frame brings back cells it had
  trimmed away.

The crop changes only the picture; the grid, the stored cells and the CSV export
stay whole. A balcony solar installation, for example, does not have an
unobstructed view of the sun all around: its panels see the sun over only part
of the sky. In this installation the panels face south-west, a wall on the
eastern side blocks direct morning sunlight, and a row of trees shades the
western side. That range is roughly what a person sees from the balcony. A
**Manual** crop from 130° to 250° azimuth and 0° to 68° elevation focuses on it:

![The grey-scale image entity of the PV input cropped from 130° to 250° azimuth](images/image-entity-bkw-pv-input-crop.png)

*The PV input on a 1° grid with a manual crop of 130° to 250° azimuth.*

The same crop reaches the card with `crop: auto`, which follows the service's
window; `crop: full` shows the whole grid again.

![The interactive card of the PV input following the manual crop from 130° to 250° azimuth](images/card-bkw-pv-input-crop.png)

*The card with `crop: auto`, following the service's manual crop; the grid
stays 1°.*
