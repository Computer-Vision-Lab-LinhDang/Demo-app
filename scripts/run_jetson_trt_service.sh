#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$HOME/fingerprint-edge-platform}"
PYTHON_BIN="${JETSON_TRT_PYTHON_BIN:-$HOME/fingerprint-jetson-nano/venv/bin/python}"
HOST="${JETSON_TRT_SERVICE_HOST:-127.0.0.1}"
PORT="${JETSON_TRT_SERVICE_PORT:-8765}"

cd "$PROJECT_ROOT"
exec env PYTHONPATH="$PROJECT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" \
  "$PYTHON_BIN" -m fingerprint_edge.cli jetson-trt-service \
  --host "$HOST" \
  --port "$PORT"
