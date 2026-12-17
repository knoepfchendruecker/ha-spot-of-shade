# How the picture works

Where a measurement is placed, how the sun position is computed, and why
the picture looks the way it does.

## How a value is placed

* Each new value of the sensor is recorded at the sun position of that moment,
  at most once per minute — faster values would land in the same cell and only
  inflate its counter.
* Azimuth and elevation are rounded to whole degrees and then binned; azimuth
  `360°` is `0°`. Only positions inside the configured bounds are accepted.
* A cell stores the **maximum** of all measurements that landed in it, plus the
  number of measurements (shown on the status sensor). Power in watts is
  rounded to whole watts, with halves away from zero.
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

Sensors report power in `W` or `kW`; a sensor without a unit is treated as
watts. Other units and long spellings such as `kilowatt` are not accepted. A
battery that reports charge and discharge in one signed value (charge
positive, discharge negative) needs a template sensor in front of the service. A
helper of type *Template → Sensor* with the unit `W`, the device class `power`
and the state class `measurement` gives one direction as a positive number.
Create one helper per direction you want to map, and one service per helper; this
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
service has no elevation field.

## Image settings

The image settings in the service's options only change how the picture is drawn,
never what is stored.

* *Azimuth ticks*: `none`, `degrees` (language-neutral), or `bearings` (compass
  letters — German uses `O` for east, every other language the English letters).
* *Crop*: `auto` follows the measurements; with too little data it falls back to
  the sun's arc for a PV sensor and keeps the full azimuth otherwise; `sun` uses
  that arc alone; `off` shows the whole grid; `manual` uses the four fields.
* *Crop from/to azimuth* and *from/to elevation*: the frame for `manual`. The
  whole circle is a minimum of 0 with a maximum of 360; clearing a field keeps
  the stored value. A frame that would cross the grid's seam — north on a 0–360
  grid, south on one that starts at 180 — is not cropped in azimuth; its elevation
  is still cropped. Enlarging the frame brings back cells it had trimmed away.
