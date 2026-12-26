#!/usr/bin/env bash
# Coverage of the card module across tests/js. A view, not a gate, like
# scripts/coverage.sh: it shows which decisions still lack a test. Deno writes
# the summary plus lcov.info and html/index.html into the coverage directory.
set -euo pipefail
cd "$(dirname "$0")/.."

COVERAGE_DIR="${TMPDIR:-/tmp}/spot_of_shade-deno-coverage"
INCLUDE="custom_components/spot_of_shade/www/spot-of-shade-card.js"
rm -rf "$COVERAGE_DIR"

deno test --no-lock --coverage="$COVERAGE_DIR" tests/js
deno coverage "$COVERAGE_DIR" --include="$INCLUDE"
