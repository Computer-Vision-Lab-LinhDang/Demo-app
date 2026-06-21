#!/usr/bin/env bash
set -euo pipefail

ARTIFACT_DIR="${ARTIFACT_DIR:-$HOME/fingerprint-edge-artifacts/dmd-trt-v0}"
TRTEXEC="${TRTEXEC:-/usr/src/tensorrt/bin/trtexec}"
WORKSPACE_MB="${WORKSPACE_MB:-1024}"
ENGINE_DIR="${ENGINE_DIR:-$ARTIFACT_DIR/embedding}"
PRECISION="${PRECISION:-fp16}"
MODEL_NAME="${MODEL_NAME:-dmd_embedding}"
INPUT_NAME="${INPUT_NAME:-image}"
INPUT_SHAPE="${INPUT_SHAPE:-1x1x128x128}"
WARMUP_MS="${WARMUP_MS:-100}"
DURATION_SECONDS="${DURATION_SECONDS:-1}"
ITERATIONS="${ITERATIONS:-3}"
CALIB_CACHE_DIR="${CALIB_CACHE_DIR:-$ARTIFACT_DIR/calibration}"
EXTRA_TRTEXEC_ARGS="${EXTRA_TRTEXEC_ARGS:-}"

mkdir -p "$ENGINE_DIR"

if [ ! -x "$TRTEXEC" ]; then
  echo "trtexec not found or not executable: $TRTEXEC" >&2
  exit 2
fi

build_engine() {
  local precision="$1"
  local onnx="$ARTIFACT_DIR/${MODEL_NAME}.onnx"
  local qdq_onnx="$ARTIFACT_DIR/${MODEL_NAME}.static_int8.onnx"
  local dynamic_int8_onnx="$ARTIFACT_DIR/${MODEL_NAME}.dynamic_int8.onnx"
  local engine="$ENGINE_DIR/${MODEL_NAME}_${precision}.engine"
  local cache="$CALIB_CACHE_DIR/${MODEL_NAME}.calib.cache"
  local precision_args=()

  if [ "$precision" = "fp16" ]; then
    precision_args=(--fp16)
  elif [ "$precision" = "int8" ]; then
    precision_args=(--int8)
    if [ -f "$qdq_onnx" ]; then
      onnx="$qdq_onnx"
    elif [ -f "$cache" ]; then
      precision_args+=(--calib="$cache")
    elif [ -f "$dynamic_int8_onnx" ]; then
      echo "WARN: dynamic int8 ONNX is CPU-oriented; TensorRT usually needs QDQ or calibration." >&2
      onnx="$dynamic_int8_onnx"
    else
      echo "INT8 build requires $qdq_onnx or $cache." >&2
      exit 3
    fi
  else
    echo "Unsupported precision: $precision" >&2
    exit 2
  fi

  if [ ! -f "$onnx" ]; then
    echo "ONNX file not found: $onnx" >&2
    exit 2
  fi

  "$TRTEXEC" \
    --onnx="$onnx" \
    --saveEngine="$engine" \
    "${precision_args[@]}" \
    --workspace="$WORKSPACE_MB" \
    --minShapes="${INPUT_NAME}:${INPUT_SHAPE}" \
    --optShapes="${INPUT_NAME}:${INPUT_SHAPE}" \
    --maxShapes="${INPUT_NAME}:${INPUT_SHAPE}" \
    --shapes="${INPUT_NAME}:${INPUT_SHAPE}" \
    --iterations="$ITERATIONS" \
    --warmUp="$WARMUP_MS" \
    --duration="$DURATION_SECONDS" \
    $EXTRA_TRTEXEC_ARGS
}

if [ "$PRECISION" = "all" ]; then
  build_engine fp16
  build_engine int8
else
  IFS=',' read -r -a precisions <<< "$PRECISION"
  for precision in "${precisions[@]}"; do
    build_engine "$precision"
  done
fi

sha256sum "$ENGINE_DIR"/*.engine
