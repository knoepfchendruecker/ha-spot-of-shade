#!/usr/bin/env bash
# Everything that has to pass before a commit.
#
# One command on purpose: the steps that get skipped are the ones typed by hand.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== logic tests (no Home Assistant)"
.venv/bin/python -m pytest

echo "== integration tests (Home Assistant harness)"
.venv-ha/bin/python -m pytest tests

echo "== ruff"
uvx ruff check custom_components/wattmap tests scripts --select F,E9,I

echo "== whitespace"
git diff --check

echo "== ok"
