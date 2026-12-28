# User-facing terminology and public names

Settled terms for user-visible copy in `translations/de.json`, `strings.json`,
`translations/en.json`, `notifications/de.json`, `notifications/en.json` and the
card's `STRINGS` tables, and for every public
name: action names, fields and responses, config/options keys, WebSocket and
card API fields, entity attributes, and user-facing documentation. Internal
code identifiers, comments and docstrings may keep their legacy words until
that code is touched. Code, comments and product documentation stay English.

| Term | German | English | Use |
| --- | --- | --- | --- |
| Configured instance | Dienst | service | Not "Service" or "Eintrag" in user copy. Code identifiers keep `entry` and `service` where Home Assistant uses them. |
| Action call | Aktion | action | Not "Service" for the call itself. |
| Heatmap | Heatmap | heatmap | Not "Wärmebild" or "Wärmekarte". |
| Grid | Raster, Rasterbreite; field Raster-Auflösung | grid, grid width, grid resolution | Do not write "bin" or "bucket" in user copy or public names; say grid width, cell size, or azimuth section. |
| Cell | Zelle | cell | The grid and storage unit, and the heatmap's logical pixel: one patch of sky. German copy uses "Zelle"; reserve "Bildpunkt"/"Pixel" for rendered output, except the resolution dialog's explanation that a cell is the heatmap's logical pixel. |
| Cell size | Zellgröße, Rasterbreite | cell size, grid width | Degrees per cell; see Grid. Do not write bin or bucket in user copy or public names. |
| Elevation | Höhenwinkel | elevation | German copy uses "Höhenwinkel", not "Elevation". Code identifiers keep `elevation`. |
| Azimuth sections in the horizon export | Azimut-Abschnitte mit auswertbaren Messwerten | azimuth sections with usable measurements | "Messwerte" means values that pass the horizon threshold, not every or only positive value. Do not write "Produktion" in the export summary, or "buckets" in public names or user copy. |
| Sun lines | Sonnenbahn, Sonnenwenden-Bahnen, Horizont | sun path, solstice paths, horizon | |
| Azimuth labels | Azimut-Beschriftung; Keine, Gradzahlen, Himmelsrichtungen | azimuth labels; none, degrees, compass letters | Use "Keine" for the none mode, not "Aus". |
| Card readings | Werte an der aktuellen Sonnenposition, Zuletzt, Maximum hier, Beides | readings at the current sun position, latest, maximum here, both | In the editor the option is "Maximum" because the option label already names the position. |
| Duo card | Duo-Karte | duo card | The separate card overlaying two services; not "comparison card" or "overlay card". |
| Trio card | Trio-Karte | trio card | The separate card overlaying three services, experimental, marked **Experiment** in the editor, dominant channel only; not "Lab card" or "Labor". |
| Channel | Kanal | channel | One of the colours of the duo or trio card, fed by one service; the duo card also has `scale: channel` and `scale: shared`. |
| Cell lattice | Rasterausrichtung | cell lattice | Bounds lie on the same cell lattice when their starts differ by a multiple of the cell size; not "Zelleiter". |
| Card controls | Legende, Statistik, Helligkeitskurve, Zuschnitt | legend, statistics, brightness curve, crop | |
| Kept in English in `de.json` | Device Class, Recorder, Download, Limit | | Do not translate these terms. |

## Maintenance and copy review

- Add a row only for terminology the project has deliberately settled. One-off
  wording and general style rules stay out of this file; put them in the copy
  itself.
- When a term is settled in a change, add or update its row in the same pull
  request.
- For a larger copy change, such as new or renamed options, dialogs or several
  sentences, agree the proposed English and German strings with their key and
  context before implementing. After building, inspect the copy in both
  languages in a running development instance and refresh the dialog captures
  where needed.
- New public names follow this table before implementation, and the contract
  and documentation tests reject the retired grid words in their inflected
  forms and in compound or camelCase names (`bin`, `binned`, `bin_size`,
  `binSize`, `bucket`, `bucketed`, ...).
- In review, check both languages against this table. Keep the keys and
  placeholders in step; the contract tests and the card string tests cover the
  mechanical parity.
