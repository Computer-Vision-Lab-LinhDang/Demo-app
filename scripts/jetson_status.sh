#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3.8}"
DEVICE_ID="${DEVICE_ID:-$(hostname)}"
MODE="${MODE:-online_managed}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-acceptance}"
ARTIFACT_DIR="${ARTIFACT_DIR:-$HOME/fingerprint-edge-artifacts/flare-onnx-v0}"
FLARE_ROOT="${FLARE_ROOT:-$HOME/infer_FLARE}"
FLARE_PYTHON_BIN="${FLARE_PYTHON_BIN:-$HOME/fingerprint-edge-flare-venv/bin/python}"
TRTEXEC="${TRTEXEC:-/usr/src/tensorrt/bin/trtexec}"

export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

ARGS=(
  --device-id "$DEVICE_ID"
  --mode "$MODE"
  --state-dir "$STATE_DIR"
  --artifact-dir "$ARTIFACT_DIR"
  --flare-root "$FLARE_ROOT"
  --trtexec "$TRTEXEC"
)

if [[ -x "$FLARE_PYTHON_BIN" ]]; then
  ARGS+=(--flare-python "$FLARE_PYTHON_BIN")
fi

if [[ "${BENCHMARK_ARTIFACTS:-0}" == "1" ]]; then
  ARGS+=(--benchmark-artifacts)
fi

if [[ "${SKIP_SENSOR:-0}" == "1" ]]; then
  ARGS+=(--skip-sensor)
fi

"$PYTHON_BIN" -m fingerprint_edge.cli edge-status "${ARGS[@]}"
