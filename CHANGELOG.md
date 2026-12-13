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

- the brand folder has a wordmark logo: `logo.png` and `logo@2x.png` put
  "Spot of Shade" under the house motif

- a pass over the texts and the README corrected the action examples, the crop
  help, the import notification, the stale repair and the CSV error; the 720 px/20×
  figures are placeholders taken from the constants

- the bin recommendation ranks its percentile nearest-rank, so a slow sensor is
  not offered a grid finer than its data supports (the old rounding could hide a
  jump near the tail)

- `crop: auto` follows the data, also from the full window that a new entry and a
  reset start with, and an analysis that changes the frame republishes the picture
  instead of leaving the pre-analysis one on screen

- an initial import that cannot start (no recorder, a bad range) tells the user
  with a notification, and a failed import carries the exception text instead of
  pushing a translated sentence through a placeholder

- the options form rejects an inverted elevation crop instead of silently showing
  the full height again, and a failed upload copy leaves no half file behind

- only a changed value becomes a measurement: a value that already sits in the
  sensor at setup, after a reset or after a restart is not placed at the current
  sun

- a download link keeps the file it was issued for, even when the same `path` is
  exported again

- the two resolution dialogs have one paragraph each and name how many values the
  recommendation rests on - below twenty it is a rough guess

- the cadence analysis measures slow sensors: gaps up to six hours count as an
  interval, so an hourly forecast is no longer recommended the finest grid

- the scale follows the grid's longer side and aims at 720 px, cap 20× instead of
  10×, so a coarser bin no longer shrinks the picture; stored entries keep their
  factor until they are reconfigured

- azimuth labels appear on both sides of a window that crosses the grid's seam

- a new entry south of the equator starts its full-circle grid at south, so the
  sun's arc sits in the middle instead of on both edges

- the stale-sensor repair is a warning, and the sensor step asks how long a source
  may stay silent: `3 days` (default), `1 day`, `1 week`, `2 weeks` or `never`

- the `empty` state reads **Waiting for first data**, and the message after a
  reset says that the map starts over with the next value of the sensor

- `sensor_missing` is reported only after Home Assistant has started, so a source
  that appears a second later no longer raises and clears a repair

- German dialog and notification numbers use a decimal comma (14,0°, 4,7 MB)

- the README explains signed sensors: a negative value becomes a measured `0 W`
  cell, and a template sensor gives a single-direction map for a battery that
  reports charge and discharge in one value

## 0.1 series (2026-11-22 … 2026-11-29) — pre-release

The first builds, superseded by 0.2.0 and its rename. They are one block because
every version was a step inside the same week; the tags and the pull requests
keep the detail.

- the picture: a grey-scale heatmap of one power sensor over the sun's azimuth and
  elevation, one entry per PV system, drawn by a dependency-free PNG writer
- the grid: 1–5° bins with a recommendation from the sensor's real update cadence,
  an auto-sized image, and a suggestion for the azimuth arc and the lowest
  elevation; a new entry starts with the full grid, and the bounds live in
  reconfigure because they decide what is stored
- the frame: labels as none, degrees or compass letters, a 3 px border with
  azimuth ticks and a dashed horizon at 0°
- the crop: `auto` follows the measurements, `sun` shows the astronomical day,
  `off` keeps the whole grid, `manual` takes four numbers; presentation only
- the imports: recorder states, hourly statistics and CSV merged by maximum;
  `fill_only` keeps estimates out of measured cells, `spread_gaps` spreads hourly
  values along the hour's arc
- CSV in: `azimuth,elevation,watt`, the triple with a timestamp, or
  `timestamp,watt` with the position derived from the moment; a truncated or
  impossible row is dropped instead of guessed
- CSV out: a ten-minute download link, an optional `path` for a stable name, an
  absolute URL the frontend does not intercept, and no two exports in one second
  overwriting each other
- the horizon export: `azimuth<TAB>elevation` per 5°, a production onset from two
  thresholds (25 % of the band, a 10 % peak floor), `compare` naming `thin`,
  `below` or `above` per bucket, and a menu entry with a download link
- the status sensor: `recording`, `importing`, `empty`, `sensor_missing`,
  `sensor_unavailable`, plus the window the picture shows and the bounds
  suggestion
- the diagnostics download carries the crop window, the bounds suggestion, the
  measured box and the location the sun path was computed for
- the repairs: a missing sensor and a silent one, the latter after 24 hours at
  first
- units are never guessed: an unsupported unit is refused and reported instead of
  stored as watts, and a negative value becomes a measured 0 W
- hardening around the imports, the store and the download ticket, so a damaged
  payload or two parallel imports cannot corrupt a map
- the actions: one per job, all admin-only, the entry picked from a dropdown; the
  entry is registered as a service, and the wizard walks sensor, location, image,
  resolution and history
- brand icon, German and English UI
