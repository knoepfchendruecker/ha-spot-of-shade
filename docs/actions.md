# Actions

Three actions cover automations and scripts. All of them require an
administrator; a non-admin call is refused with `Unauthorized`. The service's
settings menu runs the interactive operations: import history, upload a CSV,
download the heatmap or horizon, and reset the data. Home Assistant shows
*Settings* to administrators only, so the UI cannot bypass the gate.

Every action below takes the service's `entry_id`; see
[Finding the service entry ID](#finding-the-service-entry-id).

Exports never write a file. They return a download link valid for ten minutes.
Storing that file is the caller's job, for example with Home Assistant's
[Downloader](https://www.home-assistant.io/integrations/downloader/) integration
or any other HTTP client. Downloader is a separate integration and is not
installed or configured by Spot of Shade: add it under *Settings → Devices &
services → Add integration → Downloader* and point it at an existing writable
directory before using the example below. The integration itself reads no local
files except a CSV uploaded through the UI, which is copied to a temporary file
for the duration of the import and removed afterwards.

Imports take `reset_first` and validate before they reset: a refused start never
clears anything. A failure *after* a reset (recorder error mid-import,
cancellation) does leave an empty heatmap — the import is the only source you
asked for, so import again or restore from a CSV export.

## Finding the service entry ID

The actions identify the selected service by its configuration entry ID; it is
not an entity ID. There are two ways to obtain it:

1. Open *Settings → Devices & services → Spot of Shade*. On the service's
   entry, open the three-dot menu and choose **Copy entry ID**.
2. Open *Settings → Tools → Actions*, select the Spot of Shade action, choose
   the service and fill in the fields in **UI mode**. Switch to **YAML mode**:
   the generated YAML contains the action name, the selected `entry_id` and
   the other values, ready to copy into a script or automation.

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

To import a CSV file, open the service's settings and choose **Import CSV**.
The upload is merged by maximum; the dialog offers gap filling, fill-empty and
delete-first behaviour.

## `spot_of_shade.export_csv`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |

```yaml
# get a ten-minute download link for the current heatmap as CSV
action: spot_of_shade.export_csv
data:
  entry_id: 01JABCDEF...
response_variable: csv_export
```

## `spot_of_shade.export_horizon`

| Parameter | Required | Default | Values / range |
| --- | --- | --- | --- |
| `entry_id` | yes | – | ID of a loaded Spot of Shade service |
| `band_share` | no | `25` | float, `0.5`–`50` (%) |
| `peak_floor` | no | `10` | float, `0`–`30` (%) |

`band_share` and `peak_floor` use the same meaning as the sliders in the
settings menu. Higher values make the horizon stricter; the defaults follow
direct sunlight. The result is a tab-separated file with one
`azimuth<TAB>elevation` line per 5 degrees.

```yaml
# get a ten-minute download link for the production-onset curve
action: spot_of_shade.export_horizon
data:
  entry_id: 01JABCDEF...
  # band_share: 25 (the default) follows direct sunlight; 3 is the onset curve
response_variable: horizon_export
```

## Saving an export from an automation

The action returns a URL with a short-lived token. Fetch it immediately; a
second export before the first download retires the previous link. The example
requires the Downloader integration to be installed and configured first. Its
configured directory and overwrite behaviour stay under the user's control:

```yaml
actions:
  - action: spot_of_shade.export_csv
    data:
      entry_id: 01JABCDEF...
    response_variable: exported
  - action: downloader.download_file
    data:
      url: "{{ exported.url }}"
      filename: "{{ exported.filename }}"
      overwrite: true
```

The horizon is saved the same way with `spot_of_shade.export_horizon`; its
`filename` is `<name>-horizon.txt`. `overwrite: true` keeps one current file
under that name. Without `overwrite`, Downloader keeps both files and appends
`_2`, `_3` and so on before the extension. Regenerate the horizon after
meaningful new measurements, not on a fixed schedule: it is a long-term
snapshot.

The URL uses the Home Assistant base URL and must be reachable from the client
that fetches it. Downloader runs inside Home Assistant, so its network access
decides; an external script uses its own. With no URL known to Home Assistant the
action returns a relative path, which an external client has to resolve itself.

## Return values

`export_csv` and `export_horizon` support response values; `import_history`
does not (Home Assistant rejects a `response_variable` for it). Inside a script
or automation, `response_variable` is Home Assistant's standard way to store an
action's response under a name for later steps. It has no effect outside that
context and can be omitted when the result is not needed.

Both export actions return `url` and `filename`. `export_horizon` also counts the
azimuth sections of the estimate. The counts cover the 72 sections from 0° to
355°; the closing 360° line repeats 0° and is not counted. The UI shows all
three counts in the result dialog.

| Field | Type | Meaning | In the UI |
| --- | --- | --- | --- |
| `url` | string | Download link, valid for ten minutes | Download link |
| `filename` | string | Suggested name: `<service>-heatmap.csv` or `<service>-horizon.txt` | Link text |
| `measured_sections` | integer | Azimuth sections with usable measurements (horizon only) | Summary |
| `empty_sections` | integer | Azimuth sections without usable measurements (horizon only) | Summary |
| `thin_sections` | integer | Azimuth sections where little or no measurement exists below the reported value; the value may reflect missing data (horizon only) | Summary |

No export returns a path; the integration writes no file.

The meaning of the curve, its thresholds, and the file format are in
[Horizon export](horizon.md).

## Reset

Resetting is done from the service's settings menu: **Reset data**, with
*Really delete* confirmed. It empties the heatmap and restarts the counters.
There is no reset action; `import_history` with `reset_first: true` is the
automation form of clearing before a fresh import.
