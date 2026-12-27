#!/usr/bin/env bash
# Build or check the Lovelace card bundle from www/src with the pinned esbuild.
set -euo pipefail
cd "$(dirname "$0")/.."

EXPECTED_ESBUILD="0.28.2"
ESBUILD_BIN="${ESBUILD:-esbuild}"
SRC="custom_components/spot_of_shade/www/src/index.js"
OUT="custom_components/spot_of_shade/www/spot-of-shade-card.js"
MODE="${1:---check}"

if [ "$MODE" != "--check" ] && [ "$MODE" != "--write" ]; then
  echo "usage: scripts/build-card.sh [--check|--write]" >&2
  exit 2
fi

if ! command -v "$ESBUILD_BIN" >/dev/null 2>&1 && [ ! -x "$ESBUILD_BIN" ]; then
  echo "esbuild $EXPECTED_ESBUILD is required (found no '$ESBUILD_BIN' on PATH or ESBUILD)" >&2
  echo "Install the official binary from the esbuild $EXPECTED_ESBUILD release or 'brew install esbuild' and keep the version pin." >&2
  exit 1
fi
version="$("$ESBUILD_BIN" --version)"
if [ "$version" != "$EXPECTED_ESBUILD" ]; then
  echo "esbuild $EXPECTED_ESBUILD is required, found $version" >&2
  echo "Update EXPECTED_ESBUILD in scripts/build-card.sh and rebuild with --write when bumping the tool." >&2
  exit 1
fi

tmpdir="$(mktemp -d "${TMPDIR:-/tmp}/spot-of-shade-card.XXXXXX")"
trap 'rm -rf "$tmpdir"' EXIT
tmp="$tmpdir/spot-of-shade-card.js"
banner="/* Generated from www/src by scripts/build-card.sh with esbuild $EXPECTED_ESBUILD; do not edit. */"
banner+=$'\n// deno-lint-ignore-file no-var no-empty'
"$ESBUILD_BIN" "$SRC" \
  --bundle --format=esm --target=es2022 --charset=utf8 --log-level=warning \
  --banner:js="$banner" --outfile="$tmp"

if [ "$MODE" = "--write" ]; then
  cp "$tmp" "$OUT"
  echo "wrote $OUT"
else
  if [ ! -f "$OUT" ]; then
    echo "$OUT is missing; run scripts/build-card.sh --write" >&2
    exit 1
  fi
  if ! cmp -s "$tmp" "$OUT"; then
    echo "$OUT is stale relative to www/src; run scripts/build-card.sh --write" >&2
    diff -u "$OUT" "$tmp" | head -80 >&2 || true
    exit 1
  fi
  echo "$OUT is up to date"
fi
