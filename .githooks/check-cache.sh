#!/usr/bin/env bash
# Shared cache helpers for .githooks/pre-commit and scripts/check.sh.
# Source this file from inside the repository root.

CHECK_CACHE_VERSION=1

opencode_check_fingerprint() {
  local tree="$1"
  {
    printf '%s\n' "$CHECK_CACHE_VERSION" "$tree"
    git hash-object scripts/check.sh
    git hash-object .githooks/pre-commit
    git hash-object .githooks/check-cache.sh
    .venv/bin/python --version 2>&1
    .venv/bin/python -c 'import importlib.metadata as m; print("\n".join(sorted(d.metadata["Name"]+"=="+d.version for d in m.distributions())))'
    .venv-ha/bin/python --version 2>&1
    .venv-ha/bin/python -c 'import importlib.metadata as m; print("\n".join(sorted(d.metadata["Name"]+"=="+d.version for d in m.distributions())))'
    if command -v deno >/dev/null 2>&1; then
      deno --version
    else
      echo "deno-missing"
    fi
    uvx ruff --version 2>/dev/null || echo "ruff-missing"
    .venv-ha/bin/python -m mypy --version 2>/dev/null || echo "mypy-missing"
  } | git hash-object --stdin
}

opencode_check_worktree_tree() {
  local tmp_index
  tmp_index="$(mktemp "${TMPDIR:-/tmp}/opencode-check-index.XXXXXX")" || return 1
  if ! GIT_INDEX_FILE="$tmp_index" git read-tree HEAD 2>/dev/null ||
    ! GIT_INDEX_FILE="$tmp_index" git add -A 2>/dev/null ||
    ! GIT_INDEX_FILE="$tmp_index" git write-tree 2>/dev/null; then
    rm -f "$tmp_index"
    return 1
  fi
  rm -f "$tmp_index"
}

opencode_check_record_cache() {
  git rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0
  local tree fingerprint
  tree="$(opencode_check_worktree_tree)" || return 0
  [ -n "$tree" ] || return 0
  fingerprint="$(opencode_check_fingerprint "$tree")" || return 0
  printf '%s\n' "$fingerprint" \
    >"$(git rev-parse --git-dir)/opencode-check-cache" || return 0
}
