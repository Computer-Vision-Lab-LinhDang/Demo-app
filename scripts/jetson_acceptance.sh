#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3.8}"
FLARE_PYTHON_BIN="${FLARE_PYTHON_BIN:-$PYTHON_BIN}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-acceptance}"
ARTIFACT_DIR="${ARTIFACT_DIR:-$HOME/fingerprint-edge-artifacts/flare-onnx-v0}"
TRTEXEC="${TRTEXEC:-/usr/src/tensorrt/bin/trtexec}"
PROBE_IMAGE="${PROBE_IMAGE:-}"
GALLERY_IMAGE="${GALLERY_IMAGE:-}"
SUBJECT_ID="${SUBJECT_ID:-00002313}"
FINGER_ID="${FINGER_ID:-10}"
FLARE_ROOT="${FLARE_ROOT:-}"
WORK_DIR="${WORK_DIR:-$HOME/fingerprint-flare-work-acceptance}"
GPU_ID="${GPU_ID:-0}"
RUN_TRT_BENCHMARK="${RUN_TRT_BENCHMARK:-1}"
RUN_FLARE_MATCH="${RUN_FLARE_MATCH:-1}"
RUN_SENSOR_PROBE="${RUN_SENSOR_PROBE:-1}"
RESET_STATE="${RESET_STATE:-1}"
FLARE_NUM_WORKERS="${FLARE_NUM_WORKERS:-0}"
FLARE_BATCH_SIZE="${FLARE_BATCH_SIZE:-32}"

export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

echo "[acceptance] python: $($PYTHON_BIN --version 2>&1)"
echo "[acceptance] root: $ROOT_DIR"
echo "[acceptance] state: $STATE_DIR"
echo "[acceptance] artifact_dir: $ARTIFACT_DIR"

"$PYTHON_BIN" -m compileall -q "$ROOT_DIR/src"

if [[ "$RESET_STATE" == "1" ]]; then
  rm -rf "$STATE_DIR"
fi

"$PYTHON_BIN" -m fingerprint_edge.cli init --state-dir "$STATE_DIR"

if [[ -n "$GALLERY_IMAGE" ]]; then
  "$PYTHON_BIN" -m fingerprint_edge.cli register \
    --state-dir "$STATE_DIR" \
    --image "$GALLERY_IMAGE" \
    --subject-id "$SUBJECT_ID" \
    --finger-id "$FINGER_ID" \
    --capture-mode jetson_acceptance_file
fi

"$PYTHON_BIN" -m fingerprint_edge.cli list-enrollments --state-dir "$STATE_DIR"

if [[ -d "$ARTIFACT_DIR" ]]; then
  "$PYTHON_BIN" -m fingerprint_edge.cli artifact-validate --artifact-dir "$ARTIFACT_DIR"
  if [[ "$RUN_TRT_BENCHMARK" == "1" ]]; then
    "$PYTHON_BIN" -m fingerprint_edge.cli artifact-benchmark \
      --artifact-dir "$ARTIFACT_DIR" \
      --trtexec "$TRTEXEC" \
      --duration-seconds 1 \
      --warm-up-ms 100 \
      --iterations 3 \
      --timeout-seconds 180
  fi
else
  echo "[acceptance] skip artifact checks; missing ARTIFACT_DIR=$ARTIFACT_DIR"
fi

if [[ "$RUN_FLARE_MATCH" == "1" && -n "$FLARE_ROOT" && -n "$PROBE_IMAGE" ]]; then
  "$FLARE_PYTHON_BIN" -m fingerprint_edge.cli match \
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
  echo "[acceptance] skip FLARE match; set FLARE_ROOT and PROBE_IMAGE and RUN_FLARE_MATCH=1"
fi

if [[ "$RUN_SENSOR_PROBE" == "1" ]]; then
  "$PYTHON_BIN" -m fingerprint_edge.cli sensor-probe
fi
