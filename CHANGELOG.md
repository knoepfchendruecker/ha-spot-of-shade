# Changelog

## 0.4.1 (2026-12-24)

- **Breaking:** each service now stores its installation location as a required
  value. A service without a stored location used to fall back to Home
  Assistant's current home location at runtime. That behavior was undocumented
  and does not fit a long-term heatmap whose sun positions depend on latitude.
  Home Assistant's coordinates are still prefilled when a service is created,
  but the saved copy no longer moves with later home-location changes. Services
  without a stored location now fail setup with a clear message and must be
  reconfigured with a location or added again.
- the setup and reconfigure location step is now called Location/Standort and
  describes only the stored installation location and Home Assistant's prefill;
  missing-sensor and Duo/Trio location hints point to the current steps
- user-facing copy and documentation are clearer and more consistent: CSV
  import start failures are distinguished from unreadable files, an invalid
  start date refers to the current time instead of a nonexistent end date, card
  readings use "Maximum here", the German elevation label and elevation
  alignment hints use "Höhenwinkel ab", crop wording uses the full grid, and
  0 W rendering, outlier removal and measurement-range documentation are
  clearer
- English UI wording uses system/solar-panel terms instead of "array", compass
  labels use "compass letters", the German CSV import notification reads
  naturally, and the 0.3.0 changelog entry lists the three automation actions
  accurately; Trio card screenshots use real Chronograf data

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
