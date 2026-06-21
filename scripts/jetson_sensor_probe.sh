#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3.8}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

echo "[sensor] host=$(hostname)"
echo "[sensor] kernel=$(uname -a)"
echo "[sensor] python=$($PYTHON_BIN --version 2>&1 || true)"

echo "[sensor] usb devices"
lsusb || true

echo "[sensor] ibscan libraries"
ls -la /opt/IBScanUltimate/lib 2>/dev/null || true

echo "[sensor] common library paths"
ldconfig -p 2>/dev/null | grep -Ei 'IBScan|NFIQ' || true

echo "[sensor] python ctypes load probe"
"$PYTHON_BIN" - <<'PY' || true
from ctypes import CDLL

for path in (
    "/opt/IBScanUltimate/lib/libIBScanUltimate.so",
    "/opt/IBScanUltimate/lib/libIBScanNFIQ2.so",
):
    try:
        CDLL(path)
        print(path, "OK")
    except Exception as exc:
        print(path, "ERR", type(exc).__name__, exc)
PY

echo "[sensor] structured platform probe"
"$PYTHON_BIN" -m fingerprint_edge.cli sensor-probe || true

if [[ "${RUN_SENSOR_CAPTURE:-0}" == "1" ]]; then
  echo "[sensor] structured platform capture"
  CAPTURE_ARGS=(
    --driver-root "${IBSCAN_DRIVER_ROOT:-/home/binhan1/SDK-Fingerprint-sensor/jetson-nano-fingerpint}"
    --output-dir "${SENSOR_OUTPUT_DIR:-$HOME/fingerprint-edge-sensor-captures}"
  )
  if [[ -n "${SENSOR_STATE_DIR:-}" ]]; then
    CAPTURE_ARGS+=(--state-dir "$SENSOR_STATE_DIR")
  fi
  if [[ -n "${SENSOR_SUBJECT_ID:-}" ]]; then
    CAPTURE_ARGS+=(--subject-id "$SENSOR_SUBJECT_ID")
  fi
  if [[ -n "${SENSOR_FINGER_ID:-}" ]]; then
    CAPTURE_ARGS+=(--finger-id "$SENSOR_FINGER_ID")
  fi
  "$PYTHON_BIN" -m fingerprint_edge.cli sensor-capture \
    "${CAPTURE_ARGS[@]}" || true
fi
