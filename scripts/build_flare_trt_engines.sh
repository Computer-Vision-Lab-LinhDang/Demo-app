#!/usr/bin/env bash
set -euo pipefail

ARTIFACT_DIR="${ARTIFACT_DIR:-$HOME/fingerprint-edge-artifacts/flare-onnx-v0}"
TRTEXEC="${TRTEXEC:-/usr/src/tensorrt/bin/trtexec}"
WORKSPACE_MB="${WORKSPACE_MB:-1024}"
ENGINE_DIR="${ENGINE_DIR:-$ARTIFACT_DIR/engines}"
PRECISION="${PRECISION:-fp16}"
MODEL="${MODEL:-all}"
WARMUP_MS="${WARMUP_MS:-100}"
DURATION_SECONDS="${DURATION_SECONDS:-1}"
ITERATIONS="${ITERATIONS:-3}"
CALIB_CACHE_DIR="${CALIB_CACHE_DIR:-$ARTIFACT_DIR/calibration}"

mkdir -p "$ENGINE_DIR"

if [ ! -x "$TRTEXEC" ]; then
  echo "trtexec not found or not executable: $TRTEXEC" >&2
  exit 2
fi

contains() {
  case ",$1," in
    *",$2,"*) return 0 ;;
    *) return 1 ;;
  esac
}

build_engine() {
  local name="$1"
  local input_name="$2"
  local shape="$3"
  local precision="$4"
  local onnx="$ARTIFACT_DIR/${name}.onnx"
  local qdq_onnx="$ARTIFACT_DIR/${name}.static_int8.onnx"
  local engine="$ENGINE_DIR/${name}.${precision}.engine"
  local cache="$CALIB_CACHE_DIR/${name}.calib.cache"
  local precision_args=()

  if [ "$precision" = "fp16" ]; then
    precision_args=(--fp16)
  elif [ "$precision" = "int8" ]; then
    precision_args=(--int8)
    if [ -f "$qdq_onnx" ]; then
      onnx="$qdq_onnx"
    elif [ -f "$cache" ]; then
      precision_args+=(--calib="$cache")
    else
      echo "INT8 build requires either $qdq_onnx or $cache" >&2
      echo "Create QDQ ONNX first with scripts/quantize_flare_onnx_static.py." >&2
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
    --minShapes="${input_name}:${shape}" \
    --optShapes="${input_name}:${shape}" \
    --maxShapes="${input_name}:${shape}" \
    --shapes="${input_name}:${shape}" \
    --iterations="$ITERATIONS" \
    --warmUp="$WARMUP_MS" \
    --duration="$DURATION_SECONDS"
}

build_precision() {
  local precision="$1"
  if [ "$MODEL" = "all" ] || [ "$MODEL" = "fdd" ]; then
    build_engine "flare_fdd_embedding" "image" "1x1x256x256" "$precision"
  fi
  if [ "$MODEL" = "all" ] || [ "$MODEL" = "pose-head" ]; then
    build_engine "flare_votingpose_head" "texture_image" "1x1x512x512" "$precision"
  fi
}

if contains "$PRECISION" "all"; then
  build_precision fp16
  build_precision int8
else
  IFS=',' read -r -a precisions <<< "$PRECISION"
  for precision in "${precisions[@]}"; do
    build_precision "$precision"
  done
fi

sha256sum "$ENGINE_DIR"/*.engine
