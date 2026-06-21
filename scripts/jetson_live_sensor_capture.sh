#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.8}"
DRIVER_ROOT="${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-live-sensor}"
OUTPUT_DIR="${OUTPUT_DIR:-$HOME/fingerprint-edge-sensor-captures}"
DEBUG_PREVIEW_DIR="${DEBUG_PREVIEW_DIR:-$OUTPUT_DIR/debug-preview}"
SUBJECT_ID="${SUBJECT_ID:-sensor-live}"
FINGER_ID="${FINGER_ID:-10}"
MODE="${MODE:-enroll}"
CAPTURE_DURATION="${CAPTURE_DURATION:-8}"
WAIT_FOR_FINGER_TIMEOUT="${WAIT_FOR_FINGER_TIMEOUT:-20}"
ATTEMPTS="${ATTEMPTS:-3}"
WAIT_BEFORE_CAPTURE="${WAIT_BEFORE_CAPTURE:-5}"

export MDGT_IBSCAN_LIB_DIR="${MDGT_IBSCAN_LIB_DIR:-/opt/IBScanUltimate/lib}"
export PYTHONPATH="$ROOT_DIR/src:$DRIVER_ROOT${PYTHONPATH:+:$PYTHONPATH}"

echo "[live-capture] host=$(hostname)"
echo "[live-capture] python=$($PYTHON_BIN --version 2>&1)"
echo "[live-capture] driver_root=$DRIVER_ROOT"
echo "[live-capture] output_dir=$OUTPUT_DIR"
echo "[live-capture] debug_preview_dir=$DEBUG_PREVIEW_DIR"
echo "[live-capture] state_dir=$STATE_DIR"
echo "[live-capture] subject_id=$SUBJECT_ID finger_id=$FINGER_ID mode=$MODE"
echo "[live-capture] attempts=$ATTEMPTS capture_duration=${CAPTURE_DURATION}s wait_for_finger_timeout=${WAIT_FOR_FINGER_TIMEOUT}s"

mkdir -p "$OUTPUT_DIR" "$DEBUG_PREVIEW_DIR"

echo
echo "[live-capture] probe"
"$PYTHON_BIN" -m fingerprint_edge.cli sensor-probe

for attempt in $(seq 1 "$ATTEMPTS"); do
  echo
  echo "[live-capture] attempt $attempt/$ATTEMPTS"
  echo "[live-capture] place finger on the IBScan scanner now"
  if [[ "$WAIT_BEFORE_CAPTURE" != "0" ]]; then
    sleep "$WAIT_BEFORE_CAPTURE"
  fi
  debug_preview="$DEBUG_PREVIEW_DIR/${SUBJECT_ID}_${FINGER_ID}_attempt${attempt}.pgm"

  set +e
  output="$(
    "$PYTHON_BIN" -m fingerprint_edge.cli sensor-capture \
      --driver-root "$DRIVER_ROOT" \
      --mode "$MODE" \
      --capture-duration "$CAPTURE_DURATION" \
      --wait-for-finger-timeout "$WAIT_FOR_FINGER_TIMEOUT" \
      --debug-preview-image "$debug_preview" \
      --output-dir "$OUTPUT_DIR" \
      --state-dir "$STATE_DIR" \
      --subject-id "$SUBJECT_ID" \
      --finger-id "$FINGER_ID"
  )"
  rc=$?
  set -e

  printf '%s\n' "$output"

  set +e
  CAPTURE_OUTPUT="$output" "$PYTHON_BIN" - <<'PY'
import json
import os
import sys

payload = json.loads(os.environ["CAPTURE_OUTPUT"])
events = payload.get("sensor_events") or {}
latest_preview = events.get("latest_preview") or {}
if payload.get("ok"):
    saved = payload.get("saved_image", {}).get("path")
    enrollment = payload.get("registered_enrollment", {}).get("id")
    print({
        "capture_ok": True,
        "capture_source": payload.get("capture_source"),
        "saved_image": saved,
        "enrollment_id": enrollment,
        "debug_preview_image": payload.get("debug_preview_image", {}).get("path"),
        "latest_preview": latest_preview,
    })
    raise SystemExit(0)

print({
    "capture_ok": False,
    "capture_source": payload.get("capture_source"),
    "error": payload.get("error"),
    "device_opened": bool(payload.get("device_info", {}).get("serial_number")),
    "serial": payload.get("device_info", {}).get("serial_number"),
    "preview_count": events.get("preview_count"),
    "latest_preview": {
        "width": latest_preview.get("width"),
        "height": latest_preview.get("height"),
        "bytes": latest_preview.get("bytes"),
        "mean": latest_preview.get("mean"),
        "stddev": latest_preview.get("stddev"),
    },
    "debug_preview_image": payload.get("debug_preview_image", {}).get("path"),
    "finger_count_events": events.get("finger_count_events"),
    "finger_quality_events": events.get("finger_quality_events"),
})
raise SystemExit(1)
PY
  parsed_rc=$?
  set -e

  if [[ "$parsed_rc" == "0" ]]; then
    echo "[live-capture] success"
    exit 0
  fi

  if [[ "$rc" != "0" ]]; then
    echo "[live-capture] capture command returned non-zero rc=$rc"
  fi
done

echo "[live-capture] no successful capture after $ATTEMPTS attempts"
exit 1
