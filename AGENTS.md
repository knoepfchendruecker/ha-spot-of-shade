# ha-wattmap — Entwicklerhinweise

Custom Integration **WattMap** für Home Assistant: eine Graustufen-Heatmap der
PV-Leistung über Sonnenstand (x = Azimut, y = Elevation, Pixel = Maximum).
Gegenstück im Workspace: `../AGENTS.md` (Umgebung, Entscheidungen),
`../MEMORY.md` (Sitzungsstand).

Getestet gegen HA 2026.11 (Manifest verlangt `2026.11.0`). Home Assistant
2026.3+ läuft auf Python 3.14, deshalb braucht die HA-Testharness ein
3.14-venv (`requirements_test.txt` pinnt `pytest-homeassistant-custom-component`
auf die Version mit HA 2026.10.4); die HA-freien Module laufen auch auf 3.13.

## Aufbau

| Datei | Aufgabe |
| --- | --- |
| `heatmap.py` | `Grid` (Azimut-Bogen mit Wrap, Elevations-Bins an der Untergrenze verankert, Bin 1–5°) und `Heatmap` (Maximum + Zähler je Zelle, Helligkeit, Remap, Export-Zeilen) |
| `codec.py` | Speicherformat: uint32-Maxima (Sentinel `0xFFFFFFFF`) + uint16-Zähler, zlib + base64 |
| `png.py` | 8-Bit-Graustufen-PNG mit nearest-neighbour-Skalierung, nur stdlib |
| `sampling.py` | Messraten-Analyse: Median-Intervall, p95-Azimutsprung, Abdeckungssimulation → Bin-Empfehlung |
| `sunpos.py` | `SunPositioner` (astral) |
| `model.py` | `WattMapConfig` (validiert, parst `entry.data`) |
| `data.py` | `WattMapData`: Store, Laden/Regrid beim Start, Statistik |
| `analysis.py` | Observer-Bau + `async_analyze` (Recorder-Timestamps → `sampling.analyze`) |
| `backfill.py` | Rohhistorie → Stunden-LTS → CSV, Export, Upload-Ablage |
| `runtime.py` | `WattMapRuntime`: Sampler, Listener, Repair-Issues, Import-Tasks, Notifications |
| `image.py`, `sensor.py` | `image.<name>` (Heatmap) und `sensor.<name>_status` (Diagnose) |
| `config_flow.py` | Wizard (6 Schritte: Sensor, Standort, Grenzen, Messrate, Auflösung, Historie), Reconfigure, Options-Menü |
| `csvimport.py` | toleranter CSV-Parser (BOM, CRLF, `;`, Dezimalkomma, Zeitstempel-Spalte) |
| `values.py` | Zustand → Watt (W/kW), Zeitstempel aus State-Objekten |

`__init__.py` registriert Services und lädt/entlädt Einträge; `diagnostics.py`
liefert Config + Zähler ohne Pixelmatrix.

## Invarianten (nicht versehentlich ändern)

- **Sonnenstand nur per astral**, nie aus `sun.sun`-Attributen: die Entität
  rechnet nur alle 2–4 min neu (`_PHASE_UPDATES`), das ist für 1°-Bins zu grob.
  Observer = `hass.config.latitude/longitude/elevation` (wie die sun-Integration)
  oder die im Eintrag konfigurierte Position.
- Rundung auf ganze Grad vor der Grenzprüfung, Azimut `360° → 0°`.
- Azimut-Bogen beginnt bei `azimuth_min` und läuft aufsteigend über 360/0 bis
  `azimuth_max`; gleiche Grenzen bedeuten den vollen Kreis.
- Elevation endet immer bei 90°, nur die Untergrenze ist konfigurierbar.
- Zelle speichert das **Maximum** und die Anzahl der Messungen; „nie gesehen“ ist
  kein Wert (Sentinel), gemessene 0 W werden mit Helligkeit 1 gezeichnet.
- Bezugshelligkeit = größtes Maximum im Bild (nicht `max_power`).
- Regrid beim Konfigurationswechsel: Zellen über ihre Mitte abbilden, Maximum
  mitnehmen, Zähler addieren, alles außerhalb der neuen Grenzen fällt weg.
- Bild nur bei echter Datenänderung neu bauen: `async_update_token()` rotiert die
  URL, sonst zeigt das Frontend das alte Bild (die `ImageEntity` cached sonst).
  Der Listener der Image-Entity vergleicht dafür `data.version`, damit
  Fortschrittsmeldungen eines Imports nicht den Browser-Cache verwerfen.
- `requirements: []` im Manifest ist Absicht: `astral` ist Core-Abhängigkeit,
  eine eigene Pin würde Home Assistant beim Setup eine womöglich abweichende
  Version nachinstallieren lassen.
- Messzeitpunkte gehören in `add_sample(..., at=...)`: nur so bleibt
  `last_sample` ehrlich (ein Alt-Import darf keinen toten Sensor verdecken).

## HA-Mechanik, die man sonst vergisst

- `FileSelector` liefert die **UUID eines Uploads**, nicht einen Pfad;
  `process_uploaded_file(self.hass, upload_id)` gibt ein temporäres `Path`, das
  nach dem Kontext verschwindet → vorher nach `/config/wattmap/imports/` kopieren.
- Recorder-Abfragen immer über `hass.async_add_executor_job` bzw.
  `get_instance(hass).async_add_executor_job`; `state_changes_during_period`
  und `statistics_during_period` öffnen ihre Session selbst.
- LTS existiert nur für Sensoren mit `state_class`; Stundenwert wird auf die
  Bucket-Mitte gelegt (±7,5° Azimut Unschärfe) und als solcher gezählt.
- Sampler dedupliziert über `state.last_updated`: bei Wert-Plateaus entsteht kein
  neuer Messpunkt (Maximum-Binning gewinnt dort nichts).
- Update-Listener sind seit HA 2026.10 **Coroutinen**: HA hängt den Rückgabewert
  in `async_create_task`. Ein `@callback`-Listener mit `return None` wirft
  `TypeError: a coroutine was expected`.
- Reconfigure-Flows dürfen seit 2026.12 keinen eigenen Reload mehr planen, wenn
  die Integration einen Update-Listener hat: Daten schreiben, Listener reladen
  lassen (`async_update_entry` + `async_abort("reconfigure_successful")`).
- `process_uploaded_file` muss samt `with`-Block im Executor laufen, sonst
  löscht HA die Upload-Datei im Event-Loop.
- LTS füllt nur Stunden ohne Rohdaten: `elif` über den ganzen Tages-Chunk wäre
  falsch, weil am Purge-Rand Tage teilweise vorhanden sind.
- Speichern über `Store.async_delay_save(..., 60)` plus `async_save()` beim
  Unload; `_as_dict` läuft im Event-Loop (Standard von `Store`).
- Update-Listener lädt nur neu, wenn sich `WattMapConfig` wirklich geändert hat –
  Buchhaltungs-Schreibvorgänge (z. B. das Löschen des Import-Markers) dürfen
  keinen Reload auslösen, sonst killt er den laufenden Import.
- Tests: `tests/conftest.py` registriert das Integrationsverzeichnis als
  Paket `wattmap`, damit die HA-freien Module ohne `homeassistant` importierbar
  bleiben. `tests/test_integration.py` braucht `pytest-homeassistant-custom-component`.

## Entwickeln

```bash
uv venv --python 3.13 .venv && uv pip install pytest
.venv/bin/python -m pytest                     # 53 Logiktests, ohne HA

uv venv --python 3.14 .venv-ha
uv pip install -r requirements_test.txt
.venv-ha/bin/python -m pytest tests/test_integration.py

python scripts/make_brand.py                   # brand/icon.png + logo.png neu
```

Beide venvs sind in `.gitignore`.

## Git

- Branch `feat/…`, `main` trägt nur den Scaffold.
- Autor: `Anders Henke <6894621+knoepfchendruecker@users.noreply.github.com>`.
- LLM-erzeugte Commits enden mit `Co-Authored-By: <model-id>`.
- Commit-Reihenfolge: Daten/Kern → Logik → Darstellung → Doku.
- Kein Push ohne ausdrückliche Zustimmung des Owners.

## Bekannte Grenzen

- Maxima sind monoton; ein Ausreißer bleibt dauerhaft hell (Reset/Export als
  Ausweg). Kein Zeitfenster, keine Alterung.
- Cloud-Sensoren liefern mit Minuten Verzug → Grat wandert leicht nach Westen,
  bewusst nicht kompensiert (kein Offset im UI, Owner-Entscheidung).
- Bei 52° N bleibt das Bild oberhalb ~62° dauerhaft schwarz (Obergrenze fix 90°).
- Der Wizard-Schritt „Messrate & Auflösung“ braucht Recorder-Daten; ohne sie
  greift eine statische Faustregel (`sampling.static_recommendation`).
