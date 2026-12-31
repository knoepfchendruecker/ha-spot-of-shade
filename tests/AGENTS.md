# Test guidance

Read this for any change under `tests/` or when adding a regression test.

## Two environments

The commands are canonical in
[`docs/development/development.md`](../docs/development/development.md#environment-and-commands).
The Home Assistant harness only exists in `.venv-ha`
(`pytest-homeassistant-custom-component` pins Home Assistant itself); the logic
tests run without Home Assistant.

## Harness facts that cost time

- `tests/conftest.py` registers `custom_components/spot_of_shade` as the package
  `spot_of_shade`, so the Home Assistant free modules stay importable without
  `homeassistant`.
- Tests that need the harness (modules using `HomeAssistant` or `hass`
  fixtures, with shared helpers in `tests/support.py`) are skipped without it;
  everything else must stay runnable in the 3.13 environment. The merge-policy
  tests in `test_import_merge.py` use `astral` for `SunPositioner` and skip
  without it.
- Sampling tests freeze the clock at `NOON` and give the entry a fixed location:
  the harness home is San Diego, where the sun is below the elevation window
  during most UTC hours, and two values set at the same frozen instant share
  `last_updated` (the sampler then sees no measurement).
- `tests/test_contracts.py` parses the source instead of importing it: every
  `CONF_*` a flow step reads must be declared in the schema that step shows,
  every key a service handler reads must be in its registered schema, and every
  form/service field needs `data.<key>`/`data_description.<key>`/
  `fields.<key>.name` in `strings.json`, `translations/en.json` and
  `translations/de.json`; `translations/en.json` must also equal
  `strings.json`. The same file renders every message with sample placeholders,
  requires identical placeholder sets across the three files, and rejects a
  German string that is still English unless `SAME_IN_BOTH` lists it. The
  separate `notifications/en.json` and `notifications/de.json` carry the same
  key and placeholder checks.
- Home Assistant validates flow input through `probatio` schemas and selectors
  before a step handler runs. Tests for validation errors submit the payload
  the frontend sends through `hass.config_entries.flow.async_configure`, not
  only `async_step_*`: direct calls bypass schema handling and raw schema
  errors (see `test_location_step_rejects_an_empty_selection` in
  `tests/test_config_flow.py`).
- `tests/test_docs.py` keeps the agent and user documentation honest: size
  budgets, resolvable relative links, balanced code fences, no stale local paths,
  paired Marketplace exclusion markers, and a self-contained Marketplace README.
- `tests/js/` holds the Lovelace card's logic tests (`deno test --no-lock
  tests/js`; `scripts/coverage-js.sh` shows module coverage as a view, not a
  gate). They import the source modules under
  `custom_components/spot_of_shade/www/src/`, whose element
  registration lives only in `index.js` and runs when `customElements` exists,
  so the pure helpers, payload decoding, config and text functions, the editor
  contract and the load/start guards run without a DOM. The load tests use
  prototype objects with stubbed rendering methods; do not add a DOM shim
  there. The optional Playwright smoke test in `browser_tests/` checks bundle
  loading, canvas painting without `getImageData` or `willReadFrequently`
  warnings and one hover tooltip against `dev/card-preview.html`. Beyond that
  smoke test, other painting details, pointer and keyboard handling, themes,
  resize observers and editor persistence still need a manual browser check
  when those paths change.
  `tests/js/card-editor-contract.test.js` renders the editor templates in both
  languages and reads `_render`/`_changed` via `Function.prototype.toString`,
  so the Deno test command needs no read permission.

## Rules

The behavioural rules (regression test first, fresh run on the current head,
review findings are hypotheses) are in the root `AGENTS.md`; this file owns the
harness facts. Fixtures belong next to the test that uses them; a shared
fixture belongs in `conftest.py` only when more than one module needs it. Tests
are English, like the rest of the product prose.
