# Notes and limits

* *Reset data* empties the heatmap and restarts the counters; without an import a
  complete picture takes a year to grow back, and the recorder and long-term
  statistics can refill it.
* Only one import runs per service at a time, and *Reset data* is refused while
  an import is in progress.
* A measured 0 W is a real value with a counter, but it does not build the
  measured area behind **Automatic** crop (`crop: auto`): a map containing only
  0 W measurements (or no positive usable cells) has no usable extent and stays
  on the full grid.
* The maximum per cell is monotone by design — compare `1°` and `3°` images or
  two services rather than expecting a time series. Changing the **Upper limit**
  (`max_power`) only affects new or imported readings; maxima already stored stay
  until reset or a re-import. To remove one extreme outlier, export the CSV, delete the affected
  row (or correct its `watt` value), and import the edited file with *Delete
  existing data first*. The import reads `azimuth,elevation,watt` and ignores
  the exported `count` column, so the remaining cells keep their maxima and
  positions but start again with a count of 1.
* A cell can hold at most 4 294 967 294 W, about 4.29 GW. That is enough for a
  DeLorean time machine (1.21 GW) or a nuclear reactor, but not quite enough
  for a utility-scale solar park such as Talatan. Values above the storage
  limit are discarded on arrival. Power is rounded to whole watts, with halves
  away from zero.
* Cloud integrations report with a delay of minutes. The value is placed where
  the sun stood when the update arrived — a little further along its path, i.e.
  later in the day. In the afternoon that shifts the band westward; in the morning
  it moves toward the meridian (south on the northern hemisphere, north on the
  southern). Nothing compensates for it.
* A sensor that publishes only every five minutes cannot fill one-degree cells
  near the horizon, where the azimuth changes fast. The cadence analysis in the
  resolution step gives a recommendation to reduce such issues.
* The scaling factor only changes the rendered PNG, never the stored grid. It
  keeps the image sharp when the card is wider than the native pixel count;
  1× is fine for a small tile.
* Recorder retention applies to the raw part of an import. Raising
  `purge_keep_days` does not bring back values that were already purged, and a raw
  state history grown to a year is expensive to keep and expensive to shrink
  again. For a year of history, import the long-term statistics (accuracy drops
  to one value per hour) or a CSV from a time series database, if you have one.
  Otherwise: have patience and wait a year for the image to fill.
* A grid change does not resample the data. Every occupied cell moves by its
  centre into exactly one cell of the new grid: a **finer** grid leaves the
  neighbours empty, so the band turns dotted or checkered until new measurements
  fill it — nothing is lost. Re-importing the long-term statistics with **Spread
  hourly values along the sun path** refills it at once; **Fill empty cells
  only** (`fill_only`) keeps the measured cells protected. A **coarser** grid
  merges cells and keeps the maximum of each, which loses detail by design. Cells
  outside changed bounds are dropped.
* A device that reports `unknown` or `unavailable` while it sleeps (a battery
  inverter at night, for example) makes the status sensor say
  `sensor_unavailable` until the first value comes back. That is not a fault;
  the repair issue only appears after the configured silence has passed (three
  days by default), and it is a warning: a source that is quiet by nature can be
  allowed a week or two, or no warning at all.

