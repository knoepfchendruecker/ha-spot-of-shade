# Horizon export

`export_horizon` writes a curve of **production onset** per 5° of azimuth: the
lowest elevation at which the array produced enough to count. The action writes
`/config/spot_of_shade/exports/<name>-horizon.txt` unless you name a `path`, and the
service's settings menu runs the same export without arguments. The action
example is in [Actions](actions.md). "Enough" has two
components, and both are needed:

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

A `compare` run reports where the two curves differ and **which way**:

| `reason` | meaning |
| --- | --- |
| `thin` | nothing was measured below our value (or nothing at all) — no evidence |
| `below` | we saw production under the given obstacle: back light, or a gap under something |
| `above` | we claim an obstacle where the given horizon has open sky |

A `below` is not a defect in either curve. Production can also sit under an
obstacle: at some azimuths the low sun shines *under* the trees and hits a panel
near the ground, so the heatmap shows individual bright cells where the panorama
shows the trees. A
horizon file carries **one** elevation per azimuth, so it can only write the
lowest — and for a forecast that means "everything above is free", which is
wrong. The summary therefore counts `notched_buckets`: azimuths where production
rises, drops into shadow and comes back. That information cannot be expressed in
the file format; the heatmap is the right model for it.

The mirror case is not counted, and cannot be: production that starts under an
obstacle's edge and simply stops when the sun climbs behind it — no return — is
not a notch, but it misleads a forecast the same way. The counter only reports
dips that come back; a bucket that ends in shadow is left to the `below` reason and
to the heatmap.

Two limits stay, and both would need a model rather than data: the panel's own
orientation is inside the curve (a south-facing array produces little in the east
at the same elevation), and a cell keeps its best moment, so shading that happens
only sometimes — leaves, a railing — leaves a producing cell behind.

So this is a **cross-check**, not a replacement for a horizon derived from a site
survey or panorama: it answers "does the array produce where the horizon says it
should", using no model and no weather data.

A direction the grid never covered is written as `90.0` (the format has no
"unknown") but reported as `thin`. A `compare` file without a usable line, or
without a single shared azimuth, is an error rather than agreement — and the
comparison is read and checked **before** the target is replaced, so a typo in
the panorama path cannot cost the file a forecast is reading.

The file is written **atomically** to the path you name: it appears complete or
not at all. Azimuths where nothing ever produced get `90.0` ("never unshaded"),
and elevations are clamped at `0.0` — a panel produces a little below the
geometric horizon, but a negative horizon is nothing a forecast can use. A map
whose measurements are all 0 W still yields a valid all-`90.0` curve; only a map
without any recorded cell fails with "no measurements yet".

