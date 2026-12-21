# Changelog

## Unreleased

- the settings and reconfigure dialogs name the service they apply to: form
  titles start with it, the options menu leads with it in the description, and
  import, reset and reconfigure copy plus success and abort messages name it.
  With several services, an import, export or reset can be matched to the
  service without guessing which settings menu was opened

- German copy uses "Zelle" consistently, says "Import läuft" while importing,
  names the Heatmap after reset, labels dates "Startdatum" and aligns action
  labels with the options dialogs. The band-share help states its purpose, and
  the resolution and measurement-range descriptions are shorter and split into
  paragraphs in both languages. The resolution dialog also explains that a cell
  is the heatmap's logical pixel and may render as several screen pixels

- **breaking:** exports are downloads only. The settings menu and the
  `export_csv` and `export_horizon` actions return a ten-minute download link
  and never write a file; `path` and `compare` are gone, and the actions no
  longer return a path. The horizon dialog and action take the same `band_share`
  and `peak_floor` thresholds, shown as sliders in the UI. To save an export,
  fetch its link with a client such as Home Assistant's Downloader integration
  (a separate integration the user has to add and configure). Downloads are
  named `<service>-heatmap.csv` and `<service>-horizon.txt`; collisions are the
  client's job. Both actions return `url` and `filename`; `export_horizon` also
  reports `measured_sections`, `empty_sections` and `thin_sections`, and the
  result dialog names sections with little data below the reported value. The
  former `notched_*` fields are removed. Existing files under
  `/config/spot_of_shade/` are not touched.

- **breaking:** the path-based `import_csv` action and the `reset` action are
  removed. CSV import remains available as a browser upload in the settings
  menu, and reset remains there with its confirmation. An uploaded CSV is
  copied to the process temp directory and removed in every outcome, so no copy
  is kept under `/config`.

- the integration registers the Lovelace card module with the frontend
  automatically, so no dashboard resource has to be added. The module is served
  with `Cache-Control: no-cache` and ETag/Last-Modified revalidation instead of
  a 31-day browser cache, so card updates arrive on a normal reload

- large CSV, recorder-history and spread imports compute their sun positions and
  arc geometry in short executor batches instead of on the event loop, so Home
  Assistant's websocket and the frontend stay responsive while an import runs;
  the solar position is computed once per timestamp instead of twice, roughly
  halving the CSV planning work

- spread arcs from CSV timestamps and hourly statistics visit every grid cell the
  sun crosses between short time samples, up to the one-hour gap limit, instead
  of skipping cells near the summer noon on a one-degree grid; with `fill_only`
  on, direct CSV samples and spread estimates from the same import compete by
  maximum in cells that were empty at the start while cells that held data
  before the import stay protected, and a measured 0 W sample no longer spreads
  dark cells along its arc

- hourly statistics values compete by maximum within one history import, both
  when spread along the hour arc and as single hour points, so an earlier hour
  no longer freezes a cell against a later higher hour; direct recorder
  measurements stay protected, and `cells_written` counts accepted hourly writes
  including higher replacements

- **breaking:** the card option `scale` is now `brightness`, the action fields
  `share` and `peak` are now `band_share` and `peak_floor`, the status attribute
  `source_sensor` is now `power_sensor`, grid and image settings use `cell_size`
  and `image_scale`, and the card API version is 2

- German copy explains coarser and finer grids without "Bins" and reports
  horizon export sections with usable measurements instead of production

- the README marks its installation steps so the Home Assistant Marketplace can
  hide them from the repository page, while GitHub keeps showing them

- dialog copy explains the image labels and crop options, grid changes, upper
  limit and night readings more plainly; dates in the import dialogs use neutral
  ISO-style dates and times

- import dialogs describe the status sensor, image refresh, completion summary
  and diagnostics download accurately, and the recorder import shows the last
  completion as local date and time instead of a raw ISO timestamp

- import start dates (wizard, options form and the action) now mean the local
  day in the instance's time zone, the sampler spaces measurements by their
  own timestamp and drops values that are too close, a sensor reporting a
  bad unit or an unavailable state stays alive for the silence warning, and
  estimated spread cells no longer update the status sensor's last sample

- values above the 4.29 GW storage limit are rejected instead of clamped, a
  saturated per-cell counter no longer rejects further valid measurements, and
  power is rounded half away from zero like the sun angles

- units are consistent across live, card, CSV and recorder history: a value
  without a unit means watts everywhere, long unit spellings such as
  `kilowatt` are no longer accepted, and import records group their counters
  by source with a `window` for history and optional `row_times` for CSV

- a map whose measurements are all 0 W now exports a valid all-90° horizon
  curve, a measured 0 W cell is visible on the card instead of transparent like
  "never measured", card API versions are checked strictly with a clear too-new
  message and payload metadata, and WebSocket reads refuse missing registry
  entities

- the setup and reconfigure form explain the upper limit with a sizing example
  and show the largest stored maximum; a live reading above `max_power` starts
  one persistent warning per service that clears after 24 hours without
  another over-limit report, and the docs describe removing an outlier through
  a CSV export/edit/import round-trip

- the status sensor is trimmed to its card fields and compact `grid`/`stats`
  groups; cadence analysis, last import, suggestion, window and progress moved
  to the diagnostics download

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
  value above the service's `max_power` is drawn hollow

- the card's editor rebuilds its entity list only when the list, a name or the
  selection changes, so the open dropdown no longer closes while the user
  scrolls to a lower entry

- the setup wizard describes the sensor, the location, the bounds and the
  silence warning more plainly, and the compass hint names the letters the
  instance actually renders

- the card editor lists Spot of Shade services by their service names from the
  device registry, preferring a user-renamed device and falling back to the
  entity name, while still selecting the status sensor

## Pre-release (2026-11-22 … 2026-12-06, builds 0.1.0–0.2.0)

These builds only ever ran on my own instance, so this is one block rather than a
section per build; the tags and the git history keep the detail.

- **breaking:** renamed from WattMap to Spot of Shade in 0.2.0. The domain
  `wattmap` became `spot_of_shade`, so the actions, the entity and device registry
  entries, the HTTP export URL, the store file and the `/config` data folder moved
  with it. Home Assistant migrates nothing: an existing entry has to be re-created
  and its store copied by hand.

- the picture: a grey-scale heatmap of one power sensor over the sun's azimuth and
  elevation, one entry per PV system, drawn by a dependency-free PNG writer

- the grid: 1–5° bins with a recommendation from the sensor's real update cadence
  (median interval and the nearest-rank p95 sun jump, so a slow source is not
  offered a finer grid than its data), an image scaled to 720 px across its longer
  side (cap 20×), and a suggestion for the azimuth arc and the lowest elevation; a
  new entry starts with the full grid – at south below the equator – and the
  bounds live in reconfigure because they decide what is stored

- the frame: labels as none, degrees or compass letters on both sides of a window
  that crosses the seam, a 3 px border with azimuth ticks and a dashed horizon at
  0°

- the crop: `auto` follows the measurements, also from the full window that a new
  entry starts with, and republishes the picture when the frame moves; `sun` shows
  the astronomical day, `off` keeps the whole grid, `manual` takes four numbers;
  presentation only

- the imports: recorder states, hourly statistics and CSV merged by maximum;
  `fill_only` keeps estimates out of measured cells, `spread_hours` spreads hourly
  statistics along the hour's arc, `spread_gaps` fills the arc between timestamped
  CSV samples, and an import that cannot start says so instead of leaving a log
  line, while a failed one carries the error text

- CSV in: `azimuth,elevation,watt`, the triple with a timestamp, or
  `timestamp,watt` with the position derived from the moment; a truncated or
  impossible row is dropped instead of guessed

- CSV out: a ten-minute download link, an optional `path` for a stable name, an
  absolute URL the frontend does not intercept, no two exports in one second
  overwriting each other, and a link that keeps the file it was issued for

- the horizon export: `azimuth<TAB>elevation` per 5°, a production onset from two
  thresholds (25 % of the band, a 10 % peak floor), `compare` naming `thin`,
  `below` or `above` per bucket, and a menu entry with a download link

- the status sensor: `recording`, `importing`, `empty` (**Waiting for first
  data**), `sensor_missing`, `sensor_unavailable`, plus the window the picture
  shows, the bounds suggestion and the entry id a card needs

- the diagnostics download carries the crop window, the bounds suggestion, the
  measured box and the location the sun path was computed for

- the repairs: a missing sensor and a silent one – the latter as a warning after
  three days by default, adjustable to one day, one week, two weeks or never, and
  only reported once Home Assistant has started

- only a changed value becomes a measurement: a value that already sits in the
  sensor at setup, after a reset or after a restart is not placed at the current
  sun

- units are never guessed: an unsupported unit is refused and reported instead of
  stored as watts, and a negative value becomes a measured 0 W

- the actions: one per job – imports, CSV export, horizon export and `reset` with
  its confirm flag – all admin-only, the entry picked from a dropdown; the entry is
  registered as a service, and the wizard walks sensor, location, image, resolution
  and history, with the sensor step asking how long a source may stay silent; the
  options form rejects an inverted elevation crop instead of silently showing the
  full height

- hardening around the imports, the store and the download ticket, so a damaged
  payload or two parallel imports cannot corrupt a map

- brand icon and wordmark, German and English UI, and German instances format
  numbers with a decimal comma
