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

## Status sensor

The status sensor's attributes describe the service and its grid:

* `version`, `entry_id`, `power_sensor`, `max_power`: integration version,
  service ID, source sensor and discard limit (`max_power`).
* `grid`: compact description of the stored grid.
* `stats`: `filled_cells`, `samples`, `reference_watt` and `last_sample`.

Deep diagnostics (cadence analysis, last import, suggestion, window and
progress) are in the [diagnostics download](#download-diagnostics).

## Download diagnostics

The service's three-dot menu in *Settings → Devices & services* offers **Download
diagnostics**: one JSON with the configuration, the grid and its counters, the
last import, the cadence analysis, the azimuth label mode, the crop mode with its
manual bounds, the measured box the suggestion rests on, the suggestion, the
resulting window and the location the sun path was computed for. It does **not**
contain the stored cell values (maxima and counts). It is the first thing to look
at when the picture is not cut as expected or an import seems to have done
nothing — and it still works while the status sensor says `sensor_missing`.

The file shows the location rounded to two decimals — about a kilometre, enough
for a sun path — in both copies (the effective one and the one stored in the
config); the stored entry location itself keeps five decimals (about a metre),
so it stays precise without long coordinate fractions. `location.source` says
whether it came from the service or from Home Assistant. That is still your area, so don't paste the file into a public
issue without a look.

The on-disk layout, last-import record and status sensor contract fields are
documented in [internals](development/internals.md#storage-format).

## Sharing images

A published heatmap says more about a site than its dark cells suggest. The
sun's path depends on latitude, not longitude: the hemisphere is visible from
its shape, and the card's solstice paths show the latitude to roughly a degree
(about 111 km). From the measured cells alone, shading and a short measurement
period make the estimate coarser, often only to a few degrees. The brightest
cell hints at the solar panels' orientation and tilt, and the lower edge of the
data traces the production onset, a fingerprint of the trees, buildings and
terrain around the site.

Longitude is not part of the sun geometry. A screenshot of the live card that
shows the yellow sun marker together with a known capture time does allow a
rough estimate, because the marker encodes local solar time. Screenshot
metadata, a visible clock, the time zone, the title or the language of the
compass labels can narrow the region further. The static image entity carries
neither location metadata nor the sun marker, and its PNG has no metadata
chunks.

Sharing a heatmap publicly therefore narrows the site to a region of roughly a
hundred kilometres or more, depending on the data and resolution, and shows
which way the solar panels face. If that matters, remove metadata, hide clocks
and titles in screenshots, or use synthetic or cropped data. The horizon export
describes the same site from its production onset and deserves the same
thought.
