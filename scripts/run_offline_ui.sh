#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

cd "${ROOT_DIR}"
exec "${PYTHON_BIN}" "${ROOT_DIR}/apps/offline-ui/run_offline_ui.py"
