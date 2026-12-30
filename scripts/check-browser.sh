#!/usr/bin/env bash
# Browser smoke test for the Lovelace card, using the optional Playwright env.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${SPOT_BROWSER_PYTHON:-.venv-browser/bin/python}"
if [ ! -x "$PYTHON" ]; then
  echo "browser environment missing: create .venv-browser (see docs/development/development.md)" >&2
  exit 1
fi

scripts/build-card.sh --check
"$PYTHON" browser_tests/test_card_preview.py
