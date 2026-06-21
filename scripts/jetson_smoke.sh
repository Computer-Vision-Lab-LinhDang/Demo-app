#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3.8}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state}"
PROBE_IMAGE="${PROBE_IMAGE:-}"
GALLERY_IMAGE="${GALLERY_IMAGE:-}"
SUBJECT_ID="${SUBJECT_ID:-00002313}"
FINGER_ID="${FINGER_ID:-10}"
FLARE_ROOT="${FLARE_ROOT:-}"
WORK_DIR="${WORK_DIR:-$HOME/fingerprint-flare-work}"
GPU_ID="${GPU_ID:-0}"
FLARE_NUM_WORKERS="${FLARE_NUM_WORKERS:-0}"
FLARE_BATCH_SIZE="${FLARE_BATCH_SIZE:-32}"

export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

echo "[smoke] python: $($PYTHON_BIN --version 2>&1)"
echo "[smoke] root: $ROOT_DIR"
echo "[smoke] state: $STATE_DIR"

"$PYTHON_BIN" -m compileall -q "$ROOT_DIR/src"
"$PYTHON_BIN" -m fingerprint_edge.cli init --state-dir "$STATE_DIR"

if [[ -n "$GALLERY_IMAGE" ]]; then
  "$PYTHON_BIN" -m fingerprint_edge.cli register \
    --state-dir "$STATE_DIR" \
    --image "$GALLERY_IMAGE" \
    --subject-id "$SUBJECT_ID" \
    --finger-id "$FINGER_ID" \
    --capture-mode jetson_smoke_file
fi

"$PYTHON_BIN" -m fingerprint_edge.cli list-enrollments --state-dir "$STATE_DIR"

if [[ -n "$FLARE_ROOT" && -n "$PROBE_IMAGE" ]]; then
  "$PYTHON_BIN" -m fingerprint_edge.cli match \
    --state-dir "$STATE_DIR" \
    --probe-image "$PROBE_IMAGE" \
    --flare-root "$FLARE_ROOT" \
    --work-dir "$WORK_DIR" \
    --gpu "$GPU_ID" \
    --top-k 5 \
    --flare-num-workers "$FLARE_NUM_WORKERS" \
    --flare-batch-size "$FLARE_BATCH_SIZE" \
    --keep-work
else
  echo "[smoke] skip FLARE match; set FLARE_ROOT and PROBE_IMAGE to enable it"
fi
