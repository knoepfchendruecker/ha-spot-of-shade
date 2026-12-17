# Actions

All actions that change data or write a file — `import_history`, `import_csv`,
`export_csv`, `export_horizon`, and `reset` — require an administrator; a non-admin
call is refused with `Unauthorized`. The service's settings menu runs the same
operations and Home Assistant shows *Settings* to administrators only, so the UI
cannot bypass the gate. Both import actions take `reset_first`, and
both validate before they reset: a refused start never clears anything. A failure
*after* a reset (recorder error mid-import, cancellation) does leave an empty
heatmap — the import is the only source you asked for, so import again or restore
from a CSV export.

```yaml
# re-read the recorder history since a date
action: spot_of_shade.import_history
data:
  entry_id: 01JABCDEF...
  start: "2026-01-01"
  include_lts: true

# merge a CSV file (path relative to the config directory)
action: spot_of_shade.import_csv
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/imports/pv-2026.csv

# write the current heatmap as CSV, returns {"path": ..., "url": ...}
# (the url is absolute and carries a token valid for ten minutes).
# Without `path` the file gets a timestamped name; with it, that file is replaced
action: spot_of_shade.export_csv
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/exports/latest.csv
response_variable: result

# estimate the production-onset curve from the measurements and write it as
# "azimuth<TAB>elevation" per 5 degrees; returns {"path": ..., "url": ...} with a
# ten-minute download link like the CSV export. `path` is where a forecast reads
# it, `compare` an existing horizon file in that same shape, `share` the band
# share and `peak` the peak floor
action: spot_of_shade.export_horizon
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/exports/horizon-example.txt
  compare: custom_components/open_meteo_solar_forecast/horizon.txt
  # share: 25 (the default) follows direct sunlight; 3 is the onset curve
response_variable: result

# delete every measurement (needs confirm)
action: spot_of_shade.reset
data:
  entry_id: 01JABCDEF...
  confirm: true
```

The meaning of the curve, its thresholds, and the file format are in
[Horizon export](horizon.md).
