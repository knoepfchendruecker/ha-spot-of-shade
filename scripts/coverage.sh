#!/usr/bin/env bash
# Per-module coverage over both suites. A view, not a gate: the quality-scale
# rule asks for more than 95 % per module, and this shows where the tests are thin.
set -euo pipefail
cd "$(dirname "$0")/.."

COVERAGE_FILE="${TMPDIR:-/tmp}/spot_of_shade-coverage"
export COVERAGE_FILE PYTHONDONTWRITEBYTECODE=1
rm -f "$COVERAGE_FILE"

# `.venv-ha` has the Home Assistant harness, so every test runs there; the
# Home Assistant dependent modules skip when the harness is missing.
.venv-ha/bin/python -m pytest tests -q -p no:cacheprovider \
  --cov=custom_components/spot_of_shade --cov-report=
.venv-ha/bin/python -m coverage report -m
