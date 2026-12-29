#!/usr/bin/env bash
# Lint only the Python files that differ from the base branch, so new code cannot add findings
# while existing code is left alone. Usage: scripts/lint_changed_python.sh [base-ref]
set -euo pipefail
base="${1:-origin/main}"
mapfile -t files < <(git diff --name-only --diff-filter=ACMR "${base}...HEAD" -- '*.py')
if [ "${#files[@]}" -eq 0 ]; then
  echo "No Python files changed against ${base}."
  exit 0
fi
echo "Linting ${#files[@]} changed Python file(s)."
ruff check --no-cache "${files[@]}"
