#!/usr/bin/env bash
# Everything that has to pass before a commit.
#
# One command on purpose: the steps that get skipped are the ones typed by hand.
# The card browser smoke test is optional because it needs Playwright's browser.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== logic tests (no Home Assistant)"
.venv/bin/python -m pytest

echo "== integration tests (Home Assistant harness)"
.venv-ha/bin/python -m pytest tests

echo "== card bundle"
scripts/build-card.sh --check

echo "== card logic tests (deno)"
if command -v deno >/dev/null 2>&1; then
  deno lint tests/js custom_components/spot_of_shade/www/src custom_components/spot_of_shade/www/spot-of-shade-card.js
  deno test --no-lock tests/js
else
  echo "deno not on PATH - skipped (see docs/development/development.md)"
fi

echo "== card browser smoke"
if [ -x .venv-browser/bin/python ]; then
  scripts/check-browser.sh
else
  echo ".venv-browser not installed - skipped (see docs/development/development.md)"
fi

echo "== ruff"
# the rule set lives in pyproject.toml ([tool.ruff.lint]), not here
uvx ruff check custom_components/spot_of_shade tests browser_tests scripts

echo "== mypy (strict)"
# the settings live in pyproject.toml ([tool.mypy]); the HA environment is needed
# because the integration is typed against Home Assistant itself
.venv-ha/bin/python -m mypy

echo "== whitespace"
git diff --check
if ! git diff --cached --quiet; then
  git diff --cached --check
fi

if [ "${OPENCODE_CHECK_FROM_HOOK:-}" != "1" ]; then
  # Seed the pre-commit cache for the working tree so a following commit on
  # the same content does not rerun the full check.
  # shellcheck source=.githooks/check-cache.sh
  source .githooks/check-cache.sh
  opencode_check_record_cache
fi

echo "== ok"
