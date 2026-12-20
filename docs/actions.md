# Actions

Five actions cover automations and scripts. All of them require an
administrator; a non-admin call is refused with `Unauthorized`. The service's
settings menu runs the same operations, and Home Assistant shows *Settings* to
administrators only, so the UI cannot bypass the gate.

Paths are resolved inside the Home Assistant config directory: relative paths
are joined to it, absolute paths must stay inside it, and a directory is refused.
The two import actions take `reset_first`, and both validate before they reset:
a refused start never clears anything. A failure *after* a reset (recorder error
mid-import, cancellation) does leave an empty heatmap — the import is the only
source you asked for, so import again or restore from a CSV export.

## `spot_of_shade.import_history`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |
| `start` | yes | – | Date, datetime, or ISO 8601 string; a date means 00:00 in the instance time zone, a timestamp without a zone is UTC; starts older than 10 years are clamped, a start after now is rejected |
| `include_lts` | no | `true` | boolean |
| `spread_hours` | no | `true` | boolean |
| `fill_only` | no | `true` | boolean |
| `reset_first` | no | `false` | boolean |

```yaml
# re-read the recorder history since a date
action: spot_of_shade.import_history
data:
  entry_id: 01JABCDEF...
  start: "2026-01-01"
  include_lts: true
```

## `spot_of_shade.import_csv`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |
| `path` | yes | – | Path inside the config directory, not a directory; the file must exist and contain at least one usable row |
| `spread_gaps` | no | `false` | boolean |
| `fill_only` | no | `true` | boolean |
| `reset_first` | no | `false` | boolean |

```yaml
# merge a CSV file (path relative to the config directory)
action: spot_of_shade.import_csv
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/imports/pv-2026.csv
```

## `spot_of_shade.export_csv`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |
| `path` | no | generated `…/spot_of_shade/exports/<service-name>-<timestamp>-<id>-<random>.csv` | Path inside the config directory, not a directory; an existing file is replaced |

```yaml
# write the current heatmap as CSV; without `path` the file gets a timestamped
# name, with it that file is replaced
action: spot_of_shade.export_csv
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/exports/latest.csv
```

## `spot_of_shade.export_horizon`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |
| `path` | no | `…/spot_of_shade/exports/<name>-horizon.txt` | Path inside the config directory, not a directory; replaced in place |
| `compare` | no | none | Path inside the config directory to a horizon file with overlapping azimuths |
| `band_share` | no | `25` | float, `0.5`–`50` (%) |
| `peak_floor` | no | `10` | float, `0`–`30` (%) |

```yaml
# estimate the production-onset curve from the measurements and write it as
# "azimuth<TAB>elevation" per 5 degrees. `path` is where a forecast reads it,
# `compare` an existing horizon file in that same shape, `band_share` the band
# share and `peak_floor` the peak floor
action: spot_of_shade.export_horizon
data:
  entry_id: 01JABCDEF...
  path: spot_of_shade/exports/horizon-example.txt
  compare: custom_components/open_meteo_solar_forecast/horizon.txt
  # band_share: 25 (the default) follows direct sunlight; 3 is the onset curve
```

## `spot_of_shade.reset`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |
| `confirm` | yes, must be `true` | `false` | boolean; omitted or `false` fails with `confirm_required` |

```yaml
# delete every measurement
action: spot_of_shade.reset
data:
  entry_id: 01JABCDEF...
  confirm: true
```

## Return values

`export_csv` and `export_horizon` support response values; the import actions
and `reset` do not (Home Assistant rejects a `response_variable` for them).
Inside a script or automation, `response_variable` is Home Assistant's standard
way to store an action's response under a name for later steps. It has no effect
outside that context and can be omitted when the result is not needed.

```yaml
action: spot_of_shade.export_csv
data:
  entry_id: 01JABCDEF...
response_variable: result

# a later step in the same script or automation:
action: notify.persistent_notification
data:
  message: "Exported to {{ result.path }}: {{ result.url }}"
```

- `export_csv` returns `path` and `url`.
- `export_horizon` returns `path`, `url`, `replaced`, `measured_buckets`,
  `empty_buckets`, `thin_buckets`, `notched_buckets`, and `notched_azimuths`;
  with `compare` it also returns `compared_buckets` and `deviations`.
- `url` is a download link valid for ten minutes.

The meaning of the curve, its thresholds, and the file format are in
[Horizon export](horizon.md).
