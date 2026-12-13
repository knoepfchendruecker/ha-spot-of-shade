# Changelog

## Unreleased

- the integration now serves an interactive Lovelace card from
  `/spot_of_shade/spot-of-shade-card.js`: canvas heatmap with four palettes,
  hover/tap details, the day's sun path and current position, the
  June/December solstice band, and a visual editor. It reads the arrays over
  the new read-only WebSocket API (`CARD_API_VERSION = 1`) and enforces the
  user's entity read permission; the PNG keeps its role for notifications,
  the app and the watch

- the *labels* option now says that the compass letters follow the installation's
  language, not the profile's, and the selector no longer shows the letters of the
  profile language

- the card annotates the current sun position with the latest value of the source
  sensor and the stored maximum there (`readings: none | latest | max | both`, on by
  default), with a numbers line that also shows when the legend is hidden; a live
  value above the entry's `max_power` is drawn hollow

## 0.2.0 (2026-12-06)

- **breaking:** the integration is now **Spot of Shade**. The domain changes from
  `wattmap` to `spot_of_shade`, so the actions, the entity and device registry
  entries, the HTTP export URL, the store file and the `/config` data folder all
  move with it; configuration entries are not migrated

- the status sensor carries the configuration entry's `entry_id` as an attribute,
  so a card can find the right entry without guessing entity IDs

- the brand folder has a wordmark logo again: `logo.png` and `logo@2x.png` put
  "Spot of Shade" under the house motif

- the texts and the README got a full review pass: the action examples put
  `response_variable` at the action level instead of inside `data`, Configure and
  Reconfigure are no longer mixed up, the crop help stops promising that an
  empty field resets the frame or that a seam-crossing frame stays whole, the
  auto fallback names the PV case, the import notification says "outside the
  grid" instead of "night values", the stale repair says "has not reported", the
  horizon error speaks of production, the CSV error names all three accepted shapes,
  and the 720 px/20× figures come from the constants as placeholders. Dead
  error keys under the options flow are gone

- the recommendation's p95 used `round()`, which picks one rank too low at 30,
  70, 110 ... values (round(28.5) is 28) and can hide a jump near the tail. The
  percentile is nearest-rank now, so a slow sensor is not recommended a grid
  finer than its data supports

- an analysis that changes the crop after setup now republishes the image; the
  browser kept the pre-analysis frame because the window changed without a
  pixel and the image token did not move

- an initial import that cannot start (no recorder, a bad range) tells the user
  with a notification instead of leaving only a log line; the wizard promised
  the import

- the options form rejects an inverted elevation crop instead of silently
  showing the full height again, and a failed upload copy no longer leaves half
  a file behind; the CSV start check stats the file in the executor

- German dialog and notification numbers use a decimal comma (14,0°, 4,7 MB,
  3,5 s) instead of a decimal point

- the failed-import notification carries the exception text as its body instead
  of pushing a whole translated sentence through a `{error}` placeholder

- a value that already sits in the sensor at setup or after a reset is no longer
  recorded as a measurement; only the next real change counts. A restored or
  republished value carries a fresh timestamp at startup, so taking it put
  an old value at the current sun

- `crop: auto` follows the data from the full window too. A new entry and a reset
  start with the whole grid, and nothing can lie outside it, so the first live
  samples never cropped the picture until a reload or an import; a sample outside
  the stored extent now refreshes the window

- a download link keeps the file it was issued for. The ticket carries the bytes
  instead of the path, so exporting again to the same fixed `path` no longer
  changes what an old link returns

- the two resolution dialogs are shorter - one paragraph for the grid, one for
  what changing it does - and they name how many values the recommendation rests
  on: below twenty it is called a rough guess. The sentence about a new entry
  starting with the full range moved to the bounds step, where it belongs

- the cadence analysis measures slow sensors now. A gap longer than 30 minutes
  was discarded, so an hourly forecast sensor had no median and no jump at all,
  and the dialog recommended 1° - the opposite of the rule of thumb. The median
  uses every gap, and the jump percentile counts gaps near the typical interval
  (30 minutes to six hours around twice the median): a longer one is a silence,
  and beyond six hours the endpoint distance is no longer what the sun travelled.
  Fewer than three pairs fall back to the rule of thumb on the median; fewer than
  twenty values still give a cadence, only the coverage simulation needs that many

- the scale is derived from the **longer side** of the grid and aims at 720 px
  instead of the old 500×250 pair, and the cap rose from 10× to 20×. Every grid
  width now renders about the same size (within a few pixels), so a coarser bin
  no longer shrinks the picture; the height follows the elevation range. Stored
  entries keep their factor until they are reconfigured

- the azimuth labels now appear on both sides of a wrapping window. A southern
  entry (or any crop that crosses the grid's seam) showed ticks at 270–330
  degrees without numbers: the renderer walked absolute azimuths from 0 upwards
  and its right-edge guard dropped every label that sat left of one already drawn

- the README explains signed sensors: a negative value is stored as a measured
  `0 W` cell, and a template sensor (`max(0, -(states(...) | float(0)))`) gives a
  single-direction map for a battery that reports charge and discharge in one
  value

- a new entry south of the equator starts its full-circle grid at south, so the
  sun's arc sits in the middle of the picture instead of on both edges. The grid
  keeps its size - only the column order changes; north of the equator the
  default stays 0/360

- the stale-sensor repair is a **warning** now, and the sensor step asks how long
  a source may stay silent: `3 days` (default), `1 day`, `1 week`, `2 weeks` or
  `never`. A battery that idles or a dark spell can leave a sensor quiet for days,
  and the old 24-hour threshold fired on ordinary winter days

- the status sensor's `empty` state now reads **Waiting for first data** (German:
  *Wartet auf erste Daten*), and the message after a reset says that the map starts
  over with the next value of the sensor. Only values that change become
  measurements, so a sensor that keeps its value leaves the map empty by design
  until the first real update - a value that is already there, or one that a poll
  repeats (a plateau), is not taken

- the suites cover **more than 95 % of every module** (98 % overall). New unit
  tests reach the recorder helpers, the store's damaged payloads, the flow aborts
  and the import error paths; `scripts/coverage.sh` reproduces the per-module
  table, still as a view rather than a gate
- `mypy --strict` is clean and runs in `scripts/check.sh`. The flows and services
  import `probatio` (Home Assistant's voluptuous) so the schema types match what
  the framework expects; `astral` is the only untyped import and is exempted

- `sensor_missing` is checked only after Home Assistant has started. The runtime
  is set up while other integrations (MQTT discovery among them) still load their
  entities, so a source that appeared a second later raised a repair the next
  heartbeat deleted again. The setup now waits for
  `EVENT_HOMEASSISTANT_STARTED`; a reload while Home Assistant is running still
  reports at once

## 0.1.26 (2026-11-29)

- the download links in the CSV and horizon dialogs are HTML anchors with
  `target="_blank"`. The frontend intercepts clicks on same-origin links without a
  target and routes them inside the app, so both links landed on the dashboard and
  only "Save as" fetched the file. The link stays absolute; the target is what
  opts out of the router. File names and paths in the message are escaped, so a
  `day_1.csv` no longer turns into italics

## 0.1.25 (2026-11-29)

- the settings menu is called **WattMap settings** and its description mentions the
  image options; the entry **Image** is now **Adjust image**, like the other
  entries (German: WattMap-Einstellungen, Bild anpassen)
- **Export horizon** is downloadable: the action returns a `url`, the dialog shows
  a ten-minute link, and the download view serves `.txt` as `text/plain` instead of
  pretending it is a CSV
- the horizon dialog names the thresholds it uses (band share 25 %, peak floor
  10 %, taken from the constants) and links the actions in the README
- a download name that carries a quote or a control character is cleaned for the
  response header; the file on disk keeps its name
- the `export_horizon` field labels are short names with proper descriptions; the
  long text had been in the label, and `wattmap/exports/<name>-horizon.txt` made
  the frontend report UNCLOSED_TAG. The compare field now says it expects a
  `horizon.txt` (azimuth/elevation per line) and rounds half degrees like the
  grid (180.5 is bucket 181, not 180)

## 0.1.24 (2026-11-29)

- every action takes the entry from a **dropdown of the WattMap services**
  (`config_entry` selector) instead of a free-text field that expected an entry
  id; the fields have names and descriptions in the Developer Tools
- `export_csv` takes an optional `path`. Without it the file keeps the timestamped
  name and the ten-minute download link; with it the export writes exactly there
  and replaces the file, so an automation reads a fixed name instead of the
  response. Because the caller can now name the file, the action is admin-only
  like the other four
- the settings menu has an **Export horizon** entry: one click writes
  `wattmap/exports/<name>-horizon.txt` and reports the path and the buckets. The
  thresholds and `compare` stay on the action
- the wizard says one service per image: a sensor that sums the strings shows the
  whole array, and one sensor may feed several services with different grids,
  crops or scales
- documentation corrections: the picture *aims* at 500 px and the integer factor
  can overshoot (3° = 600 px, 1° = 720); compass letters are German (O) or English,
  nothing else; a finer grid leaves gaps and a coarser one loses detail, with the
  long term statistics as the refill; the export and horizon file names, the
  uint32 ceiling of a cell and the saturated counter; cloud latency shifts the
  band along the sun's path, not simply westward; the JSON diagnostics carry no
  elevation, and the sun angle depends on latitude and longitude only

## 0.1.23 (2026-11-29)

- the five services are registered in `async_setup`, not per entry, so a call is
  answered even while no entry is loaded; `CONFIG_SCHEMA` says the integration is
  set up from the UI only
- an invalid stored configuration raises `ConfigEntryError` instead of failing
  setup silently, so Home Assistant reports it as a setup error
- the log gets one line when the power sensor is missing or unavailable and one
  when it is back, instead of only the status sensor carrying it
- the diagnostics round latitude and longitude to two decimals (about a
  kilometre) in both copies: the effective location and the one in the config
- the status icon comes from `icons.json` instead of code

## 0.1.22 (2026-11-26)

- the entry is registered as a **service** (`DeviceEntryType.SERVICE`) instead of a
  device: it groups a PV system, and the dialog already calls it one
- the English UI says **Image** where it said Picture (German keeps "Bild"), and the
  `export_csv` service returns an absolute `url` - the dialog link already was one
- the peak floor keeps **10 %**, and the docs say what it does and does not do: it
  trims the faintest cells, and on a bifacial array the rear side produces real
  light at low sun (east at sunrise, the cells at 1-7 degrees are reached only from
  October to March), while the west at 270-290 and 1-5 holds the gap under the trees,
  reached from March to September. The export is a production onset, not the
  front-side silhouette, so a low east is honest, and a directional floor was
  rejected (a panel orientation is ambiguous to ask for). A test keeps a 15 % cell
  alive at the default and shows what 20 % would cost

## 0.1.20 (2026-11-26)

- a new icon, made from an illustration generated with Google Gemini and cut out in
  GIMP: `icon.png` (256²) and `icon@2x.png` (512²), PNG with transparency. Home
  Assistant serves it for the integration since 2026.3 and the Marketplace reads it
  from the repository before an install
- `scripts/make_brand.py` is gone: it drew the old motifs with the PNG writer and
  would have overwritten the new files on its next run. The brand images are crafted
  assets now, and the sizes stay the contract
- `logo.png` keeps the earlier motif on purpose: the wordmark belongs to the pending
  rename and lands with it, so no asset ships a name that is about to change

## 0.1.19 (2026-11-26)

A full-code review found a set of hardening gaps. This closes the ones that can
corrupt data or make the integration look broken:

- an unsupported unit is refused instead of being read as watts: a sensor that
  switched to MW would have stored 1.2 MW as 1.2 W, and maxima never decay. The
  statistics-metadata fallback is validated the same way, and raw history converts
  every row with the unit it was recorded with instead of today's factor. A sensor
  stuck on an unusable unit raises an `unsupported_unit` repair issue (and clears
  it when watts come back) instead of looking healthy while recording nothing
- the import slot is taken before the first `await`. Two history imports (or a CSV
  next to one) could pass the guard while the sensor unit was being resolved and
  then run at the same time, resetting each other's data
- a malformed store payload (a list, a number, a non-object grid, an infinite
  counter) starts with an empty heatmap instead of aborting the setup
- the download view validates the token and reads the file through the same
  ticket, so a second export cannot serve its file to the old url
- `window_details` reports a restricted grid (300..60) instead of 0..360, and an
  hour with raw data no longer falls back to the hourly statistics when that raw
  value is out of bounds or over the limit
- the raw import yields to the event loop every 2000 rows, CSV delimiter detection
  reads only the first lines instead of every line, an ancient start date is
  clamped to ten years, the codec bounds decompression before allocating and
  rejects a stream without its end marker, and the heatmap clamps maxima at
  ingestion to what the storage format can hold. The cadence analysis reads
  timestamps only, not attributes
- the import dialogs abort cleanly when the entry disappears while the unit is
  resolved, and clean up the upload through the runtime they captured; the service
  error carries the entry id its translation needs
- the `unsupported_unit` issue follows a second unusable unit instead of keeping
  the first, and a missing sensor clears it (the missing issue covers that case)
- the crop gate compares the rounded maximum the measurement actually stored, so a
  sample that rounds up to the noise threshold is not skipped
- the lint gate asks for more than pyflakes now: line length, bugbear, simplifications,
  pyupgrade, stale `noqa`s, unnecessary `int(round())`, blocking path calls in async
  code (with a per-file ignore for fixture reads in tests). The rule set lives in
  `pyproject.toml`, and the cleanup it found is part of this release
- `export_csv` declares its response as optional, like the horizon service
- crop: auto follows the data: a live measurement outside the window refreshes it,
  before the listeners are notified so the status sensor publishes the new window;
  a measurement inside the window, or one too dim to change the measured extent,
  does not touch it
- the branch also carries 0.1.18 (two exports in one second are two files), because
  the ticket binding is only complete with filenames that cannot collide

## 0.1.18 (2026-11-26)

- two CSV exports of the same entry within one second no longer overwrite each
  other. The file name carried only a second-resolution stamp, so the second export
  wrote to the same path and the first snapshot was gone for a caller that kept its
  path. The name now ends with a short random suffix, and a test freezes the clock
  to pin it

## 0.1.17 (2026-11-24)

- the CSV export message links the file by its **name** and through an absolute
  URL. The relative `/api/...` link was caught by the frontend router, so a click
  landed on the dashboard and only "Save as" on the context menu got the file
- a finished import publishes its picture at once. The 30 second throttle exists
  so a running import does not make the browser refetch the PNG for every merged
  value; it now stops applying when the import ends, instead of holding the result
  back for up to half a minute (a partly merged picture was easy to mistake for
  the result)
- **fill empty cells only** (`fill_only`, on by default) keeps both estimates - the
  hourly arc and the `spread_gaps` arc - out of cells that already hold data.
  Maxima only grow, so a coarse estimate could not lower a measurement but could
  raise one: a fine CSV gradient turned stepped after importing the hourly
  statistics. Measurements are still written as before; the switch restores the old
  behaviour for both import services and both dialogs
- the grid step now says what the *direction* does: a finer grid loses nothing but
  spreads the stored cells over more of them (5° → 1°: 1 of 25), so the picture gets
  dotted; a coarser grid merges cells and takes the maximum, which is the way out
  of a grid that is too fine
- a brand test reads the four PNG headers and pins the sizes Home Assistant expects
  (256 icon, 512 logo, each doubled variant), and `AGENTS.md` records the language
  rule: German inside Home Assistant, English in the product and on GitHub

## 0.1.16 (2026-11-24)

- the bounds dialog prints a suggestion and leaves the stored values in the fields.
  Both are correct, and it read as though the fields were supposed to hold the
  suggestion; a parenthetical now says they keep what the service uses, and that the
  suggestion only says what the measurements would allow


## 0.1.15 (2026-11-24)

- the reconfigure dialog said the recommendation was preselected while the grid in
  use was: two sentences that contradict each other whenever they differ. The text
  now names the grid in use, which is what the selector shows - a submit that
  changes nothing must not regrid a running installation
- both flows pin their preselection: a new service starts with the measured
  recommendation (there is no stored grid to keep), a reconfigure with the stored
  one - a reconfigure visit is often about a different setting, and a new grid would
  be applied by a Submit nobody meant as a grid change
- two smaller things the review found: `{stored_bin}` is only filled for the step
  whose text uses it (a future step routed through the same helper would have
  reached for a reconfigure entry that may not exist), and the preselection falls
  back to the stored grid instead of the recommendation when the entry's data
  somehow lacks the key, so prose and selector cannot drift apart



## 0.1.14 (2026-11-24)

Nothing changes at runtime; this is about not repeating the mistakes.

- `tests/test_contracts.py` reads the source: every field a flow step reads has to be
  declared in that step's schema, every key a service handler reads in its schema,
  and every field of both has to carry a label and a description in all three
  language files. A field renders as its raw key when the text is missing - and a
  browser that still holds an old translation bundle looks exactly the same, which is
  how a toggle appeared as `spread_gaps` for a while; the test pins the file side,
  and a note in AGENTS.md says a hard reload is the other half. The two blockers this
  project had - a dead `spread_hours` toggle and a service default
  nobody received - were both of that shape, and both passed every behavioural test
  because the code ran and quietly read nothing
- `scripts/check.sh` runs both suites, ruff and the whitespace check in one command
- the horizon answer's key set is pinned, with and without a comparison, and its
  `reason` vocabulary is asserted - a renamed field is an interface change, not a
  refactor
- `requirements_test.txt` carries `pytest-cov`: coverage is a view on which branches
  a change left unrun, not a target
- `pyproject.toml` no longer carries a `[project]` table. Its `version` sat at 0.1.0
  for fourteen releases because nothing reads it - Home Assistant and HACS read
  `manifest.json`, which is now the only place a version is written. The package was
  never installable either (no build backend; the tests import through
  `pythonpath`)


## 0.1.13 (2026-11-24)

- **CSV import accepts `timestamp, watt`**: the sun position is computed from the
  moment, so a one-column export from a time series database is enough. Exporting a
  second column from InfluxDB is where it gets awkward - a `mean()` across azimuth,
  elevation and watt is a meaningless number, and grouping over two columns is not
  something a query gives for free
- timestamps are read as ISO 8601 (with `Z`, an offset, or nine fractional digits)
  or as an epoch in seconds, milliseconds, microseconds or nanoseconds; a timestamp
  without a zone is UTC, which is what such an export writes
- a timestamp in front of the triple is kept as the sample's time instead of being
  ignored, so `last_sample` and the import record carry the real moment
- the import record says how many rows had their position derived
  (`last_import.derived_samples`)
- **an option fills the gaps between samples** (`spread_gaps`, off by default): a
  timestamped value covers the arc up to the next one, at most an hour and only
  above the horizon. Without it, hourly exports stay dots; dense five-minute data
  is unaffected either way
- a row of `timestamp, azimuth, elevation` (the watt missing) or one ordered
  `timestamp, watt, azimuth, elevation` is dropped instead of being read as a watt
  value or as a position - a truncated export line would otherwise merge three
  wrong numbers. An impossible azimuth or elevation (420 / 95) is dropped at the
  same place now, so it no longer appears in the report's `outside` count
- `last_import.derived_samples` and `spread_cells` survive a restart, and the CSV
  record publishes the latter; the last row's counters are no longer taken before
  that row was merged
- the "spread hourly values" help no longer calls the bright band a *ridge* (in
  German *Grat*) and no longer claims "one dot every fifth cell", which was only
  true at 3-degree bins. One sentence, same in the wizard, the options and the
  service field, and it now says that the switch only affects values from long
  term statistics - without them it does nothing, which sat right under a toggle
  that made it look as if it applied to the raw values too

## 0.1.12 (2026-11-24)

- the diagnostics download carries the crop window (`window`) and the bounds
  suggestion (`suggestion`). "The picture is not cut" and "why does it propose -90"
  were the first questions this integration had to answer, and both are already in
  memory - a support file that cannot answer them costs a round trip
- the **crop mode** and its manual bounds are in the file as well. The window alone
  answers "where is the picture cut", not "why": auto, sun and manual are entry
  options, and nothing else in the payload revealed them
- the **measured box** behind the suggestion is in the file (`extent`): without it
  "why mixed", "why this floor" and "why cropped" cannot be checked, only guessed
- the **location the sun path was computed for** is named, with `source: entry|home`:
  an entry without its own coordinates still gets a suggestion, from Home
  Assistant's, and the file has to say which one
- the docstring says what the file is for and that it names the location, so it is
  not pasted into a public issue unchanged


## 0.1.11 (2026-11-24)

- a cell must now also clear a share of the array's own best cell (`peak`, default
  10 %). That is what keeps **back light** out: a bifacial panel with the sun just
  above the horizon produces a few percent from the back, and in a band an
  obstacle shades completely the band's own best cell *is* that back light - the
  relative test alone cannot reject it. On the balcony it is the east: production
  at 0-7 degrees against a wall of 63-85 degrees. Above roughly 15 % the floor
  starts to reject unshaded low sun, so the range is a ceiling as much as a lever
- `deviations()` says which way the curves differ instead of calling everything
  `obstacle`: `thin` (no evidence), `below` (production under the given obstacle)
  and `above` (an obstacle where the given horizon is open)
- the anchor of the peak floor is the 95th percentile *of the band references*: the
  bands near the top of the sun's arc hold only a few cells, and there the per-band
  percentile collapses to the maximum - a spike up there would have raised the
  floor for the whole map, the same hazard one level down
- `peak` tops out at 30 %: past roughly 15 % the floor rejects unshaded low sun, and
  the file comes out as "never" everywhere
- the summary counts `notched_buckets`: azimuths where production rises, drops
  into shadow and comes back. At about 280 degrees the sun shines under the trees
  onto a panel near the ground, which a horizon file cannot express - one elevation
  per azimuth writes the lowest, and a forecast reads "everything above is free"


## 0.1.10 (2026-11-24)

- the threshold is a share of the brightest cell in the **same elevation band**, not
  of the whole map. Clear sky at 10 degrees is about a third of clear sky at noon,
  so one global share either let the diffuse floor through at low elevations or
  lifted unshaded cells out of reach there: the first real run flipped four eastern
  buckets to "never" at 20-25 % while the south followed the panorama. Against the
  band the share means the same thing at every height, so the default is 25 %
  (direct sunlight) and 3 % stays the onset
- a small absolute floor (2 % of the map's best cell) remains: a band that carries
  nothing but noise must not be its own reference and declare production
- a band's reference ignores its brightest 5 %, so one stuck spike - maxima are
  monotone - cannot lift the whole band out of reach
- the service *schema* default carries the new number: it injects the value before
  the handler runs, so the old 3 there meant every call without `share` - a
  forecast script, an automation - still got the onset curve. A test now pins both
  service defaults against `services.yaml`, which is what the UI prefills
- 25 % is derived, not yet calibrated against a panorama: at the threshold an
  unshaded but off-facing low band can sit at the edge, so a "never" in the east
  at 10-15 degrees is more likely orientation than an obstacle. The first compare
  run on the instance is what settles the number
- the noise floor is 2 % of the **median band reference** instead of 2 % of the
  map's brightest cell: that one is a raw maximum, so a single spike raised the
  threshold for bands it never touched, which is what the percentile was there to
  prevent
- a direction the grid never covered is reported as `thin`, not as an obstacle -
  a partial arc said nothing about the north, and `reason: "obstacle"` claimed it
  had surveyed it
- a `compare` file is parsed and checked before the target is replaced, and a file
  without a single shared azimuth is an error instead of perfect agreement. A
  non-finite elevation in it (1e309, nan) no longer aborts the whole read
- a cell exactly on the threshold counts: 7 % of 100 W lands a hair above 7 in
  floating point, and that turned a 7 W cell into "not producing"
- the test counts in the developer docs were three rounds stale


## 0.1.9 (2026-11-23)

- the horizon export never reports an elevation below 0: a panel produces a little
  below the geometric horizon, and "-1 degrees" is not an obstacle a forecast can
  use
- the comparison ignores directions where both horizons sit above the sun's own
  maximum: "90" and "85" mean the same thing there, and reporting them as a
  disagreement only produced noise (the first real run had 70 deviations, 20 of
  them from that alone)
- the documentation now says what the curve really is - a production onset, not a
  horizon - and recommends `share: 15` for a curve that follows direct sunlight
  instead of the diffuse floor. Both are consequences of the first real run, which
  sat 10-20 degrees below a panorama of the same site
- the picture step no longer claims the heatmap "shows the sun path": it now says
  which mode keeps the whole grid and which shows only the astronomical day
- a forecast sensor is no longer "mixed": twilight (down to -10°) produces for
  every array, so only power deeper than that counts as night. With the new full
  grid this misclassified every forecast that reports a little after sunset
- the crop no longer depends on that classification: a sensor whose box covers
  the sun path is cropped to it, a thin PV box gets the sun path, everything else
  keeps the full azimuth. A short night arc keeps it too - a battery discharging
  into the evening reports over the north, where the sun path crop would hide it
- only a sensor that produced above the horizon at least once is a PV sensor: a
  battery that runs empty before it gets dark no longer passes as a panel
- the bounds proposal on the full default grid no longer offers -90 degrees: for a
  PV sensor it follows the data down, but at least to the night level and never
  below the grid's own bottom. The forecast that triggered all of this is proposed
  -11 degrees of frame instead of 90

## 0.1.8 (2026-11-23)

- a new service starts with the full grid (0–360°, −90…90°) and the bounds move to
  reconfigure: they only decide what is stored, and the default `-5°` silently
  dropped every night measurement of a battery sensor. The location step is now
  prefilled, so what the form shows is what the service stores
- the image scaling is derived from the grid instead of chosen: the old form
  printed sizes for the preselected bin while another bin could be picked in the
  same submit. Bin options show the final size and the memory they cost
- the cadence analysis measures intervals and sun movement from *every* sensor
  update, not only those inside the grid - a battery reports at night and used to
  lose its whole cadence
- import notifications name the service in the title instead of the body

## 0.1.7 (2026-11-23)

- `wattmap.export_horizon`: estimate the apparent horizon from the measurements
  and write it as `azimuth<TAB>elevation` per 5°, ready for a forecast that reads
  a horizon file. `path` chooses where it lands (written atomically, so a reader
  never sees half a file), `compare` diffs it against an existing horizon and
  names the reason for each difference, `share` raises the production threshold
  for sites where leaves matter. The service needs an administrator, because it
  writes a file whose path the caller names inside the config folder

## 0.1.6 (2026-11-23)

- the status sensor reports `window`: which part of the grid the picture shows,
  in degrees and cells, so a crop can be checked without looking at the image
- the setup wizard asks how the picture should look (labels and crop mode) before
  the import step. No data exists yet at that point, so the crop shows the sun
  path until the first import arrives; both settings stay changeable in the
  entry's options

## 0.1.5 (2026-11-23)

- the sun path is mirrored south of the equator: there it runs over north, and the
  suggestion and the crop had been using the northern arc (180° off). No effect on
  the entries here, but the fix makes the recommendation correct everywhere
- `crop: sun` shows the astronomical day - the sun path from the horizon to its
  top - whatever the sensor reports, for anyone who does not want the night band

## 0.1.4 (2026-11-23)

- the picture can be cropped to the measured area (options step "Picture"): `auto`
  follows the measurements, `off` shows the whole grid, `manual` takes four
  numbers. The crop is presentation only - the stored data is untouched, and a
  larger window brings back what was trimmed
- `auto` keeps the sun path when the measurements cover less than 40 % of it, so a
  fresh winter install is not cropped to a sliver; night sensors are never cropped

## 0.1.3 (2026-11-23)

- the bounds suggestion keeps a full circle whole: padding turned "0 to 360"
  into a six degree sliver over north for a sensor that reports all night

## 0.1.2 (2026-11-23)

- azimuth ticks can be labelled: no label, degrees every 30°, or compass
  letters every 45° (option "Picture" in the entry's options). The letters
  follow the system language, because the image is rendered once for all users
  and degrees are the language-neutral default
- the image has a 3 px frame band with azimuth ticks every 30° and a dashed
  horizon line at 0°, so the picture keeps a visible edge on a white dashboard
  and the point where the sun sets is readable. The horizon only paints pixels
  without a measurement and the band is a pixel width, so both stay 1 px thin
  at every scale
- the bounds step suggests an azimuth arc and a lowest elevation, derived from
  the annual sun path and from the measurements; the status sensor publishes
  the same suggestion as `suggestion`. Sensors that report power below the
  horizon (battery, inverter) keep their measured range instead of the sun path.
- internal: the counters next to the heatmap are typed (`Stats`, `SampleRecord`,
  `ImportRecord`); the stored file keeps the same shape. A damaged counter now
  degrades to its default instead of being able to block the heatmap.
- internal: the module layout follows the jobs - services, imports, export and
  recorder access each have their own file; behaviour and stored data unchanged.

## 0.1.1 (2026-11-23)

- a sensor that keeps reporting the same value is no longer counted as silent:
  liveness follows the sensor's reports instead of its value changes, so a
  24 h plateau no longer raises a false "sensor silent" repair issue
- internal cleanups with no behaviour change: one sampler object for the four
  timestamps, imports get a small `Ingest` value instead of the runtime, the
  runtime is resolved through the config entry instead of a second registry,
  and the storage payload is compressed off the event loop

## 0.1.0 (2026-11-22)

First release.

- grey-scale heatmap of a power sensor over the sun's azimuth and elevation,
  one config entry per PV system
- configurable bounds (azimuth arc including wrap over north, lower elevation
  bound), bin size 1–5° and image scaling 1–10x
- bin size recommendation measured from the sensor's real update cadence in the
  recorder
- history import from recorder states, hourly long term statistics and CSV, all
  merged by maximum; hourly values can be spread along the hour's sun path so a
  coarse statistics series produces a continuous ridge instead of dots
- CSV export that also offers a ten-minute download link, reset, and one service
  per action for automations
- the power sensor picker only lists power sensors, the status sensor reports a
  state (`recording`, `importing`, `empty`, `sensor_missing`, `sensor_unavailable`)
  instead of a bare number, and the image scale goes up to 10x with the pixel size
  printed next to every option
- the import services (`wattmap.import_history`, `wattmap.import_csv`) and
  `wattmap.reset` are admin-only; the history import takes a mandatory start date
  and both import steps can delete existing data first
- repair issues when the power sensor disappears or falls silent
- German and English UI, dependency-free PNG rendering
