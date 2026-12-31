# Development reference

Read this for setting up the environment, the architecture map, contract
tests, brand assets, dependencies, API research or the pull-request checklist.
Behavioral rules live in the root `AGENTS.md`; test-harness detail in
`tests/AGENTS.md`.

## Architecture map

Paths in the `File` column are relative to `custom_components/spot_of_shade/`.

| File | Purpose |
| --- | --- |
| `heatmap.py` | `Grid` (azimuth arc with wrap, elevation bins anchored at the lower bound, bin width 1–5°) and `Heatmap` (maximum plus count per cell, brightness, regridding, export rows) |
| `codec.py` | storage format: uint32 maxima (sentinel `0xFFFFFFFF`) plus uint16 counts, zlib and base64 |
| `png.py` | the picture's arithmetic and encoding: `image_size`, `encodable_scale` (the largest factor the writer accepts) and the 8-bit grey-scale PNG with nearest-neighbour scaling, stdlib only |
| `sampling.py` | cadence analysis: median interval, p95 azimuth jump, coverage simulation → bin recommendation |
| `sunpos.py` | `SunPositioner` (astral) |
| `planning.py` | sun-path geometry and plan builders: line-cell walk, arc cells, cached sun, span and hour plans, used by `merge.py` and `backfill.py` |
| `model.py` | `SpotOfShadeConfig` (validated, parses `entry.data`) |
| `data.py` | `SpotOfShadeData`: store, load/regrid at startup |
| `stats.py` | `Stats`, `SampleRecord`, `ImportRecord`: typed view of the counters next to the heatmap, tolerant `from_dict()`, `to_dict()` reproduces the stored shape |
| `analysis.py` | builds the observer and runs `async_analyze` (recorder timestamps → `sampling.analyze`) |
| `backfill.py` | the import pipeline: batch planning and orchestration for raw history, hourly statistics and CSV, upload storage |
| `merge.py` | `Ingest` and `classify_measurement`: the merge policy for measured and estimated values (protected cells, import-owned competition, CSV spans and hourly arcs) |
| `font.py` | 5x7 bitmap font (digits, N/E/O/S/W, degree sign), text width and drawing, compass letters per language |
| `horizon.py` | `estimate()` (apparent horizon from the maxima, 5° buckets, median filtered) |
| `overlay.py` | presentation-only shared helpers for multi-service cards: cell-size, lattice and pairwise location checks, grid and window unions, remapping onto the union grid, window reference |
| `duo.py` | the two-service wrapper around `overlay.py` used by the duo card |
| `trio.py` | the three-service wrapper around `overlay.py` used by the trio card |
| `bounds.py` | `sun_arc()`/`sun_top()` (annual sun path from the latitude; rotated 180° south of the equator, where the sun runs over north; `None` from 62° latitude on, where the grazing moments decide the extremes), `measure()` (box of the used cells with its cell indices, night share, sunlit cells, clipped sides), `suggest()` (union of both), `window_for()` (the crop the picture shows) |
| `window.py` | `WindowState`: derived extent, bounds suggestion, crop window and the live auto-follow check of one entry |
| `recorder.py` | everything that reads from the recorder: raw states, hourly statistics, statistic unit, retention window, timestamp sampling |
| `sampler.py` | `Sampler`: decides which state updates become measurements; owns the timestamps for dedupe, spacing, liveness and measurement time, and takes an injectable clock |
| `entity.py` | `unique_id()` and `device_info()` shared by both platforms |
| `runtime.py` | `SpotOfShadeRuntime`: lifecycle, listeners and the sampler; delegates health and repair issues to `health.py`, the window state to `window.py`, the limit warning to `limit.py`, imports to `importer.py` and the export to `export.py` |
| `health.py` | `HealthMonitor`: power-sensor health, missing/unsupported-unit/stale repair issues and the bootstrap start listener |
| `importer.py` | `Importer`: the one import slot per entry - start, progress, cancel, file cleanup, result notification |
| `limit.py` | `LimitWarning`: the one persistent over-limit episode notification (warning log, task lifecycle, daily quiet dismissal) |
| `export.py` | in-memory CSV and horizon rendering, `DownloadTicket` (ten minutes, or until the entry reloads or Home Assistant restarts, one export, one token) and the download lookup |
| `services.py` | the three actions (`import_history`, `export_csv`, `export_horizon`), their schemas, the entry lookup and the error translation |
| `errors.py` | `BackfillError`: a translation key plus placeholders, raised as a value |
| `image.py`, `sensor.py` | `image.<name>_heatmap` and `sensor.<name>_status` (diagnostic; carries the card fields such as `entry_id`, `power_sensor`, `max_power` and `version` plus compact `grid`/`stats` groups; deep details such as `suggestion` and `window` live in the diagnostics download so the picture can be checked without decoding the PNG) |
| `config_flow.py` | wizard (five steps: sensor, location, image, resolution with the measured cadence, history), reconfigure (the grid, including its bounds, plus a note about the stored grid), options menu; `recommended_scale` derives the factor, option labels carry the final size and the memory |
| `http.py` | card module served with cache revalidation, and signed export download (`/api/spot_of_shade/export/<entry_id>?token=…`, valid for ten minutes, or until the entry reloads or Home Assistant restarts); the module URL is registered with the frontend as an extra module during setup |
| `ws.py` | read-only WebSocket API for the Lovelace cards: the stored maxima/counts through the store codec, the window, counters, `sun_paths` and the current sun position; `spot_of_shade/duo` and `spot_of_shade/trio` return the combined union of two or three entries; `spot_of_shade/sun` returns one position or a small batch for a shared marker tick; `CARD_API_VERSION` gates the contract |
| `www/src/` | source modules of the Lovelace card: constants, strings, DOM-free logic, payload decoder, single/duo/trio cards, editors and the registration entry point |
| `www/spot-of-shade-card.js` | generated bundle of the Lovelace cards loaded by Home Assistant (single, duo and trio cards with their editors); served by the integration with `Cache-Control: no-cache` revalidation; never edit by hand, rebuild with `scripts/build-card.sh --write` |
| `messages.py` | reads the integration's own `notifications/<language>.json` for texts Home Assistant does not translate itself (notifications) and `translations/<language>.json` for exception messages |
| `csvimport.py` | tolerant CSV parser (BOM, CRLF, `;`, decimal comma). Rows are `Row`: a place triple, or a moment plus watt - two columns mean the position is derived from the timestamp (`moment()`: ISO 8601 incl. nine fractional digits, or an epoch in s/ms/µs/ns, chosen by plausibility; a naive timestamp is UTC) |
| `values.py` | state → watts (`W`, `kW` or unitless as W), timestamps out of state objects |

Implementation details and design rationale moved out of the user guides live in
[internals](internals.md).

`__init__.py` owns the entry lifecycle (setup, unload, remove, reload trigger) and
registers the services once; `diagnostics.py` returns configuration, crop mode and
bounds, counters, the last import, the cadence analysis, the measured box (`extent`), the
bounds suggestion, the resulting window and the stored installation location -
but **not** the stored cells. The observer, the suggestion and the horizon
export all use `SpotOfShadeConfig.latitude/longitude`; there is no runtime
Home Assistant fallback. The crop, the suggestion and the location are there because they were the first
questions this integration had to answer. The test walks the real download path
(`/api/diagnostics/config_entry/<id>`, which also proves the payload survives HA's
encoder) and pins the window as *cropped*, not merely present; a size cap guards
against a leaked matrix under any key name. No `async_get_device_diagnostics`: it would
serve the same file once per device.

## Environment and commands

```bash
git config core.hooksPath .githooks    # once per clone: enables the pre-commit hook
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python pytest
.venv/bin/python -m pytest                     # logic tests, no HA

uv venv --python 3.14 .venv-ha
uv pip install --python .venv-ha/bin/python -r requirements_test.txt
.venv-ha/bin/python -m pytest tests             # the whole suite with HA

scripts/check.sh                # both suites, bundle freshness, card tests, browser smoke, ruff, mypy and whitespace
```

The card's logic tests need [Deno](https://deno.com/):
`deno test --no-lock tests/js`. `scripts/check.sh` runs them, and `deno lint` on
the source modules, tests and generated bundle, when `deno` is on the PATH;
without it the step prints the skip. `scripts/coverage-js.sh` shows the card
source modules' coverage as a view, not a gate, like `scripts/coverage.sh` does
for Python; Deno writes the summary, `lcov.info` and an HTML report into
`${TMPDIR:-/tmp}/spot_of_shade-deno-coverage`.

The optional card browser smoke test uses Playwright with Playwright-managed
Chromium in a separate virtualenv:

```bash
uv venv --python 3.13 .venv-browser
uv pip install --python .venv-browser/bin/python -r requirements_browser.txt
.venv-browser/bin/python -m playwright install chromium
scripts/check-browser.sh
```

`scripts/check.sh` runs the browser smoke test when `.venv-browser` exists and
otherwise prints a skip. The test opens `dev/card-preview.html` through a local
HTTP server; the same page can be opened by hand from a static server in the
repository root for visual inspection.

The card bundle is built from `custom_components/spot_of_shade/www/src/index.js` with **esbuild 0.28.2**:
`scripts/build-card.sh --write` rebuilds `custom_components/spot_of_shade/www/spot-of-shade-card.js`, and
`scripts/build-card.sh --check` (part of `scripts/check.sh`) verifies the exact
esbuild version and fails when the checked-in bundle differs from a fresh
build. esbuild is a development tool only, not a runtime dependency. Install
the official binary for your platform from the esbuild 0.28.2 release (or use
Homebrew while its formula matches that version) and keep it on `PATH` or point
`ESBUILD` at it. `scripts/check.sh` fails when esbuild is missing or its version
differs. The bundle is unminified ESM, carries no source map and must never be
edited by hand. The browser console greeting names the card API version from
`API_VERSION` in `custom_components/spot_of_shade/www/src/constants.js`. On a mismatch the card keeps its
localized message in view, and the console logs the reported value, the
required card API version and the next step: update an outdated integration or
hard-reload a stale card script.

Tested against the current stable Home Assistant (the reference instance runs
2026.12); `hacs.json` requires 2026.11.0 as the install floor, and the harness
pins Home Assistant 2026.10.4 through `pytest-homeassistant-custom-component`.
Home Assistant 2026.3+ runs on Python 3.14, so the HA harness needs a 3.14
virtualenv; the Home Assistant free modules also run on 3.13.

All virtualenvs are in `.gitignore`.

The lint rule set lives in `pyproject.toml` (`[tool.ruff.lint]`), not in
`scripts/check.sh`: pyflakes and syntax as the floor, plus line length, bugbear,
simplifications, pyupgrade, stale `noqa`s, `int(round())`, and blocking path
calls in async code. Tests may read fixture files inside an async test (per-file
ignore for `ASYNC240`). A new rule family is enabled by cleaning its findings
first, never with a blanket ignore. The same file carries the strict mypy
settings; `scripts/check.sh` runs it from `.venv-ha`.

## Contract tests

`tests/test_contracts.py` parses the modules instead of importing them: every
`CONF_*` a flow step reads from `user_input` must be declared in the schema that step
shows, and every key a service handler reads from `call.data` must be in the schema
the service was registered with. Both are AST scans, no Home Assistant needed.

The same file checks the **translations**: every field of a form needs `data.<key>`
and `data_description.<key>` in `strings.json`, `translations/en.json` and
`translations/de.json`, and every service field needs `fields.<key>.name`. It also
requires `translations/en.json` to equal `strings.json`, so the file Home Assistant
loads cannot drift from the source. Every message is rendered with sample
placeholders (a malformed or escaped field fails), all three files must name the
same placeholders per key, and a German string that is still the English one fails
unless it is listed in the test's `SAME_IN_BOTH`. Notifications live outside
Home Assistant's translation schema in `notifications/en.json` and
`notifications/de.json`; the same tests cover their placeholders and German
translations, and both files must carry the same keys and parts.

Why it is worth a test: a field without text renders as its raw key (`spread_gaps`),
and no behavioural test can see that. Two things produce the same screen, and only one
of them is in the file - the browser caches the integration's translation bundle, so a
newly added field can still show its key until the frontend is hard-reloaded
(Cmd/Ctrl+Shift+R). Check the reload before hunting for a missing string, and check
`strings.json` before blaming the browser.

That is not ceremony. Two of the two blockers this project ever had were exactly this
shape - a schema whose key did not match what the handler asked for, and a default
written down in two files - and neither was visible to a behavioural test, because
the code ran and quietly read `None`. A scan catches the whole class; a test per case
catches one instance.

**The card is outside the Python scans.** Its options live in these places:
the defaults in the card's `setConfig()`,
the editor markup in `SpotOfShadeCardEditor._template()`, `_render()` (current
values), `_changed()` (read back), the `STRINGS` and `BEARINGS` tables for `en`
and `de` (selected by the **user's** language, `uiLanguage()`; editor labels,
select options, the stats line, the tooltip, the error texts and the compass
letters - never inline German or English), the card section of `README.md`, and
the `_paint*` methods when the option changes the picture.

`tests/js` covers the decisions behind that surface without a DOM: payload
decoding, crop window and plot coordinates, palette gradients and lookups, cell
colours for the three card kinds, reading and tooltip texts, grid mismatch
hints, error text mapping, config normalisation, missing-service messages, the
sun batch fallback and the load guards (stale generation and sequence, API
version, reset on `not_found`/`unauthorized`, retry on other errors). The same
folder checks `STRINGS` for matching keys and function arguments in both
languages and pins the intentionally identical entries in
`tests/js/card-strings.test.js`. It also renders the three editor templates in
both languages and keeps their fields, option values and read-back methods in
sync with the config constants (`tests/js/card-editor-contract.test.js`).
Everything that paints or listens - canvas, pointer and keyboard handling,
theme and resize observers, editor DOM and persistence - has no unit test.
`browser_tests/test_card_preview.py` covers the bundle with Playwright against
the synthetic single-card fixture in `dev/card-preview.html`: it checks the
API-version console greeting, a painted canvas, no visible error message or
page errors, no `getImageData` or `willReadFrequently` readback warnings and a measured-cell tooltip
on hover. It does not cover Home Assistant integration, duo or trio, themes,
keyboard handling, resize observers or editor persistence; look at the card in
a browser after touching those paths.

## README for the Marketplace

The Marketplace shows the repository README below its install button and,
from Home Assistant 2026.12, drops sections between
`<!-- ha-marketplace:exclude-start -->` and `<!-- ha-marketplace:exclude-end -->`.
GitHub hides HTML comments and older Home Assistant versions show the whole
README, so the markers only take effect in Home Assistant 2026.12 and later.
`## Installation and removal` is marked
that way because the Marketplace supplies its own install button and uninstall
control.
`tests/test_docs.py` keeps the markers paired, ignores markers inside code
fences, and checks that the visible README keeps its entry points and internal
anchors.

## Marketplace validation

Two GitHub Actions run on pushes to `main`, pull requests, nightly and on
demand:

- `validate.yaml` runs the Marketplace validation action (`hacs/action`,
  `category: integration`). It checks the repository metadata and structure the
  catalog needs: description, topics, issues, license, `hacs.json`, manifest
  fields, brand icon, and valid manifest `categories` and `connectivity`. A
  missing `categories` key is only a warning.
- `hassfest.yaml` runs Home Assistant's hassfest against the checkout. It
  validates the integration files statically, including the manifest,
  translations, services and icons, without starting Home Assistant.

Neither workflow runs the tests; `scripts/check.sh` remains the test gate. The
catalog requires both checks to pass without `ignore` and a full GitHub release
after they pass. Start a fresh validation run after publishing a release; the
Marketplace validation then checks the latest release, and its license check
reads the repository license metadata from the default branch.

## Brand assets

The brand images are **crafted assets**, not generated by this project: the
illustration came out of Google Gemini, the artwork was cut out and prepared in GIMP.
`brand/icon.png` (256²) and `brand/icon@2x.png` (512²) are that house motif, PNG with
transparency; they replaced the PNG-writer motifs (`scripts/make_brand.py`, gone) -
do not "regenerate" them, and keep the sizes: Home Assistant serves the brand folder
for the integration since 2026.3 and the Marketplace reads it from the repository
before an install. Home Assistant falls back to `icon.png` for logo requests, so the brand folder
ships no wide logo; the README shows the same icon as a small image beside the
title. Earlier wide logo variants, with and without the wordmark, are kept as
candidate material outside the integration.

## Dependencies

Dependabot (`.github/dependabot.yml`) checks monthly against
`requirements_test.txt` and `requirements_browser.txt`, watches GitHub Actions
versions, and opens pull requests when updates exist. The Home Assistant
harness stays outside the `dev-tools` group: its version pins Home Assistant
itself, so a bump is a deliberate upgrade - move the version named in the
comment in `requirements_test.txt`, run `scripts/check.sh`, and review it like
any other change. The GitHub Actions workflows run only the Marketplace validation and
hassfest checks, not the tests, so a Dependabot pull request is a reminder, not a
verified update; run `scripts/check.sh` on it.

`requirements: []` in the manifest is deliberate: `astral` is a Core
dependency and a pin of our own could make Home Assistant install a different
version. Never add a pin for a package Home Assistant already ships; a new
dependency needs a bounded range, a reason and a test against the `hacs.json`
minimum as well as current stable. The `hacs.json` minimum is the oldest
version that installs, not a supported version; support targets current
stable, and older releases get no new fallbacks or tests.

## External documentation and API research

Prefer current primary sources over recollection:

| Resource | Use |
| --- | --- |
| [Home Assistant developer docs](https://developers.home-assistant.io/) | Integration, config-flow, entity and WebSocket APIs. |
| [Home Assistant WebSocket API](https://developers.home-assistant.io/docs/api/websocket) | In-process commands such as the card data API. |
| [Home Assistant Core](https://github.com/home-assistant/core) | Undocumented or version-specific behaviour. |
| [astral](https://github.com/sffjunkie/astral) | Sun position and the observer model. |

Search Core without cloning it; record the upstream revision when a conclusion
is version-sensitive:

```bash
gh search code "use_blueprint" --repo home-assistant/core path:tests --json path --limit 10
gh api /repos/home-assistant/core/contents/homeassistant/components/automation/config.py \
  --jq '.content' | base64 -d
```

## Change checklist

- keep edits targeted: use an editor, or a script that asserts
  `text.count(old) == 1`; then read `git diff` before committing
- `scripts/check.sh` runs from the pre-commit hook on every commit unless the
  exact staged tree and tool and package versions already passed its cached
  run; run it manually when no commit follows immediately (before a PR update
  or merge), and use focused tests while iterating
- a behaviour change that does not move the test count is suspicious
- when a text states a number that also exists as a constant, derive it with a
  placeholder or drop it; do not write it twice

## Pull request checklist

- branch from `main`, keep the change scoped, and open a pull request once
  the change is ready for review
- the pre-commit hook runs `scripts/check.sh` on every commit unless the exact
  staged tree, scripts and tool and package versions already passed its cached
  run; run it again before updating the PR and before merge; docs changes need
  the structural checks (`tests/test_docs.py`), not a live run
- before opening or substantially updating a PR, fetch the current base and
  merge `origin/main` into the feature branch; resolve conflicts locally, then
  rerun `scripts/check.sh` and every affected live scenario on the merged head.
  Repeat the merge and affected checks if the base moves again before merge
- review the full diff before opening the PR and remove unrelated changes;
  meet the testing and live-verification rules in the root `AGENTS.md`, and
  explicitly report any validation that could not be performed
- use a PR title and body that describe the whole current change, with a short
  human-readable summary, the significant changes, verification (commands and,
  for runtime behaviour, the live scenario), and any open risk; one small
  diagram, tree, or diff excerpt is optional when it makes the change clearer
- the PR body describes what and why, not the rounds of review it went through -
  the commits and review threads carry that history; after later commits, check
  that the title, body, and verification still match the current scope, and
  update them when needed; if the work grew beyond its scope, split it into its
  own PR instead of explaining the growth
- for non-trivial changes, compare the original requirements, full diff, tests,
  and PR description against one another in an independent human or automated
  review; identify missing implementation, unsupported or stale claims, and
  missing test evidence before requesting final review
- a maintainer merges after review; GitHub deletes the head branch on merge

## Release

The version lives only in `manifest.json`; `hacs.json` names the install floor,
not a supported version. A release is an explicit action; a merge alone is not
a release:

1. Merge a release pull request that bumps `manifest.json` and turns the
   CHANGELOG's `## Unreleased` section into the `## X.Y.Z (YYYY-MM-DD)` section.
   Do not change the version outside a release.
2. If the repository or release becomes public, scan tracked files and the git
   history for tokens, private keys, home paths, private IPs and unintended
   personal data first, and confirm the visibility change is intended.
3. Tag the merged release commit `vX.Y.Z` and create the GitHub release from it
   with release notes; a stable release is published, not draft or prerelease.
   The installed `gh` does not support `--json isLatest`; verify with `tagName`,
   `isDraft`, `isPrerelease` and the `/releases/latest` endpoint.
4. If the owner approves deploying the release commit, deploy it and verify the
   version reported by the instance and unchanged health and counters.

The changelog is written for the people who install this: one bullet per change
they can see or must act on, and why it matters. No file lists, no review
rounds, no internal work a user cannot notice; `**breaking:**` marks what moves
or needs a step, and it stays complete. A pre-release series that never saw real
use is one section, not one section per build.
