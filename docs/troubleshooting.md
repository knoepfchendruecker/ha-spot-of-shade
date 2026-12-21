# Troubleshooting

* **The status sensor says `sensor_unavailable`.** The source sensor is
  `unknown` or `unavailable` right now — normal for a battery inverter at night
  or a cloud integration between polls. Recording resumes with the first usable
  value; nothing is lost, the status keeps the last one.
* **A warning says the power sensor is above its limit.** The source reported a
  live value above the **Upper limit** (`max_power`); values above the limit are
  discarded. The one
  persistent warning per service stays until no further over-limit value has
  been reported for 24 hours, and a dismissed warning is not recreated during
  the same episode. Check whether the limit is set too low or the sensor is
  faulty; stored maxima already in the heatmap are not removed by changing the
  limit (see [Notes and limits](notes-and-limits.md)).
* **The status sensor says `sensor_missing`.** The entity no longer exists: it
  was renamed, deleted, or its integration was removed. Pick the new entity under
  *Reconfigure*, or the service stays silent.
* **The status sensor says `empty` — *Waiting for first data*.** The source sensor
  is available, but Spot of Shade records only values it sees *change*: the sample's time
  is the state's own `last_changed`, so the value that is already sitting in the
  entity never becomes a measurement, and neither does a poll that repeats the same
  number (a plateau). After a reset, or with a sensor that rarely changes, the map
  therefore stays empty until its first real value — possibly longer than the
  sensor's own update interval.
* **An import changed nothing visible.** The per-cell maximum never decreases,
  so an import only shows up when it finds a value larger than the one already in
  a cell. `stats.samples` on the status sensor grows even when the image does
  not — that is not a failed import.
* **The picture is not cropped to the data.** **Automatic** crop (`crop: auto`)
  follows the usable positive measurements; with too few it falls back to the
  sun's arc for a PV sensor and keeps the full azimuth otherwise. A map with only
  0 W measurements has no usable measured area and stays on the full grid. With
  **Manual** (`manual`), 0 to 360 is the whole circle. A frame that would cross
  the grid's seam is not cropped in azimuth and keeps its full width; the
  elevation is still cropped.
* **The picture stays black.** The status sensor tells why: `empty` (waiting for
  its first value, above), `sensor_missing`, `sensor_unavailable` (above), or a
  sensor whose values were all rejected — check the unit (W, kW or no unit = watts), the upper limit and the
  grid bounds under *Reconfigure*.
* **An action is refused.** Everything that changes data or exposes the heatmap
  (`import_history`, `export_csv`, `export_horizon`) is admin-only; a non-admin
  call fails with `Unauthorized`.
* **First step for anything else:** download the diagnostics (see [Data](data.md)).
  It names the configuration, the grid counters, the last import, the crop mode
  and the location the sun path was computed for, so most questions are answered
  there without a log search.

