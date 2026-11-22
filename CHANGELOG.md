# Changelog

## 0.1.0 (2026-11-22)

First release.

- grey-scale heatmap of a power sensor over the sun's azimuth and elevation,
  one config entry per PV system
- configurable bounds (azimuth arc including wrap over north, lower elevation
  bound), bin size 1–5° and image scaling 1–5x
- bin size recommendation measured from the sensor's real update cadence in the
  recorder
- history import from recorder states, hourly long term statistics and CSV, all
  merged by maximum
- CSV export, reset, two services beyond the UI actions
- repair issues when the power sensor disappears or falls silent
- German and English UI, dependency-free PNG rendering
