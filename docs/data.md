# Data

The heatmap lives in `.storage/spot_of_shade.<entry_id>` as deflated base64 (uint32
maximum plus uint16 count per cell; a one-degree grid over the full circle is
65 160 cells at the default elevation floor of −90°, 6 bytes each before the
deflate).
Deleting the service deletes the file. The maxima are uint32 with `0xFFFFFFFF`
reserved for "never measured", so a cell holds at most 4 294 967 294 W (about
4.29 GW). A value above that storage limit is discarded on arrival — it is
never clamped or counted. The sample counter saturates at 65 535 per cell;
further valid measurements are still accepted: a higher maximum is stored and
the global sample statistics keep counting.

An export from the UI, or an action call without `path`, is named
`<service>-<timestamp>-<id>.csv`: the entry id keeps two services with the same name
apart, the timestamp and a random suffix keep two exports within one second from
overwriting each other, and the download link serves exactly that file, not a
fresh snapshot. With `path`, the export writes to that file and replaces it — that
is the form an automation wants.

`export_horizon` writes `/config/spot_of_shade/exports/<name>-horizon.txt` (the
service's name, not the entry id) unless a `path` is given. The file is meant to sit at a fixed place that a forecast reads,
so it is replaced in place on every run; the action and the settings menu both
return a ten-minute download link for it. One link per service is valid at a time -
the next export replaces it.

The last import is a nested record: `kind` plus `duration` and `finished`, a
`window` for recorder history (or `file` and optional `row_times` for a CSV with
timestamps), `options` and `counts` grouped by source (`raw`, `lts`, `csv`) with
`usable`/`merged`, written cells or hours, `outside`, `limit` and `unusable`
separately. Older flat `last_import` records are ignored on load and replaced
by the next import.

The status sensor intentionally carries only the card contract fields
(`entry_id`, `source_sensor`, `max_power`), a compact `grid` group and a `stats`
group (`filled_cells`, `samples`, `reference_watt`, `last_sample`); everything
else is here in the diagnostics download.

## Download diagnostics

The service's three-dot menu in *Settings → Devices & services* offers **Download
diagnostics**: one JSON with the configuration, the grid and its counters, the
last import, the cadence analysis, the azimuth label mode, the crop mode with its
manual bounds, the measured box the suggestion rests on, the suggestion, the
resulting window and the location the sun path was computed for.
It does **not** contain the pixel matrix. It is the first thing to look at when the
picture is not cut as expected or an import seems to have done nothing — and it
still works while the status sensor says `sensor_missing`.

The file names the location, rounded to two decimals — about a kilometre, enough
for a sun path, and both copies are rounded (the effective one and the one stored
in the config). `location.source` says whether it came from the service or from Home
Assistant. That is still your area, so don't paste the file into a public issue
without a look.

