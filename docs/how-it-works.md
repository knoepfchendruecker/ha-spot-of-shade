# How the picture works

This guide explains where measurements are placed, how sensor values are
prepared, how sun positions are computed, and why the picture looks the way it
does.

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

## Example: forecast, PV input and battery output

The three cards below come from one installation: a two-panel balcony solar
system (BKW in the card titles) at latitude 49°, with the panels facing
south-west and tilted about 30°. They show what a forecast expects, what the
panels actually deliver, and what the inverter supplies after the battery. The
patterns belong to this site, not to every installation.

The obstacles around the panels differ by azimuth:

| Azimuth | Obstruction | Effect on the picture |
| --- | --- | --- |
| below about 150°, to the east | a house wall, then several trees | blocks the low morning sun |
| about 160 to 170° | mostly open sky | measurements reach close to the horizon |
| around 180° | a deciduous tree, with a building a little to its right | the crown gives a soft boundary, the building a sharp edge |
| from about 230° | deciduous trees; the sun sets behind the building and the trees | a soft shadow that changes with the seasons |

The broadleaf trees lose their leaves in autumn. More sunlight can then
theoretically reach the panels, but the sun is lower at the same time. The
crowns therefore do not form a fixed edge: their shadow differs through the
year and appears as a soft, seasonally changing area in the stored maxima.

### What a forecast expects

![The Solar Forecast card: expected production by sun position](images/card-solar-forecast.png)

*A solar forecast service for the installation: an estimate of expected
production by sun position. The orange dot is the sun at capture time, low on
the December solstice path.*

The forecast picture shows expected production rather than measurements.
Comparing it with the measured PV input shows where the real site differs:
shading shifts and narrows the bright part of the measured picture.

### What the panels deliver

![The BKW PV Input card: measured production shaped by shading](images/card-bkw-pv-input.png)

*The measured PV input: stored maxima over time, not the output of one day. The
orange dot marks the sun near the lower December solstice path at capture time;
the summer band remains stored.*

The measured picture shows actual production before the battery. The opening
towards 160 to 170° explains why measurements reach so far down towards the
horizon there. Elsewhere the obstacles shape the bright area: the wall and
trees on the eastern side, the soft crowns around 180° and from about 230°, and
the building's sharp edge. The bright band is shifted and cut short compared
with the forecast, and the generated power goes into storage.

### What the inverter supplies after the battery

![The BKW Inverter Output card in the viridis palette with compass bearings](images/card-bkw-inverter-output.png)

*The inverter's AC output for the same installation, in the viridis palette and
with compass bearings. The dot on the sky is the sun at capture time; the dashed
line is the horizon.*

This card shows what the inverter releases after the battery. In summer, once
the battery is full at azimuth 200 to 220°, the output reaches the upper, June
solstice edge. From about 220 to 240° the south-west shading takes over. The
battery stays full, but the inverter receives only diffuse light and lowers its
output noticeably. Around 250 to 270° the battery switches to discharging and
supplies the inverter with as much power as the household is using, up to
800 W.

That discharge curve lies below the horizon, at night. In summer it follows
the night towards midnight; in winter the shorter charge and the early sunset
leave only a few hours. The screenshots were taken at the December solstice, so
the sun sits near the lower solstice path, but the stored maxima in the pictures
still include the summer band and the night-time discharge.

## Power from voltage and current

If a PV input reports only voltage and current, multiply the matching pair from
that input. Do not pair values from different inputs or use values from the full
array. The result is DC input power, not the inverter's AC output. When several
strings share one input, their values are already combined; only inputs the
inverter reports separately stay separate.

For the sharpest picture, give each PV input its own helper and its own service.
A sensor that sums the array still works, but unshaded strings dilute every
reading and flatten partial shading. Do not sum the helpers into one sensor for
the heatmap. Use each helper as the source of its own service. Each service
keeps its own image and white point; set its upper limit to the power that one
input can deliver, not the whole array.

Create a *Template → Sensor* helper under *Settings → Devices & services →
Helpers*, with the unit `W`, the device class `power` and the state class
`measurement`. Replace the two source entities and the name. The state template
holds the last value for 60 seconds. `now()` makes Home Assistant re-evaluate it
at each minute boundary, even when neither source changes. Keep
`{% set _ = now() %}` as the first line: the condition below can short-circuit
before reaching another call to `now()`, so this line is what registers the clock
dependency.

```jinja
{% set _ = now() %}
{% set voltage = states('sensor.pv_input_1_voltage') | float(0) %}
{% set current = states('sensor.pv_input_1_current') | float(0) %}
{% if this is defined
      and this.last_updated is defined
      and this.state not in ['unknown', 'unavailable']
      and (now() - this.last_updated).total_seconds() < 60 %}
  {{ this.state }}
{% else %}
  {{ (voltage * current) | round(1) }}
{% endif %}
```

Under *Additional options*, set the availability template so a missing, unknown
or unavailable source does not become `0 W`:

```jinja
{{ has_value('sensor.pv_input_1_voltage')
   and has_value('sensor.pv_input_1_current') }}
```

The 60-second check is also the rate limit. The template runs whenever voltage
or current changes, but inside a minute it returns the value already held, so
those evaluations do not become new states. Without that check, each change
would become a new state: when the voltage and current sensors of one device
each deliver a value every 10 seconds, together they would produce up to twelve
new states per minute and up to twelve rows in the recorder database. The helper
does not change from one numeric value to another more than once per minute.
Becoming unavailable or available again changes the state immediately and is
not held back. The limit applies to the helper's recorder history, not to that
of its two source sensors; exclude those separately if their history is not
needed elsewhere. Spot of Shade samples at most once per minute anyway, so this
fits its cadence.

## Sun position

Azimuth and elevation are computed with `astral` at the moment of each
measurement, for Home Assistant's coordinates (or the location you configured).
That is the same calculation the `sun` integration uses, but without its
2–4 minute refresh interval — which would be too coarse for one-degree cells.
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
