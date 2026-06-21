#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.8}"
FLARE_PYTHON_BIN="${FLARE_PYTHON_BIN:-$HOME/fingerprint-edge-flare-venv/bin/python}"
DRIVER_ROOT="${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-live-sensor-flare}"
OUTPUT_DIR="${OUTPUT_DIR:-$HOME/fingerprint-edge-sensor-captures/live-flare}"
DEBUG_PREVIEW_DIR="${DEBUG_PREVIEW_DIR:-$OUTPUT_DIR/debug-preview}"
SUBJECT_ID="${SUBJECT_ID:-sensor-live-flare}"
FINGER_ID="${FINGER_ID:-10}"
CAPTURE_DURATION="${CAPTURE_DURATION:-8}"
WAIT_FOR_FINGER_TIMEOUT="${WAIT_FOR_FINGER_TIMEOUT:-20}"
ATTEMPTS="${ATTEMPTS:-3}"
WAIT_BEFORE_CAPTURE="${WAIT_BEFORE_CAPTURE:-5}"
FLARE_ROOT="${FLARE_ROOT:-$HOME/infer_FLARE}"
WORK_DIR="${WORK_DIR:-$HOME/fingerprint-flare-work-live-sensor}"
GPU_ID="${GPU_ID:-0}"
TOP_K="${TOP_K:-5}"
FLARE_NUM_WORKERS="${FLARE_NUM_WORKERS:-0}"
FLARE_BATCH_SIZE="${FLARE_BATCH_SIZE:-32}"
FLARE_TIMEOUT_SECONDS="${FLARE_TIMEOUT_SECONDS:-240}"
KEEP_WORK="${KEEP_WORK:-1}"

export MDGT_IBSCAN_LIB_DIR="${MDGT_IBSCAN_LIB_DIR:-/opt/IBScanUltimate/lib}"
export PYTHONPATH="$ROOT_DIR/src:$DRIVER_ROOT${PYTHONPATH:+:$PYTHONPATH}"

echo "[live-sensor-flare] host=$(hostname)"
echo "[live-sensor-flare] capture_python=$($PYTHON_BIN --version 2>&1)"
echo "[live-sensor-flare] flare_python=$($FLARE_PYTHON_BIN --version 2>&1 || true)"
echo "[live-sensor-flare] driver_root=$DRIVER_ROOT"
echo "[live-sensor-flare] state_dir=$STATE_DIR"
echo "[live-sensor-flare] output_dir=$OUTPUT_DIR"
echo "[live-sensor-flare] subject_id=$SUBJECT_ID finger_id=$FINGER_ID"
echo "[live-sensor-flare] attempts=$ATTEMPTS capture_duration=${CAPTURE_DURATION}s wait_for_finger_timeout=${WAIT_FOR_FINGER_TIMEOUT}s"
echo "[live-sensor-flare] flare_timeout=${FLARE_TIMEOUT_SECONDS}s"

mkdir -p "$OUTPUT_DIR" "$DEBUG_PREVIEW_DIR"
"$PYTHON_BIN" -m fingerprint_edge.cli init --state-dir "$STATE_DIR"

echo
echo "[live-sensor-flare] probe"
"$PYTHON_BIN" -m fingerprint_edge.cli sensor-probe

capture_meta=""
for attempt in $(seq 1 "$ATTEMPTS"); do
  echo
  echo "[live-sensor-flare] capture attempt $attempt/$ATTEMPTS"
  echo "[live-sensor-flare] place finger on the IBScan scanner now"
  if [[ "$WAIT_BEFORE_CAPTURE" != "0" ]]; then
    sleep "$WAIT_BEFORE_CAPTURE"
  fi

  output_image="$OUTPUT_DIR/${SUBJECT_ID}_${FINGER_ID}_attempt${attempt}.pgm"
  debug_preview="$DEBUG_PREVIEW_DIR/${SUBJECT_ID}_${FINGER_ID}_attempt${attempt}.pgm"
  meta_file="$(mktemp)"

  set +e
  output="$(
    "$PYTHON_BIN" -m fingerprint_edge.cli sensor-capture \
      --driver-root "$DRIVER_ROOT" \
      --mode enroll \
      --capture-duration "$CAPTURE_DURATION" \
      --wait-for-finger-timeout "$WAIT_FOR_FINGER_TIMEOUT" \
      --output-image "$output_image" \
      --debug-preview-image "$debug_preview" \
      --output-dir "$OUTPUT_DIR" \
      --state-dir "$STATE_DIR" \
      --subject-id "$SUBJECT_ID" \
      --finger-id "$FINGER_ID"
  )"
  capture_rc=$?
  set -e

  printf '%s\n' "$output"

  set +e
  CAPTURE_OUTPUT="$output" CAPTURE_META_FILE="$meta_file" "$PYTHON_BIN" - <<'PY'
import json
import os
from pathlib import Path

payload = json.loads(os.environ["CAPTURE_OUTPUT"])
events = payload.get("sensor_events") or {}
latest_preview = events.get("latest_preview") or {}
if not payload.get("ok"):
    print({
        "capture_ok": False,
        "error": payload.get("error"),
        "capture_source": payload.get("capture_source"),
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
    })
    raise SystemExit(1)

saved = payload.get("saved_image") or {}
enrollment = payload.get("registered_enrollment") or {}
meta = {
    "saved_image": saved.get("path"),
    "enrollment_id": enrollment.get("id"),
    "sample_path": enrollment.get("sample_path"),
    "subject_id": enrollment.get("subject_id"),
    "finger_id": enrollment.get("finger_id"),
    "debug_preview_image": payload.get("debug_preview_image", {}).get("path"),
}
assert meta["saved_image"], payload
assert meta["sample_path"], payload
assert meta["enrollment_id"], payload
Path(os.environ["CAPTURE_META_FILE"]).write_text(json.dumps(meta, sort_keys=True), encoding="utf-8")
print({"capture_ok": True, **meta})
PY
  parsed_rc=$?
  set -e

  if [[ "$parsed_rc" == "0" ]]; then
    capture_meta="$meta_file"
    break
  fi

  rm -f "$meta_file"
  if [[ "$capture_rc" != "0" ]]; then
    echo "[live-sensor-flare] capture command returned non-zero rc=$capture_rc"
  fi
done

if [[ -z "$capture_meta" ]]; then
  echo "[live-sensor-flare] no successful sensor capture; skip FLARE match"
  exit 1
fi

probe_image="$("$PYTHON_BIN" - "$capture_meta" <<'PY'
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(payload["saved_image"])
PY
)"

echo
echo "[live-sensor-flare] registered enrollments"
"$PYTHON_BIN" -m fingerprint_edge.cli list-enrollments \
  --state-dir "$STATE_DIR" \
  --subject-id "$SUBJECT_ID" \
  --finger-id "$FINGER_ID"

echo
echo "[live-sensor-flare] FLARE match using captured image as probe"
match_args=(
  -m fingerprint_edge.cli match
  --state-dir "$STATE_DIR"
  --probe-image "$probe_image"
  --flare-root "$FLARE_ROOT"
  --work-dir "$WORK_DIR"
  --gpu "$GPU_ID"
  --top-k "$TOP_K"
  --timeout-seconds "$FLARE_TIMEOUT_SECONDS"
  --flare-num-workers "$FLARE_NUM_WORKERS"
  --flare-batch-size "$FLARE_BATCH_SIZE"
)
if [[ "$KEEP_WORK" == "1" ]]; then
  match_args+=(--keep-work)
fi
"$FLARE_PYTHON_BIN" "${match_args[@]}"

rm -f "$capture_meta"
