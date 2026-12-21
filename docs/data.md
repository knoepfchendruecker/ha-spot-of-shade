# Data

An export from the UI or an action returns a ten-minute download link. The CSV
download is named `<service>-heatmap.csv` and the production onset is
`<service>-horizon.txt`, both from the slug of the service name. There is no
timestamp, entry id or random suffix in the name; a client that downloads the
same name again resolves the collision itself, for example with a browser's
`(1)` suffix or by passing a filename to Downloader. The link serves exactly the
snapshot it was issued for, not a fresh one. One link per service is valid at a
time; the next export replaces it.

Exports are saved by the client that downloads them, for example a forecast that
reads a fixed horizon path; see [Actions](actions.md). A daily or weekly export
adds nothing while the heatmap has not gained meaningful measurements, so treat
exports as long-term snapshots and regenerate them deliberately.

## Download diagnostics

The service's three-dot menu in *Settings → Devices & services* offers **Download
diagnostics**: one JSON with the configuration, the grid and its counters, the
last import, the cadence analysis, the azimuth label mode, the crop mode with its
manual bounds, the measured box the suggestion rests on, the suggestion, the
resulting window and the location the sun path was computed for. It does **not**
contain the stored cell values (maxima and counts). It is the first thing to look
at when the picture is not cut as expected or an import seems to have done
nothing — and it still works while the status sensor says `sensor_missing`.

The file names the location, rounded to two decimals — about a kilometre, enough
for a sun path, and both copies are rounded (the effective one and the one stored
in the config). `location.source` says whether it came from the service or from
Home Assistant. That is still your area, so don't paste the file into a public
issue without a look.

The on-disk layout, last-import record and status sensor contract fields are
documented in [internals](development/internals.md#storage-format).
