# Horizon export

`export_horizon` estimates a curve of **production onset** per 5° of azimuth: the
lowest elevation at which the array produced enough to count. The service's
settings menu offers two sliders and a download; the action returns a ten-minute
download link and takes the same two thresholds as optional parameters. No file
is written by the integration. The action example and a Downloader recipe for
saving the link are in [Actions](actions.md); the recipe requires the separate
Downloader integration to be installed and configured by the user.

The estimated curve has the form a standard horizon file expects: it describes
the lower edge of the visible sky. This is the right representation for shading
that blocks low sun, such as trees, buildings or terrain. Shading from above,
such as an overhanging roof or an awning, cannot be represented correctly: it
blocks high sun while low sun still reaches the panels, which is the opposite of
what a horizon file means. The same limitation applies to gaps below an
obstacle; the heatmap shows them, a single elevation per azimuth cannot.

The horizon is a long-term snapshot. A sparse heatmap still produces a valid
curve, but many sections rest on little data, and the result reports how many
azimuth sections had usable measurements. Regenerate it after meaningful new
measurements, not on a fixed schedule. "Enough" has two components, and both are
needed:

- **relative to the elevation band.** Clear sky at 10° elevation is about a third
  of clear sky at noon, so one global share either lets the diffuse floor through
  low or lifts unshaded cells out of reach there — the first real run flipped whole
  eastern bands to "never" at 20–25 % of the map's best cell while the south
  followed the panorama. Against the band, the share means the same thing at every
  height: diffuse sky light alone gives 10–20 % of the local clear sky, so the
  default **25 %** measures direct sunlight and 3 % gives the onset — but only
  *above* the peak floor, which is the next point.
- **relative to the array's own best cell** (default **10 %**, `peak_floor`). It trims the
  faintest cells, not wrong ones. On a bifacial array the rear side delivers a few
  percent when the sun is just above the horizon, and in a band that an obstacle
  shades completely that rear-side light *is* the band's reference — so the
  relative test alone cannot see it. One shape of this: a bifacial array near the
  ground and facing south-west, where the low winter sun comes in under the trees
  and reaches the back of the panels. It produces a little power at azimuths where
  a `horizon.txt` would mark the trees as an obstacle — **and that production is
  genuine.** A
  horizon file, however, describes what stands *in front of* the panel, so this
  export — a production onset, not a horizon — sits deliberately below the
  geometric silhouette in the east. No parameter should "fix" that.

  The floor is global: raising it to 20 % lifted the real western gap light from
  4–7° to 22–31° without making the east honest. A floor limited to the side behind
  the array was considered and **rejected**: a panel orientation is ambiguous to ask
  for (0° means vertical in some tools and flat in others), and the reading it
  would hide is not an error. 10 % stays.

Smaller guards: a noise floor (2 % of the **median** band reference — the map's
brightest cell is a raw maximum, and one spike would raise the bar for bands it
never touched), and a band reference that ignores its brightest 5 %, because
maxima are monotone and one stuck spike would otherwise hide a whole band. The
anchor of the peak floor gets the same treatment one level up: it is the 95th
percentile *of the band references*, so the floor follows a typical bright band
rather than the single brightest cell.

A horizon file keeps only the lowest producing elevation per azimuth, and a
forecast reads everything above it as unshaded. It therefore cannot show that
above that elevation there is more shadow, or production again. The heatmap can;
the export summary does not count it.

Two limits stay, and both would need a model rather than data: the panel's own
orientation is inside the curve (a south-facing array produces little in the east
at the same elevation), and a cell keeps its best moment, so shading that happens
only sometimes — leaves, a railing — leaves a producing cell behind.

So this is an estimate for a forecast or a cross-check, not a replacement for a
horizon derived from a site survey or panorama. A direction the grid never
covered is written as `90.0` (the format has no "unknown") and counted in
`thin_sections`, as is a section where little or no measurement exists below the
reported value.

Azimuths where nothing ever produced get `90.0` ("never unshaded"), and
elevations are clamped at `0.0` — a panel produces a little below the geometric
horizon, but a negative horizon is nothing a forecast can use. A map whose
measurements are all 0 W still yields a valid all-`90.0` curve; only a map
without any recorded cell fails with "no measurements yet".

