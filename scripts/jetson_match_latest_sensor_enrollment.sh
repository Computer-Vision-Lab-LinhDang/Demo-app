#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.8}"
FLARE_PYTHON_BIN="${FLARE_PYTHON_BIN:-$HOME/fingerprint-edge-flare-venv/bin/python}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-live-sensor-flare}"
SUBJECT_ID="${SUBJECT_ID:-sensor-live-flare}"
FINGER_ID="${FINGER_ID:-10}"
FLARE_ROOT="${FLARE_ROOT:-$HOME/infer_FLARE}"
WORK_DIR="${WORK_DIR:-$HOME/fingerprint-flare-work-live-sensor}"
GPU_ID="${GPU_ID:-0}"
TOP_K="${TOP_K:-5}"
FLARE_NUM_WORKERS="${FLARE_NUM_WORKERS:-0}"
FLARE_BATCH_SIZE="${FLARE_BATCH_SIZE:-32}"
FLARE_TIMEOUT_SECONDS="${FLARE_TIMEOUT_SECONDS:-240}"
KEEP_WORK="${KEEP_WORK:-1}"

export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

echo "[match-latest-sensor] host=$(hostname)"
echo "[match-latest-sensor] state_dir=$STATE_DIR"
echo "[match-latest-sensor] subject_id=$SUBJECT_ID finger_id=$FINGER_ID"
echo "[match-latest-sensor] flare_timeout=${FLARE_TIMEOUT_SECONDS}s"

enrollments_json="$("$PYTHON_BIN" -m fingerprint_edge.cli list-enrollments \
  --state-dir "$STATE_DIR" \
  --subject-id "$SUBJECT_ID" \
  --finger-id "$FINGER_ID")"

printf '%s\n' "$enrollments_json"

probe_image="$(
  ENROLLMENTS_JSON="$enrollments_json" "$PYTHON_BIN" - <<'PY'
import json
import os

payload = json.loads(os.environ["ENROLLMENTS_JSON"])
enrollments = payload.get("enrollments") or []
if not enrollments:
    raise SystemExit("No enrollment found")
print(enrollments[0]["sample_path"])
PY
)"

echo "[match-latest-sensor] probe_image=$probe_image"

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
