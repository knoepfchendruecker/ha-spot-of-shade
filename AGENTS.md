# ha-spot-of-shade — developer notes

Custom integration **Spot of Shade** for Home Assistant: a grey-scale heatmap
of PV power over the sun's position (x = azimuth, y = elevation, cell =
maximum). The code lives in `custom_components/spot_of_shade/`; installation
and usage live in `README.md`.

This file owns repository-wide behaviour and is the entry point. Topic detail
lives in the linked references; read the one the table names before changing
that area. Give each rule one canonical owner and link to it instead of
copying it, so the documents cannot drift apart.

## Quick start

```bash
git config core.hooksPath .githooks    # once per clone: enables the pre-commit hook
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python pytest
.venv/bin/python -m pytest                     # logic tests, no HA

uv venv --python 3.14 .venv-ha
uv pip install --python .venv-ha/bin/python -r requirements_test.txt
.venv-ha/bin/python -m pytest tests             # the whole suite with HA

scripts/check.sh                # both suites, esbuild bundle freshness, card tests, ruff, mypy, whitespace
scripts/build-card.sh --write   # rebuild custom_components/spot_of_shade/www/spot-of-shade-card.js (esbuild 0.28.2)
```

The automated suite runs against the harness pinned in `requirements_test.txt`;
current stable is checked on the reference instance, and `hacs.json` names the
install floor. Environment detail, the architecture map and the dependency
policy are in `docs/development/development.md`.

## Workflow

- `main` is the release branch. Changes land on a feature branch and through a
  pull request. **Open a PR, push, merge, tag or publish only for the exact
  action the user asked for**; a merged PR is not a release.
- The pre-commit hook refuses commits on `main`. Create a feature branch; use
  `ALLOW_MAIN_COMMIT=1` only for an intentional exception.
- Do not rewrite published history — force-pushing `main`, amending merged
  commits or moving tags — without explicit approval. History is part of the
  repository.
- Commits and pull-request prose are English. A commit written with a model
  carries a `Co-Authored-By: <model-id>` trailer. Order the commits so the
  history reads as a build-up: data/core → logic → presentation → docs.
- Keep the scope of a change. Fix a small, directly related finding in the
  same PR; ask before the change grows the review surface or alters public
  behaviour or architecture. Do not open follow-up issues or pulls without
  approval.
- GitHub deletes the head branch on merge (`delete_branch_on_merge`).

## Testing and verification

- The pre-commit hook runs `scripts/check.sh` on every commit; it skips the
  rerun only for an unchanged staged tree with the same check scripts, tool
  versions and installed environment packages that already passed. Run the full
  script manually before opening or updating a pull request and again before
  merge, or when no commit follows a change; during iteration, focused tests
  are enough. "Green" only counts from a fresh run on the current head; a
  focused file is partial evidence.
- A bug fix starts with a test that fails for the reported reason.
- Changes that only become observable on a running Home Assistant — entity
  states and attributes, rendered images, action behaviour, config or options
  flows — need a check on a live instance: deploy the changed revision,
  exercise the affected path and its failure cases, and record environment,
  Home Assistant version, scenario and observed result in the pull request.
  Static tests and green checks alone are not evidence. Documentation-only
  changes need structural checks (links, sizes, code fences), not a live run.
  If live access is unavailable, report the validation as incomplete instead
  of claiming it was done. Evidence applies to the tested commit; rerun the
  affected scenarios after changes.
- Review findings, human or model, are hypotheses: verify them against the
  current source, tests and contracts, then fix or explain. Never apply a
  finding blindly.

## Core invariants

The full list with rationale is in `docs/development/invariants.md`; these are the
ones a reviewer checks first:

- Sun position only from astral, never from `sun.sun` attributes.
- The azimuth arc wraps; equal azimuth bounds mean the full circle; elevation
  ends at 90°; round to whole degrees before the bounds check.
- A cell stores the **maximum** and the number of measurements. "Never seen"
  is the sentinel; a measured 0 W is a real value with count > 0.
- The image's white point is the brightest cell **in the window**.
- Regridding maps each cell by its centre, keeps the maximum, adds counts and
  drops cells outside the new bounds.
- The crop is presentation only; the grid, the store and the CSV stay whole.
- The store codec is uint32 maxima plus uint16 counts, zlib/base64. A delayed
  save snapshots on the event loop and encodes in a worker thread.
- The sampler measures at `state.last_changed`, deduplicates and keeps a 60 s
  minimum spacing; liveness follows `last_reported`. A reset does not re-read
  the standing value.
- Units are converted, never guessed; a negative value is stored as a measured
  0 W.
- Imports validate before any reset; the three actions (`import_history`,
  `export_csv`, `export_horizon`) are admin-only. Exports write no files.

## Reference map

| Task | Read |
| --- | --- |
| Grid, codec, renderer, crop, horizon, sampler, store, known limits | `docs/development/invariants.md` |
| Config/options/reconfigure flows, entities, recorder, events, store mechanics | `docs/development/home-assistant.md` |
| Environment, architecture map, contract tests, brand assets, dependencies, API research, change and PR checklists | `docs/development/development.md` |
| User-facing German/English terms and rejected variants | [Glossary](docs/development/glossary.md) |
| Test harness, fixtures, regression rules | `tests/AGENTS.md` |
| Installation, configuration, actions, user-facing limits | `README.md` |
| How the picture works, imports, horizon, data, troubleshooting, limits | `README.md` → `docs/` |
| Release preparation (version, changelog, tag) | `CHANGELOG.md`, `docs/development/development.md` |

## Language and terminology

The integration ships English and German: `strings.json` and
`translations/en.json` are the English source, `translations/de.json` the
German one. Which language a surface shows depends on the surface, not on this
file:

- forms, options, selectors, entity state labels and repair issues follow the
  **user's** language (frontend);
- persistent notifications, import-failure messages and the PNG's compass
  letters follow the **instance** language (`hass.config.language`,
  `messages.py`, `image.py`);
- entity names are created **once at setup** in the instance language and
  stored in the registry; a later language change does not rename them;
- an action raised with a `translation_key` stringifies in English
  backend-side, and the frontend re-renders it per user;
- the Lovelace card has its own `STRINGS` table and follows the **user's**
  language (`uiLanguage()`).

Flow texts avoid decimal fractions: durations are whole seconds, memory is
whole MB or KB, and degrees are whole numbers, so there is no decimal separator
to localise.

Product prose is English: code, comments, docstrings, tests, `README.md`,
`docs/`, CHANGELOG and GitHub. The repository carries no German prose outside
`translations/de.json` and the terminology table in
[the glossary](docs/development/glossary.md).

Home Assistant renamed services to **actions**: the *call* is an action
(English "action", German "Aktion"), while the configured instance is a
**service** (English "service", German "Dienst"). Home Assistant takes that
word from `integration_type: service` in `manifest.json` - the label the
integrations page and its add button show - and `DeviceEntryType.SERVICE` in
`entity.py`, the type badge of the device; the texts the frontend renders use
it too. Code identifiers keep `service` where Home Assistant does.

Settled user-facing terms, the words kept in English in `de.json`, rejected
variants and the copy-review steps live in
[the glossary](docs/development/glossary.md). Read it before adding or changing
user-visible text or any public name: action fields and responses, config and
options keys, WebSocket and card API fields, entity attributes and user-facing
docs. New public names use `cell`, `grid width` or, for the horizon export,
`section`, never `bin` or `bucket`; update the glossary when the owner settles
a term.
