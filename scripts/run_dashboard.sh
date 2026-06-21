#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-5173}"

cd "${ROOT_DIR}/apps/dashboard"
exec "${PYTHON_BIN}" -m http.server "${PORT}" --bind "${HOST}"
