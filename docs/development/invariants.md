# Invariants and known limits

Read this before changing the grid, the codec, the renderer, the crop, the
horizon export, the sampler or the store. These rules are load-bearing; the
root `AGENTS.md` only summarizes the ones a reviewer checks first.

## Invariants (do not change by accident)

- **Sun position only from astral**, never from `sun.sun` attributes: that entity
  recomputes every 2–4 minutes (`_PHASE_UPDATES`), which is too coarse for one
  degree cells. The observer uses the installation location stored in the entry;
  the setup form is prefilled from `hass.config.latitude/longitude`, and
  `hass.config.elevation` still supplies the observer height. There is no
  runtime fallback to Home Assistant's location, and an entry without stored
  coordinates fails setup.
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
  and documented as an estimate; switchable per import. Between time samples of
  at most two minutes the walk visits every grid cell the sun crosses, so a
  one-degree grid has no skipped cells near the summer noon. Each cell is visited
  at most once per hour; the import record reports `counts.lts.hours_written`,
  `counts.lts.cells_written` as accepted writes (including higher replacements
  of earlier hourly estimates) and `filled_skipped` for cells blocked by
  `fill_only` or not higher than an existing estimate. With `fill_only` off
  every touched cell is written as before.
  Estimates — the hourly arc, single hour points and the `spread_gaps` arc — fill
  **empty cells only** by default (`fill_only`): `Heatmap.add` only raises
  maxima, so a coarse estimate would otherwise lift a finer measurement and make
  the picture look stepped (the measured on the reference installation exactly
  that: a 15-minute CSV gradient turned coarse after an hourly import). Cells
  that held data before the import stay protected. Within one import, estimates
  and direct CSV samples compete by maximum in cells that were empty at
  the start: direct CSV samples with `spread_gaps` estimates, and hourly
  statistics estimates with each other, so the order of rows, days and hours
  cannot freeze a low value. Direct recorder measurements written in the same
  history import stay protected from hourly estimates. A real measurement is
  always written, whichever switch is on. A measured 0 W sample stays a dot and
  never spreads along its own arc.
  All three actions are admin-only: `import_history` because `reset_first` can
  erase data, and the two exports because they expose the heatmap.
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
  `await` (`Importer._active`), staying set until the final status notification.
  Both paths await before the task exists - the history path the recorder unit,
  the CSV path the file stat - so without the flag two callers both find no task
  and start next to each other, and an unload during the await could still
  create one. `running` covers the active import from validation through
  postprocessing, the closed flag is re-checked after the await, and the
  importer's own `reset_first` calls `runtime.reset(from_import=True)` while the
  slot is held. The status sensor reads `running`, so it stays `importing` from
  the start until the final notification after the slot is released.
- A download token is resolved to its ticket **once**, and the ticket carries
  the export's **bytes**: a newer export retires the old link, while a ticket
  already taken keeps serving exactly its own bytes. A closed importer refuses
  at the start and after its await, and the dialogs turn that into an abort,
  never into a form error on a runtime that is gone.
- `crop: auto` follows the data: a live measurement outside the current window
  refreshes it. While the window is still the full grid (a fresh entry, a reset)
  a measurement outside the stored extent does - nothing can be outside a full
  window, so the first samples would otherwise never crop the picture. A sample
  inside a cropped window also refreshes when its value raises the global
  reference enough to change the used-cell threshold, because formerly used
  cells can then fall out of the extent and the crop can shrink. Setup, import
  and reset still refresh; otherwise a sample inside the cropped window and
  extent does not, so the image is not re-rendered for nothing. Rows are
  latitude-based, so this is mostly the azimuth side. `window_details` reports
  the grid's own range when nothing is cropped - a restricted arc is not 0..360.
- Imports stay friendly to the event loop: parsing, sun positions and arc walks
  (CSV, raw history and hourly statistics) are pure planning functions that run
  in bounded executor batches (`PLAN_BUDGET`, `PLAN_BATCH_ROWS`); only the cheap
  merge into the heatmap runs on the loop. `Ingest.merge_span`/`merge_hour`
  accept an optional precomputed plan, and keep their inline path for direct
  callers. A cancelled import stops at its next executor await and discards the
  finishing batch. CSV delimiter detection reads only the first lines, and a
  start date older than ten years is clamped. Only the import asks for attributes
  (`include_attributes`); the cadence analysis reads timestamps alone. The codec
  rejects a zlib stream without its end marker (`eof`), not just a wrong length.
  A malformed store payload (list, number, non-object grid, infinite counter)
  starts empty instead of aborting the setup.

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
- Exports work on a snapshot (`Exporter.snapshot()`): the arrays are copied on
  the event loop before a worker thread renders the CSV or horizon, exactly like
  the image entity does. Download names are simple slugs (`<name>-heatmap.csv`,
  `<name>-horizon.txt`); clients resolve collisions. The download ticket carries
  the rendered bytes, so the view never re-reads anything a newer export could
  have changed.
- **Entity and store identity hang on the entry id.** `entity.unique_id()` is
  `<entry_id>_<suffix>`, the device is `(spot_of_shade, <entry_id>)` and the
  store file is `spot_of_shade.<entry_id>`. Renaming an entity (the registry
  name) is safe; changing a unique id or a suffix is not: Home Assistant
  creates the entities again under new rows, the old rows keep their entity
  ids and their history, and every dashboard or automation that references
  those ids follows the orphaned row - the store itself is keyed by the entry
  id (`data.py`) and survives. A **domain** change also moves the store file
  (`wattmap.<entry_id>` → `spot_of_shade.<entry_id>`); that is the migration
  0.2.0 was (new entries, copied stores, entity ids renamed back), never a
  small edit. The card finds its entry through the status sensor's `entry_id`
  attribute, so that attribute is part of the same contract.
- `runtime.sensor_health()` returns a `SensorHealth` enum and is the single source
  for the status sensor and the missing-sensor issue; a health change notifies the entities, otherwise the
  status would keep saying `recording` while the sensor is `unavailable`.
  Health and repair issues are also checked from the state listener when health
  or the supported unit changes, so status and issues update immediately; the
  heartbeat keeps the periodic stale check.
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
- Removing an entry stops the runtime lifecycle (`async_unload`, one-way
  `_stopped` guard) before the store is deleted. A failed-setup entry reaches the
  same remove path with a live runtime, so no listener, heartbeat or delayed save
  may recreate the store afterwards.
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
  brightest cell (`heatmap.window_reference`), otherwise cropping the noon away washes
  the evening out to grey.
- A **new entry** starts with the full grid (0–360°, −90…90°): the bounds are
  storage, not display, and a default that silently drops everything below −5°
  is a trap for a battery sensor. They are set in reconfigure only. The circle is
  anchored at the seam opposite the noon sun (`bounds.azimuth_anchor`): 0 north of
  the equator, 180 south of it, so the sun's arc never sits on both edges of the
  picture - same size either way, only the column order changes. The image side is
  the `crop` option.
- The **scaling factor is derived** (`recommended_scale`: the factor that brings
  the longer side closest to 720 px, clamped 1–20), never chosen: the old form
  printed pixel sizes for the preselected grid width while the user could pick
  another in the same submit, so the numbers could lie. The grid-width options
  show the final size and the memory (`BYTES_PER_CELL`, one signed 64-bit maxima
  array plus one unsigned 16-bit count array).
- Azimuth labels follow the entry option `labels` (`none`/`degrees`/`bearings`,
  default `degrees`), set in the options flow step "image". A server-rendered
  PNG cannot know the language of the user opening it - `image_proxy`
  authenticates the token, not the user, and `hass.config.language` is one
  value - so compass letters follow the **instance** language and digits are the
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
  One elevation per azimuth cannot express shadow or production again above the
  lowest producing cell; the file writes the lowest and a forecast reads
  "everything above is free", which is why the format is a snapshot for a forecast
  or a cross-check and the heatmap is the model. The summary reports
  `measured_sections`, `empty_sections` and `thin_sections` (the 72 sections from
  0 to 355 degrees; the closing 360 degree line is not counted).
  Remaining limits: orientation is inside the curve, a cell keeps its best moment
  (leaves leave a producing cell behind), a narrow band's percentile collapses to
  its maximum, a clear opening below 5 % of a band falls under the percentile, and
  a band is one storage row, so at 5 bins the reference may sit 5 degrees above the
  cell. A cell's representative azimuth decides its 5 degree bucket, so on a grid
  not aligned to 5 degrees an edge can move by one bucket.
- Exports are **in-memory downloads**: `export_csv` and `export_horizon` render
  bytes on a worker thread and issue a `DownloadTicket` valid for ten minutes,
  or until the config entry reloads or Home Assistant restarts.
  No export writes a file, and no export action or UI step accepts a path. The
  bytes travel with the ticket, so a newer export retires the old link while a
  ticket already taken keeps its bytes. The export actions are **admin-only**
  because they expose the heatmap.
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
  sample outside the window, outside the stored extent while the window is
  still full, or a sample that raises the reference enough to change the
  used-cell threshold. It walks the maxima once and costs a few milliseconds at
  bin 1; other measurements inside the window and extent do not trigger it.
- The counters in the store are typed (`stats.Stats`); `to_dict()` writes the
  nested import record (`counts.raw`/`counts.lts`/`counts.csv`, `window` or
  `file`/`row_times`), `at` as an ISO string and `watt` as `int`, and
  `from_dict()` must never raise - an unreadable counter may not keep the
  heatmap from loading. Old flat `last_import` records are ignored on load.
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
  standing value ("seeding") after a reset was considered and rejected (decided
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
  interval still supports (`sampling.static_recommendation`).
- The recommendation shown in the flow is the *measured* one
  (`_measured_cell_size`); the stored bin size only preselects the selector
  (`_preselected_cell_size`). Never let stored config masquerade as a measurement -
  and never the reverse: a reconfigure visit is often about a different setting
  (sensor, location, picture, crop), the grid dialog comes along, and a preselected
  recommendation would regrid the stored data on a Submit nobody meant as a change.
  The reconfigure text therefore names the grid in use as preselected; the wizard,
  where nothing is stored yet, keeps the recommendation.
- `reset()` refuses while an import runs (the import would refill the grid) and
  clears the counters together with the pixels.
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
