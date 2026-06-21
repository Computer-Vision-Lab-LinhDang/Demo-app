#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.8}"
DRIVER_ROOT="${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}"
OUTPUT_DIR="${OUTPUT_DIR:-$HOME/fingerprint-edge-sensor-captures/debug-preview}"
DURATION="${DURATION:-10}"
SAMPLE_INTERVAL="${SAMPLE_INTERVAL:-1}"
OUTPUT_IMAGE="${OUTPUT_IMAGE:-$OUTPUT_DIR/monitor-latest.pgm}"

export MDGT_IBSCAN_LIB_DIR="${MDGT_IBSCAN_LIB_DIR:-/opt/IBScanUltimate/lib}"
export PYTHONPATH="$ROOT_DIR/src:$DRIVER_ROOT${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p "$OUTPUT_DIR"

echo "[preview-monitor] host=$(hostname)"
echo "[preview-monitor] python=$($PYTHON_BIN --version 2>&1)"
echo "[preview-monitor] driver_root=$DRIVER_ROOT"
echo "[preview-monitor] duration=${DURATION}s sample_interval=${SAMPLE_INTERVAL}s"
echo "[preview-monitor] output_image=$OUTPUT_IMAGE"

"$PYTHON_BIN" -m fingerprint_edge.cli sensor-preview-monitor \
  --driver-root "$DRIVER_ROOT" \
  --duration "$DURATION" \
  --sample-interval "$SAMPLE_INTERVAL" \
  --output-image "$OUTPUT_IMAGE"
