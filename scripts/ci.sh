#!/usr/bin/env bash
# CI single source of truth — lokalno i GitHub Actions (Task 13) pozivaju iste komande.
# U vecini okruzenja .venv/bin je na PATH-u; ovde je eksplicitan.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
echo "python: $($PY -c 'import sys; print(sys.version.split()[0])')"

echo "--- ruff ---"
"$ROOT/.venv/bin/ruff" check src/ tests/

echo "--- pytest (unit + schema, bez e2e) ---"
"$ROOT/.venv/bin/pytest" tests/unit tests/scripts -p no:cacheprovider

echo "--- house rules (merge) ---"
bash scripts/check_house_rules.sh merge

echo "--- verify_commands ---"
"$PY" scripts/verify_commands.py

echo "--- check_labels (PRILOG) ---"
"$ROOT/.venv/bin/python" scripts/check_labels.py

echo "=== CI OK ==="