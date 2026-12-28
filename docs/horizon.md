# Horizon export

`export_horizon` estimates a curve of **production onset** per 5° of azimuth: the
lowest elevation at which the system produced enough to count. The service's
settings menu offers two sliders and a download; the action returns a download
link valid for ten minutes, or until the service is reloaded or Home Assistant
restarts, and takes the same two thresholds as optional parameters. The
action example and a Downloader recipe for saving the link are in
[Actions](actions.md); the recipe requires the separate Downloader integration
to be installed and configured by the user.

The estimated curve has the form a standard horizon file expects: it describes
the lower edge of the visible sky. This fits shading that blocks low sun, such
as trees, buildings or terrain. Shading from above, such as an overhanging roof
or an awning, cannot be represented correctly: it blocks high sun while low sun
still reaches the panels, the opposite of what a horizon file means. The same
limitation applies to gaps below an obstacle; the heatmap shows them, a single
elevation per azimuth cannot.

## Choosing the thresholds

Both thresholds are shares of measured power, so they adapt to the installation:

- **Band share** (`band_share`, 0.5–50 %, default **25 %**) compares a cell with
  a typical strong value at the same elevation. Higher values require stronger
  sunlight; lower values also count weak or diffuse light. About **3 %** gives
  the production onset, while the default measures direct sunlight.
- **Peak floor** (`peak_floor`, 0–30 %, default **10 %**) compares a cell with
  the system's typical best output. It trims the faintest cells but keeps real
  weak production near the horizon, such as rear-side light on a bifacial
  system. As a result, the onset can lie below the geometric silhouette.

The horizon is a long-term snapshot. A sparse heatmap still produces a valid
curve, but many sections rest on little data, and the result reports how many
azimuth sections had usable measurements. Regenerate it after meaningful new
measurements, not on a fixed schedule. The export describes the site's
production onset and deserves the same care as the heatmap; see
[Sharing images](data.md#sharing-images).

## Limits and format

A horizon file keeps only the lowest producing elevation per azimuth, and a
forecast reads everything above it as unshaded. It therefore cannot show that
above that elevation there is more shadow, or production again. The heatmap can;
the export summary does not count it.

The panel's own orientation is inside the curve, and a cell keeps its best
moment, so shading that happens only sometimes — leaves, a railing — can leave a
producing cell behind. This is therefore an estimate for a forecast or a
cross-check, not a replacement for a horizon derived from a site survey or
panorama.

A direction the grid never covered is written as `90.0` (the format has no
"unknown") and counted in `thin_sections`, as is a section where little or no
measurement exists below the reported value. Azimuths where nothing ever
produced get `90.0` ("never unshaded"), and elevations are clamped at `0.0`: a
panel can produce a little below the geometric horizon, but a forecast cannot
use a negative horizon. A map whose measurements are all 0 W still yields a
valid all-`90.0` curve; only a map without any recorded cell fails with "no
measurements yet".
