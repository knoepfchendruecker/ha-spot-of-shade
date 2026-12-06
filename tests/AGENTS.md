# Test guidance

Read this for any change under `tests/` or when adding a regression test.

## Two environments

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python pytest
.venv/bin/python -m pytest                     # logic tests, no HA

uv venv --python 3.14 .venv-ha
uv pip install --python .venv-ha/bin/python -r requirements_test.txt
.venv-ha/bin/python -m pytest tests             # the whole suite with HA

scripts/check.sh                # both suites, ruff, mypy, whitespace
```

The Home Assistant harness only exists in `.venv-ha`
(`pytest-homeassistant-custom-component` pins Home Assistant itself). The logic
tests run without Home Assistant.

## Harness facts that cost time

- `tests/conftest.py` registers `custom_components/spot_of_shade` as the package
  `spot_of_shade`, so the Home Assistant free modules stay importable without
  `homeassistant`.
- `tests/test_integration.py` and `tests/test_features.py` need the harness;
  everything else must stay runnable in the 3.13 environment.
- Sampling tests freeze the clock at `NOON` and give the entry a fixed location:
  the harness home is San Diego, where the sun is below the elevation window
  during most UTC hours, and two values set at the same frozen instant share
  `last_updated` (the sampler then sees no measurement).
- `tests/test_contracts.py` parses the source instead of importing it: every
  `CONF_*` a flow step reads must be declared in the schema that step shows,
  every key a service handler reads must be in its registered schema, and every
  form/service field needs `data.<key>`/`data_description.<key>`/
  `fields.<key>.name` in `strings.json`, `translations/en.json` and
  `translations/de.json`.
- `tests/test_docs.py` keeps the agent and user documentation honest: size
  budgets, resolvable relative links, balanced code fences, no stale local paths.

## Rules

- A bug fix starts with a test that fails for the reported reason, then the
  minimal fix. A behaviour change that does not move the test count is
  suspicious; say why when it does not.
- "Green" only counts from a fresh run of the relevant suite on the current
  head; a focused file is partial evidence. Run `scripts/check.sh` before a
  commit and again before merge.
- Fixtures belong next to the test that uses them; a shared fixture belongs in
  `conftest.py` only when more than one module needs it.
- Tests are English, like the rest of the product prose.
