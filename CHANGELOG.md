# Changelog

## Unreleased

- the browser console greeting shows the card API version; a mismatch with the
  integration logs both versions and whether to update the integration or
  hard-reload a stale card script.
- the cards no longer log repeated canvas readback warnings in the browser
  console while drawing the sun marker.

## 0.5.1 (2026-12-28)

- failed setups stop their started background work and remove their listeners,
  a repaired service reloads after reconfigure, and diagnostics still work for
  services that failed before setup completed.
- store saves keep a newer scheduled snapshot when an immediate save races it,
  and removing a service waits for a running write before deleting its file.
- the status sensor reports `importing` from the start of an import until its
  final notification, and import progress stays consistent through
  postprocessing.
- cards keep retry backoff across permanent entry errors, reload after a
  reconnect even with an older request open, preserve image-token reloads after
  a stale response, skip hidden-tab debounce requests, clear Duo/Trio readings
  when cell size, lattice or location do not match, and keep sun-marker
  updates from stacking stale timers.
- exports from a reloaded service are refused, dialogs and actions show
  translated export errors, image settings changed during a reconfigure are no
  longer overwritten, and a cancelled CSV upload leaves no temporary copy
  behind; export links end on a reload or restart.
- the automatic crop now shrinks when a brighter peak raises the image's white
  point and pushes dim cells out of the measured area, a failed limit
  notification is retried on the next over-limit value, and card payloads
  refresh on title, entity id, time zone or presentation changes.

## 0.5.0 (2026-12-28)

- heatmaps now store their cells in typed arrays, cutting in-memory use per
  cell from 72 to 10 bytes.
- card reloads keep their current picture when a payload cannot be decoded,
  retry permanent entry errors with capped backoff instead of restarting on
  every state update, clear stale timers on grid or location mismatches, and
  refresh after a reconnect; detached cards do not start requests.
- a reset no longer lets the measurement spacing rule drop the next live
  change, CSV spread estimates no longer replace the last sample, and negative
  readings are consistently stored as a measured 0 W in the status summary.
- removing a failed-setup service stops its listeners and pending work before
  the stored heatmap is deleted, so a late sensor update cannot recreate the
  store.
- status and repair issues react immediately when the sensor becomes
  unavailable or missing, concurrent exports keep their link order and refuse
  to issue links after unload, limit warnings are cancelled on unload, and sun
  batch requests reject mismatched locations.
- the default brightness curve of the single, Duo and Trio cards is now
  `linear`, matching the image entity. Cards without an explicit `brightness`
  setting show the true share of the reference; `sqrt` (**Boost low values**)
  remains available.
- the sun marker is now an open ring that leaves the measured cell visible,
  larger above the horizon and smaller below it, and picks gold, amber or deep
  brown from the measured cells under the ring band; on empty background it
  follows the light or dark theme.
- the brand folder now ships only the square icon; Home Assistant falls back
  to it for logo requests, and the README shows the small icon beside the
  title. Browsers may keep the old brand image cached for a week, so a hard
  reload may be needed.

## 0.4.1 (2026-12-24)

- **Breaking:** each service now stores its installation location as a required
  value. A service without a stored location used to fall back to Home
  Assistant's current home location at runtime. That behaviour was undocumented
  and does not suit a long-term heatmap whose sun positions depend on latitude.
  Home Assistant's coordinates are still prefilled when a service is created,
  but the service's stored location stays fixed even if the home location
  changes later. Services without a stored location now fail setup with a
  clear message and must be reconfigured with a location or added again.
- the setup and reconfigure step is now called **Location** / **Standort**,
  describing the stored installation location and Home Assistant's setup
  prefill; missing-sensor repair text and Duo/Trio location-mismatch messages
  reference the current steps.
- CSV import start failures are distinguished from unreadable files, and
  invalid start dates refer to the current time instead of a nonexistent end
  date; English card readings use **Maximum here**, German elevation wording
  uses **Höhenwinkel ab**, and the German CSV import notification has clearer
  wording.
- English UI copy uses system and solar-panel terms instead of **array**, and
  documentation uses the settled **compass letters** wording; explanations of
  full-grid cropping, 0 W rendering, outlier removal, and measurement range
  are clearer.
- the 0.3.0 changelog entry now lists all three automation actions accurately,
  and the Trio card documentation now includes a screenshot.

## 0.4.0 (2026-12-23)

- the June and December solstice curves stay readable over measured cells in
  the cards, and the card docs note that they show the daylight arc while the
  day's path continues below the horizon
- **Spot of Shade Trio** (experimental, marked **Experiment** in the editor), a
  separate Lovelace card that overlays three services in one heatmap. Each cell
  shows only the dominant channel against that channel's own reference, with a
  fixed Okabe-Ito palette, per-channel readings and a tooltip listing all three
  channels; statistics are off by default, the editor shows an Experiment badge
  with the experimental note, and the card checks cell size, grid and location
  across all three services. Stored data is unchanged; the card API version
  moves to 4.
- the duo and trio cards share one sun-position request per marker update, and
  the marker update interval of all cards follows the card resolution between
  one and five minutes instead of a fixed minute
- azimuth labels thin out in narrow cards, show all eight compass directions
  when they fit and fall back to the four cardinal directions in very narrow
  cards
- user-facing numbers drop decimal fractions: card tooltips show whole-degree
  positions, notifications round seconds and watts, grid labels show whole MB
  or KB, entry locations are stored rounded to five decimals, and diagnostics
  show locations rounded to two decimals
- **Spot of Shade Duo**, a separate Lovelace card that overlays two services
  in one heatmap with additive colours, per-channel statistics, live readings
  at the current sun position and a combined tooltip. The services stay
  independent and the stored data is unchanged; the card checks that both use
  the same cell size, grid and location.
- the day's sun path uses a thin difference-blended line so it stays readable
  on dark and light cells without covering them, and the sun marker keeps a
  background-filled ring below the horizon so it stays visible on bright cells
- a sensor helper for solar power used directly in the house, including the
  cap at house consumption during export and the standby threshold

## 0.3.0 (2026-12-21)

First public release. Earlier builds 0.1.0–0.2.0 were private pre-releases and
are superseded by this release.

- a grey-scale heatmap per power sensor: every measurement lands in a cell for
  the sun's azimuth and elevation, and each cell keeps its highest value. Use
  one service per PV string, panel, forecast or other power sensor; the
  integration also serves a standard `image` entity and an interactive
  Lovelace card without adding a dashboard resource
- the card shows hover details, four palettes, the current sun position, the
  day's arc and the June/December solstice paths, optional readings for the
  latest value and stored maximum, and has a visual editor
- setup and settings in the UI: a 1–5° grid with a recommendation from the
  sensor's real update interval, bounds and crop, labels as degrees or compass
  letters, and separate settings per service
- history imports from the recorder, hourly long-term statistics and CSV files,
  with optional spreading of hourly values along the sun's arc and gap filling
  between CSV samples; large imports run in the background and keep Home
  Assistant responsive
- CSV and production-onset horizon exports through ten-minute download links,
  with adjustable band-share and peak-floor thresholds; the history import and
  the two export actions are available for automations and are admin-only, and
  data reset is an entry in the service's settings menu
- diagnostics and reliability: compact status sensor, diagnostics download with
  import record and bounds suggestion, repair issues for missing or silent
  sensors, a warning above the configured upper limit, and a store that rejects
  values above 4.29 GW
- English and German UI, Home Assistant 2026.11 or newer, and no extra
  dependencies beyond Home Assistant
