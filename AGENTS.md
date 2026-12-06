# ha-spot-of-shade — developer notes

Custom integration **Spot of Shade** for Home Assistant: a grey-scale heatmap of PV
power over the sun's position (x = azimuth, y = elevation, cell = maximum).

These notes are for people changing the code. Installation and usage live in
`README.md`; the invariants and the Home Assistant mechanics below explain why
the code looks the way it does, including the parts that are easy to break.

Tested against HA 2026.11 (`hacs.json` requires `2026.11.0`; `manifest.json` carries no minimum). Home Assistant
2026.3+ runs on Python 3.14, so the HA test harness needs a 3.14 virtualenv
(`requirements_test.txt` pins `pytest-homeassistant-custom-component` to the
version carrying HA 2026.10.4); the Home Assistant free modules also run on 3.13.

## Layout

| File | Purpose |
| --- | --- |
| `heatmap.py` | `Grid` (azimuth arc with wrap, elevation bins anchored at the lower bound, bin width 1–5°) and `Heatmap` (maximum plus count per cell, brightness, regridding, export rows) |
| `codec.py` | storage format: uint32 maxima (sentinel `0xFFFFFFFF`) plus uint16 counts, zlib and base64 |
| `png.py` | the picture's arithmetic and encoding: `image_size`, `encodable_scale` (the largest factor the writer accepts) and the 8-bit grey-scale PNG with nearest-neighbour scaling, stdlib only |
| `sampling.py` | cadence analysis: median interval, p95 azimuth jump, coverage simulation → bin recommendation |
| `sunpos.py` | `SunPositioner` (astral) |
| `model.py` | `SpotOfShadeConfig` (validated, parses `entry.data`) |
| `data.py` | `SpotOfShadeData`: store, load/regrid at startup |
| `stats.py` | `Stats`, `SampleRecord`, `ImportRecord`: typed view of the counters next to the heatmap, tolerant `from_dict()`, `to_dict()` reproduces the stored shape |
| `analysis.py` | builds the observer and runs `async_analyze` (recorder timestamps → `sampling.analyze`) |
| `backfill.py` | the import pipeline: merge raw history, hourly statistics and CSV into the heatmap (maximum wins), upload storage |
| `font.py` | 5x7 bitmap font (digits, N/E/O/S/W, degree sign), text width and drawing, compass letters per language |
| `horizon.py` | `estimate()` (apparent horizon from the maxima, 5° buckets, median filtered), `parse()`/`deviations()` for comparing a given horizon file |
| `bounds.py` | `sun_arc()`/`sun_top()` (annual sun path from the latitude; rotated 180° south of the equator, where the sun runs over north; `None` from 62° latitude on, where the grazing moments decide the extremes), `measure()` (box of the used cells with its cell indices, night share, sunlit cells, clipped sides), `suggest()` (union of both), `window_for()` (the crop the picture shows) |
| `recorder.py` | everything that reads from the recorder: raw states, hourly statistics, statistic unit, retention window, timestamp sampling |
| `sampler.py` | `Sampler`: decides which state updates become measurements; owns the four timestamps (dedupe, spacing, liveness, measurement time) and takes an injectable clock |
| `entity.py` | `unique_id()` and `device_info()` shared by both platforms |
| `runtime.py` | `SpotOfShadeRuntime`: listeners, the sampler, health, repair issues; delegates imports to `importer.py` and the export to `export.py` |
| `importer.py` | `Importer`: the one import slot per entry - start, progress, cancel, file cleanup, result notification |
| `export.py` | CSV export, `DownloadTicket` (ten minutes, one file, one token) and the download lookup |
| `services.py` | the four services, their schemas, the entry lookup and the error translation |
| `errors.py` | `BackfillError`: a translation key plus placeholders, raised as a value |
| `image.py`, `sensor.py` | `image.<name>_heatmap` and `sensor.<name>_status` (diagnostic; carries `version` from the manifest, the `suggestion`, and `window` - the crop in degrees and cells, so the picture can be checked without decoding the PNG) |
| `config_flow.py` | wizard (five steps: sensor, location, image, resolution with the measured cadence, history), reconfigure (the grid, including its bounds, plus a note about the stored grid), options menu; `recommended_scale` derives the factor, option labels carry the final size and the memory |
| `http.py` | signed CSV download (`/api/spot_of_shade/export/<entry_id>?token=…`, valid for ten minutes) |
| `messages.py` | reads the integration's own `translations/<language>.json` for texts Home Assistant does not translate itself (notifications) |
| `csvimport.py` | tolerant CSV parser (BOM, CRLF, `;`, decimal comma). Rows are `Row`: a place triple, or a moment plus watt - two columns mean the position is derived from the timestamp (`moment()`: ISO 8601 incl. nine fractional digits, or an epoch in s/ms/µs/ns, chosen by plausibility; a naive timestamp is UTC) |
| `values.py` | state → watts (W/kW), timestamps out of state objects |

`__init__.py` owns the entry lifecycle (setup, unload, remove, reload trigger) and
registers the services once; `diagnostics.py` returns configuration, crop mode and
bounds, counters, the last import, the cadence analysis, the measured box (`extent`), the
bounds suggestion, the resulting window and the **effective location** with its
source - but **not** the pixel matrix. The location comes from
`model.effective_location`, the one rule the observer, the suggestion and the
horizon export use as well. The crop, the suggestion and the location are there because they were the first
questions this integration had to answer. The test walks the real download path
(`/api/diagnostics/config_entry/<id>`, which also proves the payload survives HA's
encoder) and pins the window as *cropped*, not merely present; a size cap guards
against a leaked matrix under any key name. No `async_get_device_diagnostics`: it would
serve the same file once per device.

## Invariants (do not change by accident)

- **Sun position only from astral**, never from `sun.sun` attributes: that entity
  recomputes every 2–4 minutes (`_PHASE_UPDATES`), which is too coarse for one
  degree bins. The observer is `hass.config.latitude/longitude/elevation` (exactly
  what the sun integration uses) or the location configured in the entry.
- Round to whole degrees before the bounds check; azimuth `360° → 0°`.
- The azimuth arc starts at `azimuth_min` and runs upward through 360/0 to
  `azimuth_max`; equal bounds mean the full circle.
- Elevation always ends at 90°, only the lower bound is configurable.
- A cell stores the **maximum** and the number of measurements; "never seen" is no
  value (sentinel), a measured 0 W is drawn with brightness 1.
- Brightness reference is the largest maximum in the image (not `max_power`).
- Regridding on a configuration change maps cells by their centre, keeps the
  maximum, adds the counts, and drops everything outside the new bounds.
- Scaling: `recommended_scale` picks the factor that brings the **longer side**
  closest to 720 px (1–20x; a coarse grid hits the cap first). The longer side,
  because one factor scales both axes: a width-only target would blow a portrait
  grid up to three thousand pixels tall. The PNG limits are 4096 px per side and
  12 MP, and a stored factor is clamped to `png.encodable_scale(...)` so a
  hand-edited value cannot leave the entry without a picture. It is derived from
  the **grid**, never from the crop or the window a
  picture happens to show, so the same entry renders at the same size with
  `crop: off`; cropped images are smaller on purpose. Do not make it
  window-dependent (a file would change size on every import) and do not offer it
  as a choice - comparisons run on
  `crop: off` or `manual`.
- The resolution step carries the cadence measurement: an information step of its
  own had nothing to fill in and only added a Submit button between the analysis
  and the choice it informs.
- Hourly statistics values are spread along the arc of their hour by default
  (2-minute steps) and documented as an estimate; switchable per import. Each
  cell is written at most once per hour, so `lts_samples` is the number of cells
  written - with `fill_only` off that equals the cells touched, with it on it is
  the smaller number of cells that were still empty.
  Estimates — the hourly arc and the `spread_gaps` arc — fill **empty cells only**
  by default (`fill_only`): `Heatmap.add` only raises maxima, so a coarse estimate
  would otherwise lift a finer measurement and make the picture look stepped (the
  owner measured exactly that: a 15-minute CSV gradient turned coarse after an
  hourly import). A real measurement is always written, whichever switch is on.
  All five services are admin-only: the imports because `reset_first` can erase
  data, `export_csv` and `export_horizon` because the caller names the file it
  writes, and `reset` by nature.
  `spread_hours`, `spread_gaps`, `fill_only` and `reset_first` are import options
  on purpose: they belong to one import, not to the configuration and therefore
  not to the reconfigure flow.
  Both imports validate first (recorder/range/unit, file exists and parses to at
  least one row) and only then reset; a refused start must never leave an empty
  heatmap. A failure *after* the reset does, and that is accepted: the import is
  the only data source the user asked for.
- Units are converted, never guessed. `unit_is_supported` gates every conversion:
  the live sample, the statistics-metadata fallback and **every historical row**
  (raw history is fetched with attributes so each row keeps the unit it was
  recorded with). An unsupported unit costs samples, not the grid - assuming
  watts would store 1.2 MW as 1.2 W, and maxima never decay. A sensor stuck on an
  unusable unit raises the `unsupported_unit` repair issue and clears it when watts
  come back; `unit_factor` itself returns None for an unknown unit, so a future
  call site cannot silently assume watts.
- A **negative value is stored as a measured 0 W**, clamped in `Heatmap.add`;
  nothing in the integration inverts a value or takes its absolute value. A
  signed sensor (charge positive, discharge negative) therefore shows one
  direction and turns the other into measured 0 W cells (counters, `filled_cells`
  and the measured box include them). The README points at a template sensor; an
  `invert` option was considered and rejected (2026-12-04) - it duplicates the
  template and still leaves the other direction as 0 W cells instead of dropping
  it.
- Only one import runs at a time, and the slot is taken **before** the first
  `await` (`Importer._starting`). Both paths await before the task exists - the
  history path the recorder unit, the CSV path the file stat - so without the
  flag two callers both find no task and start next to each other, and an unload
  during the await could still create one. `running` covers the starting phase,
  the closed flag is re-checked after the await, and `reset()` inside the start
  runs after the flag is down.
- A download token is resolved to its ticket **once**, and the ticket carries
  the file's **bytes**, not its path: even a fixed `path` rewritten by the next
  export cannot change what an old link returns. A closed importer refuses at the
  start and after its await, and the dialogs turn that into an abort, never into
  a form error on a runtime that is gone.
- `crop: auto` follows the data: a live measurement outside the current window
  refreshes it. While the window is still the full grid (a fresh entry, a reset)
  a measurement outside the stored extent does - nothing can be outside a full
  window, so the first samples would otherwise never crop the picture. Setup,
  import and reset still refresh; once the window is cropped, measurements inside
  it do not, so the image is not re-rendered for nothing. Rows are latitude-based,
  so this is mostly the azimuth side. `window_details` reports the grid's own range when
  nothing is cropped - a restricted arc is not 0..360.
- Imports stay friendly to the event loop: raw history yields every 2000 rows,
  CSV delimiter detection reads only the first lines, and a start date older than
  ten years is clamped. Only the import asks for attributes (`include_attributes`);
  the cadence analysis reads timestamps alone. The codec rejects a zlib stream
  without its end marker (`eof`), not just a wrong length. A malformed store payload (list, number, non-object grid,
  infinite counter) starts empty instead of aborting the setup.

- Rebuild the image only when the pixels really changed: `async_update_token()`
  rotates the URL, otherwise the frontend keeps showing the old picture. The image
  listener compares **`data.pixel_version`** (not `data.version`, which also moves
  for counters), so import progress does not throw the browser cache away.
- `requirements: []` in the manifest is deliberate: `astral` is a Core dependency
  and a pin of our own could make Home Assistant install a different version.
- Measurement times belong in `add_sample(..., at=...)`: only that keeps
  `last_sample` honest (an old import must not hide a dead sensor). The live
  sampler uses `state.last_changed`, the value's own timestamp, not the wall
  clock, so a delayed state lands at the sun position it belongs to. It also
  deduplicates on `last_changed`: an attribute-only update advances
  `last_updated` but must not turn a plateau into a measurement.
- Exports work on a snapshot (`runtime.csv_snapshot()`): the arrays are copied
  on the event loop before a worker thread renders the CSV, exactly like the
  image entity does. The file name carries the entry id (two entries may share
  a name); the download ticket carries the rendered bytes, so the view never
  re-reads a file a newer export could have replaced.
- `runtime.sensor_health()` returns a `SensorHealth` enum and is the single source
  for the status sensor and the missing-sensor issue; a health change notifies the entities, otherwise the
  status would keep saying `recording` while the sensor is `unavailable`.
- An import bumps `pixel_version` once in `record_import`, so the image is
  re-rendered even when no maximum improved (a silent tile reads as a failure);
  during the import the per-sample rule below keeps it quiet. A *failed* or
  cancelled import does not force a refresh: whatever pixel it changed already
  bumped the version per sample, and an unchanged picture needs no new token.
- Imports get an `Ingest` (grid, sun, add-callable, max_power) instead of the
  runtime: the placement logic stays testable with a plain grid and a fake sink.
- The store encodes its payload in a worker thread (`serialize_in_event_loop` off)
  for the delayed save, and `async_save()` hands `_encode` to the executor for the
  immediate paths (unload, import flush). Either way `_snapshot()` copies the
  arrays on the event loop first; the lambda a delayed save keeps must never
  reach live state.
- The crop (`crop`: `auto`/`sun`/`off`/`manual`, default `auto`) is **presentation
  only**: the renderer slices the brightness buffer, the grid, the store and the
  CSV export stay whole, so enlarging the window brings trimmed data back.
  `auto` follows the measured box only when it covers ≥ 40 % of the sun path
  (`CROP_MIN_SHARE`) - a December install with three days of data would otherwise
  be cropped to a sliver that hides where the June data will land - and applies to
  **every** sensor. Below that share a PV sensor gets the sun path (it cannot see
  outside it; without a latitude - or from 62° on - also the full azimuth), a
  non-PV one keeps the full azimuth: a battery discharging into the
  evening reports over the north, where the sun never is. Rows always run from
  `min(0, measured floor)` to the sun top, so a nightly sensor keeps the full
  azimuth but still loses the empty sky above the data. The `kind` in the
  suggestion (`pv`/`mixed`) only shapes the bounds proposal, not the picture - it
  used to switch the crop off entirely, which left a forecast sensor with huge
  black margins. `sun` shows the astronomical day (the sun path from the horizon
  to its top) regardless of the sensor, a wrapping arc is not cropped either (two
  strips with a seam; on a grid anchored at 0 that is why a southern `sun`
  window only trims rows, while an entry anchored at 180 crops it). Every drawn
  element - ticks, horizon, labels -
  works on the window's origin via `image.view_for()`, which treats an inverted
  or empty range as "no crop": a bad window must never reach the encoder as a
  negative width. The white point of a cropped picture is the window's own
  brightest cell (`_window_reference`), otherwise cropping the noon away washes
  the evening out to grey.
- A **new service starts with the full grid** (0–360°, −90…90°): the bounds are
  storage, not display, and a default that silently drops everything below −5°
  is a trap for a battery sensor. They are set in reconfigure only. The circle is
  anchored at the seam opposite the noon sun (`bounds.azimuth_anchor`): 0 north of
  the equator, 180 south of it, so the sun's arc never sits on both edges of the
  picture - same size either way, only the column order changes. The image side is
  the `crop` option.
- The **scaling factor is derived** (`recommended_scale`: the factor that brings
  the longer side closest to 720 px, clamped 1–20), never chosen: the old form
  printed pixel sizes for the preselected bin while the user could pick another
  in the same submit, so the numbers could lie. The bin labels show the final
  size and the memory (`BYTES_PER_CELL`, two Python int lists).
- Azimuth labels follow the entry option `labels` (`none`/`degrees`/`bearings`,
  default `degrees`), set in the options flow step "image". A server-rendered
  PNG cannot know the language of the user opening it - `image_proxy`
  authenticates the token, not the user, and `hass.config.language` is one
  value - so compass letters follow the **system** language and digits are the
  neutral default. Ticks and labels share one step (`font.label_step()`), chosen
  so the labels fit the spacing; a window without any tick gets one anchored at
  its edge, or it would lose its azimuth scale. The ticks are drawn in **view
  order** (sorted by column), not in absolute azimuth order: a window that wraps
  over the seam puts 270 degrees left of 0, and the right-edge guard would then
  drop every label left of one already drawn.
- The image carries a 3 px frame band (`const.IMAGE_MARGIN`) in grey 90, azimuth
  ticks every 30° in the bottom margin, and a **dashed horizon line** at 0°:
  it only paints pixels that hold no data, so a measurement is never covered,
  and the dashes keep it from being read as one. Elevation ticks every 10° were
  dropped - on a deep grid they were noise, and the horizon is the only
  elevation a reader needs. Band and ticks are drawn **in pixels after the
  scaling**, never in cells: a cell-sized tick becomes a `scale`-sized block. Without the band a bright maximum can
  sit flush on the image edge and vanish on a white dashboard; the ticks live
  in the band because a line across the data would be indistinguishable from a
  maximum. `heatmap.brightness()` puts the highest elevation in row 0 while the
  grid stores row 0 at `elevation_min` - every row index in the renderer has to
  be flipped, one test pins it. The flow prints the size *including* the band.
- The horizon export is a **production onset**, not a horizon. A cell must clear
  **two** references: `THRESHOLD_SHARE` (0.25) of the brightest cell in its own
  elevation band, and `PEAK_SHARE` (0.10) of the array's own best cell. The band
  removes the elevation confound - clear sky at 10 degrees is a third of noon, so
  one global share either let the diffuse floor through low or lifted unshaded low
  cells out of reach, which flipped four eastern buckets to "never" at 25 %
  global. The peak floor trims the **faintest** cells, not false ones: on a bifacial
  array the rear side delivers a few percent at low sun, and that production is
  real. Here it is the east at sunrise (cells at 1-7 degrees are reached only from
  October to March; the panel faces south-west), while the west at 270-290 and 1-5
  is reached from March to September and holds the gap under the trees. The export
  is a production **onset**, not the front-side silhouette, so a low east is the
  honest answer, not a defect. Measured on 2026-11-26: raising the floor to 20 %
  lifted the western gap from 4-7 to 22-31 degrees without making the east honest.
  **10 % stays.** A floor limited to the side behind the array was considered and
  rejected: a panel orientation is ambiguous to ask for (0 degrees means vertical in
  some tools, flat in others) and the reading it would hide is not wrong.
  Guards worth keeping: the band reference skips its brightest 5 % (maxima are
  monotone, one spike would hide the band); the **anchor** of the peak floor is the
  95th percentile *of the band references* for the same reason one level up - the
  bands near the top of the sun's arc hold only a few cells, where the per-band
  rule collapses to the maximum, so a spike up there would raise the floor for the
  whole map; and `NOISE_SHARE` (2 % of the median band reference) stops a band that
  carries only noise from being its own reference.
  A `compare` run says **which way** the curves differ: `thin` (no evidence),
  `below` (production under the given obstacle - back light or a gap), `above`
  (we claim an obstacle where the given horizon is open). `below` is information,
  not a bug. `notched_buckets` counts azimuths where production rises, drops into
  shadow and comes back - at about 280 degrees the low sun here shines *under* the
  trees onto a panel near the ground. One elevation per azimuth cannot express
  that; the file writes the lowest and a forecast reads "everything above is
  free", which is why the format is a cross-check and the heatmap is the model. A
  bucket whose production simply *stops* in shadow and never returns is not counted
  - it is not a dip - but it misleads a forecast the same way; only `below` and the
  heatmap carry it.
  Remaining limits: orientation is inside the curve, a cell keeps its best moment
  (leaves leave a producing cell behind), a narrow band's percentile collapses to
  its maximum, a clear opening below 5 % of a band falls under the percentile, and
  a band is one storage row, so at 5 bins the reference may sit 5 degrees above the
  cell. A cell's representative azimuth decides its 5 degree bucket, so on a grid
  not aligned to 5 degrees an edge can move by one bucket.
  A `compare` file is parsed and validated *before* the target is replaced
  (`compare_empty`, `compare_no_overlap`): a comparison that cannot be answered
  must not cost a forecast the file it is reading.
- The horizon file is written **atomically** to a path the caller names (default
  `spot_of_shade/exports/<slug>-horizon.txt`, deliberately without the entry id: the
  point is a fixed path a forecast reads). Temporary file in the same directory,
  `flush` + `fsync`, `os.replace`; a reader never sees half a horizon. The path
  must stay inside the config folder and must not be a directory; the service is
  **admin-only** for that reason (a non-admin could otherwise replace
  `configuration.yaml` or an integration's source inside `/config`).
- The bounds suggestion is a **union**, never an intersection: the annual sun
  path (season-proof, from the latitude) for a PV sensor, the measured box for
  everything else. A short window must never tighten a bound - it would cut the
  summer arc off - so only `elevation_min` follows the data, and only downwards.
  On a full-sky grid (bottom at or below `NIGHT_LEVEL`) the PV branch proposes the
  deeper of the padded data floor and the night level, clamped to the grid bottom -
  never the grid's own -90, which was 90 degrees of empty sky that a forecast
  sensor on the default grid really got. Keep the `min(..., NIGHT_LEVEL)`: taking
  `NIGHT_LEVEL` alone would cut a night cell off the proposal that the store still
  holds, and the regrid would then drop it. A grid configured above the night level
  keeps its dusk band.
  `measure()` runs on the event loop at setup, after an import and after a
  reset, and for a live sample only when the auto window must follow it: a
  sample outside the window, or outside the stored extent while the window is
  still full. It walks the maxima once and costs a few milliseconds at bin 1;
  measurements inside the window do not trigger it.
- The counters in the store are typed (`stats.Stats`); `to_dict()` must produce
  exactly the dict the plain-dict version wrote (keys per import kind, `at` as
  an ISO string, `watt` as `int`), and `from_dict()` must never raise - an
  unreadable counter may not keep the heatmap from loading.
- `data.pixel_version` bumps when a maximum changes, when an import finishes
  (`record_import`) and when the analysis moves the crop without touching a
  pixel; the image compares that, while counters and import records use
  `data.version`. Otherwise a count-only change would rotate the image token.
- A measurement belongs to `state.last_changed` (the value's own timestamp;
  `last_updated` also moves for attribute-only updates); `sampler.last_seen`
  tracks the sensor's health independently of the heatmap, so a reset cannot
  hide a dead sensor and a sensor that never delivered still gets the stale
  issue.
- **A reset does not re-read the current value.** The heatmap starts at zero and
  the value that already sits in the entity is not taken again: its `last_updated`
  can be hours old, and a fresh map holding it would report `recording` for a
  measurement nobody just made. The status stays `empty` (*Waiting for first data*)
  until the next real change - a repeating value (a plateau) does not count either,
  so with a forecast sensor this can take its whole poll interval. Recording the
  standing value ("seeding") after a reset was considered and rejected (owner,
  2026-12-03), and at setup it is worse: a restored state carries a fresh
  `last_updated` at startup and would put an old value at the current sun. The
  sampler therefore marks the standing timestamp as handled (`seed`/`skip` set
  `last_stamp`) instead of recording it; the heartbeat then skips it.
- Liveness counts a **report**, not a change: `sample()` advances `last_seen` when
  `state.last_reported` moved, so a plateau (same value, same attributes) keeps a
  live sensor alive while a dead integration - which stops reporting - still
  triggers the stale issue after the entry's threshold. This depends on the 60 s
  heartbeat, because `async_track_state_change_event` only sees
  `EVENT_STATE_CHANGED`. Deliberate
  blind spot: an entity that re-renders a constant from another source (template,
  group) reports on every source update and can mask a dead upstream. The setup
  seed uses `last_updated`, the only timestamp a state object offers; measured
  2026-12-04, an entity the integration rewrites at startup (a retained MQTT
  value, a restored helper) carries a *fresh* `last_updated`, so a restart does
  grant a grace period. Persisting `last_seen` in the store would close that.
  Consequence: reloading an entry while the sensor sits on a plateau older than
  the threshold shows the stale issue for one reporting interval and then drops it.
- The stale threshold belongs to the entry (`stale_after`: 24/72/168/336/0 hours,
  default 72) and the repair is a **warning**: a quiet source is often normal.
  Three days is the default because the picture is a long-term record, not an
  alarm, and 24 h fired on ordinary winter days: over 17 months of InfluxDB
  history of two battery power sensors (which include a republish per restart)
  there were 22-25 report gaps >= 24 h but only 2-3 >= 72 h and none >= a week
  (longest 93.8 h). Two weeks exists for sources that idle through a dark spell:
  the literature puts low-yield spells at 5-10+ days in winter, and a solar-only
  installation can stay dark longer than the wind-plus-solar case.
- Validation happens before any reset (`backfill.validate_import_window`), so a
  refused import never leaves an empty heatmap; `import_history` is admin-only
  because `reset_first` can erase data.
- Recorder queries run with `include_start_time_state=False` and the import
  drops stamps outside its chunk: the recorder otherwise prepends the state
  from before the window (duplicates across chunk boundaries).
- `Heatmap.from_arrays` validates that counts and maxima agree; arrays from a
  damaged payload are rejected instead of shown wrong.
- Exports use `Grid.anchor` (a corner), regridding uses `Grid.coordinates`. Both
  must survive `round_degrees` (halves away from zero): a true centre of a one
  degree cell (c + 0.5) rounds into the next cell and shifts the whole heatmap on
  every regrid, so `coordinates` uses (bin - 1) / 2 instead. A test asserts
  `cell(*coordinates(i)) == i` for every bin width and arc.

## Home Assistant mechanics that cost time

- **Download links in dialogs.** A config flow renders its description as
  markdown, and the frontend routes every click on a *same-origin* anchor that has
  no `target` to an in-app route (`layouts/home-assistant.ts` installs the global
  click handler, `common/dom/is-navigation-click.ts` skips anchors with `target`,
  `download` or `rel="external"`). A plain `[name](/api/...)` or even an absolute
  `[name](http://host:8123/api/...)` therefore lands on the dashboard. Always build
  these links with `http.download_link`, which emits `<a target="_blank">`. The
  markdown sanitiser (`js-xss` defaults) keeps `target` on `a` but drops `rel`, and
  browsers imply `noopener` for `target="_blank"` since 2021. File names and paths
  in the text go through `http.markdown_text`, because marked styles `_`, `*`,
  backticks and brackets.

- `FileSelector` returns the **UUID of an upload**, not a path;
  `process_uploaded_file(self.hass, upload_id)` yields a temporary `Path` that
  disappears after the context → copy it to `/config/spot_of_shade/imports/` first.
  The upload flow passes `cleanup=True` so the copy is removed after a
  successful import; a path handed in by the user must never be deleted.
- Recorder queries **must** run through
  `get_instance(hass).async_add_executor_job`; `hass.async_add_executor_job`
  triggers the warning "accesses the database without the database executor" and
  is slower. `state_changes_during_period` and `statistics_during_period` open
  their own session.
- `purge_keep_days` lives at `get_instance(hass).keep_days` (used for the
  retention text in the wizard).
- Long term statistics only exist for sensors with a `state_class`; an hourly
  value is placed at the bucket midpoint (±7.5° azimuth blur) and counted as such.
- The sampler deduplicates via `state.last_updated` **and** keeps
  `SAMPLE_MIN_SPACING` (60 s): the sun cannot change a cell more than once a
  minute, further values would only inflate the counter. There is deliberately no
  user setting for this.
- The image entity rotates token and PNG at most every `IMAGE_THROTTLE` (30 s); a
  running import changes the data every second otherwise (the visible flicker).
- Update listeners are **coroutines** since HA 2026.10: HA wraps the return value
  in `async_create_task`. A `@callback` listener returning `None` raises
  `TypeError: a coroutine was expected`.
- Reconfigure flows must not schedule their own reload since 2026.12 when the
  integration registers an update listener: write the data and let the listener
  reload (`async_update_entry` + `async_abort("reconfigure_successful")`).
- `process_uploaded_file` must run including its `with` block in the executor,
  otherwise Home Assistant deletes the upload on the event loop.
- Statistics fill only the hours without raw data: an `elif` over the whole day
  chunk is wrong because days at the purge boundary are only partly retained.
- Saving goes through `Store.async_delay_save(..., 60)` plus `async_save()` on
  unload. `Store` runs a `data_func` **in a worker thread** when
  `serialize_in_event_loop=False`, so such a callable must be pure and read only
  the snapshot taken on the loop - never `self.heatmap` (a sample may land while
  zlib works). Thus `_snapshot()` copies and `_encode()` is the static payload
  builder; both saves share it.
- **No prose inside placeholders.** Flow texts and notifications belong in the
  translations; placeholders carry data only (entity id, number, date, `120×32`,
  `-`, download link). `tests/test_features.py` enforces that with patterns.
- `async_show_form` sends only `step_id` and `description_placeholders`; the
  frontend formats the translated description client side with formatjs. After
  deploying new flow texts a stale browser tab keeps showing the old strings
  together with the new placeholders and reports
  "Translation [formatjs Error: MISSING_VALUE]" - reload the page (`Cmd+Shift+R`)
  before believing a translation is broken on disk.
- Notifications: `messages.message/title/exception` read the integration's own
  `translations/` file because `persistent_notification` has no `translation_key`.
  They are coroutines and load the file through the executor: reading it on the
  event loop trips Home Assistant's blocking-call detector (seen on the live
  instance). The parsed document is cached per language, missing languages and
  files that are not a translation object are remembered so the fallback probes
  only once.
- The update listener reloads only when `SpotOfShadeConfig` really changed —
  bookkeeping writes (clearing the initial-import marker) must not trigger a
  reload, otherwise it kills the running import.
- Every service field must be declared in `services.yaml` (a test compares it
  with the voluptuous schemas), otherwise the UI form cannot set it.
- Sampling tests freeze the clock at a fixed midday and give the entry a fixed
  location: the harness home is San Diego, where the sun is below the elevation
  window during most UTC hours, and two values set at the same frozen instant
  share `last_updated` (the sampler then sees no new measurement).
- Tests: `tests/conftest.py` registers the integration directory as the package
  `spot_of_shade` so the Home Assistant free modules stay importable without
  `homeassistant`. `tests/test_integration.py` and `tests/test_features.py` need
  `pytest-homeassistant-custom-component`.

## Development

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python pytest
.venv/bin/python -m pytest                     # logic tests, no HA

uv venv --python 3.14 .venv-ha
uv pip install --python .venv-ha/bin/python -r requirements_test.txt
.venv-ha/bin/python -m pytest tests             # the whole suite with HA

scripts/check.sh                # both suites, ruff, mypy and whitespace in one command

```

Both virtualenvs are in `.gitignore`.

Dependabot (`.github/dependabot.yml`) checks on Saturdays against
`requirements_test.txt` (the repository's only pip manifest) and opens a pull
request only when an update exists. The Home Assistant harness stays outside the
`dev-tools` group: its version pins Home Assistant itself, so a bump is a
deliberate upgrade - move the version named in the comment in
`requirements_test.txt`, run `scripts/check.sh`, and review it like any other
change. There is no CI, so a Dependabot pull request is a reminder, not a
verified update.

The brand images are **crafted assets**, not generated by this project: the
illustration came out of Google Gemini, the owner cut it out and prepared it in GIMP.
`brand/icon.png` (256²) and `brand/icon@2x.png` (512²) are that house motif, PNG with
transparency; they replaced the PNG-writer motifs (`scripts/make_brand.py`, gone) -
do not "regenerate" them, and keep the sizes: Home Assistant serves the brand folder
for the integration since 2026.3 and the Marketplace reads it from the repository
before an install. `logo.png` (512×256) and `logo@2x.png` (1024×512) put the
wordmark **Spot of Shade** under the same motif; the wordmark was set for the rename
(edge pixels un-premultiplied, otherwise a light fringe shows on a dark theme).

## Glue code is tested by reading it

`tests/test_contracts.py` parses the modules instead of importing them: every
`CONF_*` a flow step reads from `user_input` must be declared in the schema that step
shows, and every key a service handler reads from `call.data` must be in the schema
the service was registered with. Both are AST scans, no Home Assistant needed.

The same file checks the **translations**: every field of a form needs `data.<key>`
and `data_description.<key>` in `strings.json`, `translations/en.json` and
`translations/de.json`, and every service field needs `fields.<key>.name`.

Why it is worth a test: a field without text renders as its raw key (`spread_gaps`),
and no behavioural test can see that. Two things produce the same screen, and only one
of them is in the file - the browser caches the integration's translation bundle, so a
newly added field can still show its key until the frontend is hard-reloaded
(Cmd/Ctrl+Shift+R). Check the reload before hunting for a missing string, and check
`strings.json` before blaming the browser.

That is not ceremony. Two of the two blockers this project ever had were exactly this
shape - a schema whose key did not match what the handler asked for, and a default
written down in two files - and neither was visible to a behavioural test, because
the code ran and quietly read `None`. A scan catches the whole class; a test per case
catches one instance.

Change-checklist, learned the hard way:

- edit code with the `edit` tool (it enforces a unique match) or with a script that
  asserts `text.count(old) == 1`; then read `git diff` before committing
- `scripts/check.sh` before every commit - the steps typed by hand are the ones that
  get skipped
- a behaviour change that does not move the test count is suspicious
- when a text states a number that also exists as a constant, derive it with a
  placeholder or drop it; do not write it twice

## Vocabulary

German user-facing text keeps established English terms (Glue-Code, Boilerplate,
Default, Payload, Schema) and describes a metaphor instead of translating it - the
bright band was once a "ridge"/"Grat" in the UI, which named something nobody sees.

## Language

Everything a user reads inside Home Assistant is German: entity names,
notifications, repair issues, translations. The product's own prose is English:
code, comments, docstrings, tests, this file, README and CHANGELOG. GitHub prose is
English too - pull request titles, bodies and review comments. German stays in the
workspace notes around this repo (`../MEMORY.md`, `../marke/`, and the `AGENTS.md`
files in the folder above and at the workspace root), because those are the
owner's working notes, not the product.

## Git

- Changes land on a feature branch and are merged through a pull request;
  `main` is the release branch.
- Commits written with a model carry a `Co-Authored-By: <model-id>` trailer.
- Commit order: data/core → logic → presentation → docs, so the history reads like
  the build-up of the change.
- The lint rule set lives in `pyproject.toml` (`[tool.ruff.lint]`), not in
  `scripts/check.sh`: pyflakes and syntax as the floor, plus line length, bugbear,
  simplifications, pyupgrade, stale `noqa`s, `int(round())`, and blocking path
  calls in async code. Tests may read fixture files inside an async test (per-file
  ignore for `ASYNC240`). A new rule family is enabled by cleaning its findings
  first, never with a blanket ignore.

## Known limits

- Maxima are monotone; one outlier stays bright forever (reset and CSV export are
  the way out). No time window, no decay.
- Cloud sensors report with minutes of delay → the bright band (the code and older
  notes say "ridge") drifts slightly west.
  That is deliberately not compensated: there is no offset setting, because a
  user has no reference to determine their own delay.
- At 52° N the image stays black above ~62° (the top is fixed at 90°).
- The cadence measurement in the resolution step needs recorder data; without it a
  static rule of thumb applies. The window is seven days - or less when the
  recorder keeps less (`analysis.analysis_days`); `{days}` must always name the
  window that was really analysed. The cadence is the median of every gap; the
  jump percentile counts gaps between 30 minutes and six hours around twice the
  median. The floor keeps a fast sensor's slower second mode (5 and 15 minute
  gaps alternating) measurable, the relative part drops outage hours, and the
  ceiling matters because beyond six hours the endpoint distance is no longer
  what the sun travelled - a daily reporter at the same clock time would even
  jump ~0. A slow sensor (hourly forecast, daily battery) therefore still shows
  its real interval - the old absolute 30 minute cap left it without a median and
  made the dialog recommend 1°, the opposite of the rule of thumb - while a few
  outage hours cannot drag the percentile towards the cap. Fewer than three
  usable pairs fall back to the static rule of thumb on the median, which one
  interval still supports.
- The recommendation shown in the flow is the *measured* one
  (`_measured_bin_size`); the stored bin size only preselects the selector
  (`_preselected_bin_size`). Never let stored config masquerade as a measurement -
  and never the reverse: a reconfigure visit is often about a different setting
  (sensor, location, picture, crop), the grid dialog comes along, and a preselected
  recommendation would regrid the stored data on a Submit nobody meant as a change.
  The reconfigure text therefore names the grid in use as preselected; the wizard,
  where nothing is stored yet, keeps the recommendation.
- `reset()` refuses while an import runs (the import would refill the grid) and
  clears the counters together with the pixels.
  (`sampling.static_recommendation`).
- Coverage is evidence density, not quality. A grid below the recommendation gives
  a finer picture where the sensor measured and more black pixels where it did not;
  both are correct for what is known. After a year, gaps that still bother are
  closed with an estimate, not with invented detail: import the history again with
  the hourly spread on (`fill_only` keeps every measured cell untouched). A CSV
  export of **this** integration does not help that way - it carries positions, not
  timestamps, and without timestamps nothing is spread.
- A finer regrid loses no value (`remap` keeps every cell, mapped by its centre) but
  thins the picture: one occupied cell then covers 1 of N new ones. That is why the
  reconfigure text warns about it and a coarser grid is the way out - never the
  other direction.
