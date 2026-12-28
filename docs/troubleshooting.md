# Troubleshooting

Download the diagnostics first for anything not listed here: it names the
configuration, the grid counters, the last import, the crop mode and the
location the sun path was computed for. See [Data](data.md).

## Status and warnings

* **The status sensor says `sensor_unavailable`.** The source sensor is
  `unknown` or `unavailable` right now — normal for a battery inverter at night
  or a cloud integration between polls. Existing heatmap data is preserved, and
  recording resumes with the first usable value.
* **A warning says the power sensor is above its limit.** The source reported a
  live value above the **Upper limit** (`max_power`); values above the limit are
  discarded. Only one persistent warning per service stays until no further
  over-limit value has been reported for 24 hours, and a dismissed warning is not
  recreated during the same episode. Check whether the limit is set too low or
  the sensor is faulty; stored maxima already in the heatmap are not removed by
  changing the limit (see [Notes and limits](notes-and-limits.md)).
* **The status sensor says `sensor_missing`.** The entity no longer exists: it
  was renamed, deleted, or its integration was removed. Pick the new entity under
  *Reconfigure*, or the service stays silent.
* **The status sensor says `empty` — *Waiting for first data*.** The source
  sensor is available, but Spot of Shade records only values it sees *change*. A
  sample takes the state's own `last_changed` as its time. The value already
  sitting in the entity never becomes a measurement, and a poll that repeats the
  same number (a plateau) does not either. After a reset, or with a sensor that
  rarely changes, the map stays empty until its first real value, possibly longer
  than the sensor's update interval.
* **A repair issue reports a missing sensor, no reports or an unsupported unit.**
  The repair issue names the sensor and what is wrong; fix the sensor or its unit
  and the issue clears on its own. An inactivity warning appears only after the
  configured silence has passed and is a warning, not a fault.
* **An action is refused.** Everything that changes data or exposes the heatmap
  (`import_history`, `export_csv`, `export_horizon`) is admin-only; a non-admin
  call fails with `Unauthorized`.

## Imports

* **An import changed nothing visible, or the picture still looks coarse.** The
  per-cell maximum never decreases, so an import only shows up when it finds a
  value larger than the one already in a cell. `stats.samples` on the status
  sensor grows even when the image does not, which is not a failed import. A
  finer grid does not resample old cells, and **Fill empty cells only** protects
  cells that already held data. Re-import with that switch off only when you
  accept that estimates may raise existing cell maxima; **Delete existing data
  first** clears the whole heatmap before importing, so use it only if the
  import can rebuild the picture you want; see [Importing history](import.md).

## Reading the picture

* **The picture is not cropped to the data.** **Automatic** crop (`crop: auto`)
  follows the usable positive measurements; with too few it falls back to the
  sun's arc for a PV sensor and keeps the full azimuth otherwise. A map with only
  0 W measurements has no usable measured area and stays on the full grid. With
  **Manual** (`manual`), 0° to 360° is the whole circle. A frame that would cross
  the grid's seam is not cropped in azimuth and keeps its full width; the
  elevation is still cropped.
* **The picture stays black.** The status sensor tells why: `empty` (waiting for
  first data, see above), `sensor_missing`, `sensor_unavailable`, or a sensor
  whose values were all rejected — check the unit (W, kW or no unit = watts), the
  upper limit and the grid bounds under *Reconfigure*.
* **The heatmap is much coarser than the chosen grid width suggests.** The grid
  width is only the resolution the map could show. Recorder states cover at most
  `purge_keep_days` (default 10 days), and long-term statistics carry one value
  per hour; a slow sensor such as a solar forecast with one value per hour
  provides at most one measurement per update interval. Choose the grid width the
  **Resolution** step shows for that cadence, or import more accurate history;
  see [Importing history](import.md).
* **The heatmap shows many dark or bright dots.** A grid finer than the sensor's
  cadence leaves empty cells between measurements. There are two ways to handle
  it.

  **Spread imported history.** During the import, **Spread hourly values along
  the sun path** (`spread_hours`) for long-term statistics, or **Fill gaps
  between samples** (`spread_gaps`) for a CSV file with timestamps. These fill
  empty cells with plausible values along the sun's path; the filled cells are
  estimates, not measurements. Think of it as blurring the picture and then
  laying the real measurements over it as a transparent sheet: visually smoother,
  but not a strict measurement. Make sure **Fill empty cells only** (`fill_only`) is on;
  otherwise the import may raise existing cell maxima with estimates and hide
  finer detail. See [Import switches](import.md#import-switches).

  **Use a coarser grid width.** This is the second option, and it suits a sensor
  whose update interval does not match the configured grid. The **Resolution**
  step in *Reconfigure* shows a recommended grid width for that cadence. A
  coarser grid merges neighbouring cells and keeps their maximum, which loses
  detail and makes the picture more blocky. If you later switch back to a finer
  grid, the merged cells leave gaps: there are no finer measurements to fill
  them, so new data has to accumulate again. Keep the finer grid if you want to
  preserve that detail.
* **There is a large blank area between the solstice paths in the card.** The
  card background shows through where no cell was measured. If the recorder and
  long-term statistics do not reach back far enough, import a CSV from another
  source, such as an InfluxDB export; see [Import a CSV](import.md#import-a-csv).
* **The heatmap has a very different shape than expected.** The sun's path
  follows the stored installation location, not the current home location. Near
  the poles the path is flat or missing for months; near the equator it forms a
  broad bright cap near the top with dark areas toward north and south, not one
  single arc. Check the latitude and longitude under *Reconfigure → Location*
  first; see [Location](../README.md#location) and
  [How latitude shapes the picture](how-it-works.md#how-latitude-shapes-the-picture).
* **There are dark cells below the horizon.** Hover or tap a cell to see whether
  it holds a measurement; an unmeasured cell shows the card background. Where one
  exists, a measured `0 W` is a real value and stays in the grid, and it does not
  have to mean the panels produced power. If you do not expect measurements below
  the horizon, open *Reconfigure → Measurement range* and lower **Elevation down
  to**; measurements outside the range are discarded. To hide such cells without
  changing the grid, crop the displayed window under **Settings → Adjust image**
  instead. The crop is presentation only; already stored cells stay until a reset
  or re-import.
* **There is a noisy pattern just below or above the horizon.** Shortly before
  the calculated sunrise, diffuse light already reaches the panels. It can be
  enough for the inverter to start producing a very small amount of power. That
  power is real and can reduce household consumption a little, but it is tiny and
  varies from day to day, so it looks noisy at low elevation. The computed
  horizon uses the sun's centre and does not model local terrain exactly.
* **The whole picture is very dark, but one spot is very bright.** This usually
  means the sensor reported an implausibly high value at that sun position.
  Hover or tap the bright cell in the card to read its coordinates and stored
  maximum. If the value is far above what your installation can deliver, open
  *Reconfigure → Measurement range* and set a sensible **Upper limit**
  (`max_power`) so future readings are rejected.

  To repair the existing cell, export the CSV, remove or correct the row at that
  azimuth and elevation, and import the edited file with **Delete existing data
  first** (`reset_first`). The export carries positions and maxima, not
  timestamps, and the import ignores the exported `count` column. Other cells
  keep their maxima but start again with a count of 1. See [Notes and
  limits](notes-and-limits.md).
