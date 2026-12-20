# German and English user-facing terminology

Settled terms for user-visible copy in `translations/de.json`, `strings.json`,
`translations/en.json` and the card's `STRINGS` tables. Code, comments and
product documentation stay English.

| Term | German | English | Use |
| --- | --- | --- | --- |
| Configured instance | Dienst | service | Not "Service" or "Eintrag" in user copy. Code identifiers keep `entry` and `service` where Home Assistant uses them. |
| Action call | Aktion | action | Not "Service" for the call itself. |
| Heatmap | Heatmap | heatmap | Not "Wärmebild" or "Wärmekarte". |
| Grid | Raster, Rasterbreite; field Raster-Auflösung | grid, grid width, grid resolution | Do not write "Bin" or "Bins" in German; say coarser and finer grids. English copy may say bins. |
| Azimuth sections in the horizon export | Azimut-Abschnitte mit auswertbaren Messwerten | azimuth buckets with usable measurements | "Messwerte" means values that pass the horizon threshold, not every or only positive value. Do not write "Produktion" in the export summary or "Buckets" in German. |
| Sun lines | Sonnenbahn, Sonnenwenden-Bahnen, Horizont | sun path, solstice paths, horizon | |
| Azimuth labels | Azimut-Beschriftung; Keine, Gradzahlen, Himmelsrichtungen | azimuth labels; none, degrees, compass letters | Use "Keine" for the none mode, not "Aus". |
| Card readings | Werte an der aktuellen Sonnenposition, Zuletzt, Maximum hier, Beides | readings at the current sun position, latest, maximum here, both | In the editor the option is "Maximum" because the option label already names the position. |
| Card controls | Legende, Statistik, Helligkeitskurve, Zuschnitt | legend, statistics, brightness curve, crop | |
| Kept in English in `de.json` | Device Class, Recorder, Download, Limit | | Do not translate these terms. |

## Maintenance and copy review

- Add a row only when the owner settles a term. One-off wording and general
  style rules stay out of this file; put them in the copy itself.
- When a term is settled in a change, add or update its row in the same pull
  request.
- For a larger copy change, such as new or renamed options, dialogs or several
  sentences, present the proposed English and German strings with their key and
  context for approval before implementing. After building, inspect the copy in
  both languages on the development instance and, for dialogs, refresh the
  captures with `dev-ha/capture_dialogs.py`.
- In review, check both languages against this table. Keep the keys and
  placeholders in step; the contract tests and the card string tests cover the
  mechanical parity.
