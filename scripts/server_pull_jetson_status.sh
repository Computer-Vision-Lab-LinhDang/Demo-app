#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

JETSON_HOST="${JETSON_HOST:-binhan1@100.119.114.90}"
JETSON_ROOT="${JETSON_ROOT:-/home/binhan1/fingerprint-edge-platform}"
JETSON_PYTHON_BIN="${JETSON_PYTHON_BIN:-/usr/bin/python3.8}"
JETSON_STATE_DIR="${JETSON_STATE_DIR:-/home/binhan1/fingerprint-edge-state-runtime-check}"
JETSON_ARTIFACT_DIR="${JETSON_ARTIFACT_DIR:-/home/binhan1/fingerprint-edge-artifacts/flare-onnx-v0}"
JETSON_FLARE_ROOT="${JETSON_FLARE_ROOT:-/home/binhan1/infer_FLARE}"
JETSON_FLARE_PYTHON="${JETSON_FLARE_PYTHON:-/home/binhan1/fingerprint-edge-flare-venv/bin/python}"
JETSON_MODE="${JETSON_MODE:-online_managed}"
OUTPUT_JSON="${OUTPUT_JSON:-$ROOT_DIR/apps/dashboard/fixtures/edge-status.live.json}"
SSH_OPTS="${SSH_OPTS:-}"

mkdir -p "$(dirname "$OUTPUT_JSON")"
tmp_json="$(mktemp)"
cleanup() {
  rm -f "$tmp_json"
}
trap cleanup EXIT

remote_cmd=$(cat <<EOF
cd "$JETSON_ROOT" &&
PYTHONPATH="$JETSON_ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}" \
MDGT_IBSCAN_LIB_DIR="\${MDGT_IBSCAN_LIB_DIR:-/opt/IBScanUltimate/lib}" \
"$JETSON_PYTHON_BIN" -m fingerprint_edge.cli edge-status \
  --device-id "\$(hostname)" \
  --mode "$JETSON_MODE" \
  --state-dir "$JETSON_STATE_DIR" \
  --artifact-dir "$JETSON_ARTIFACT_DIR" \
  --flare-root "$JETSON_FLARE_ROOT" \
  --flare-python "$JETSON_FLARE_PYTHON"
EOF
)

if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null 2>&1; then
  # shellcheck disable=SC2086
  sshpass -e ssh $SSH_OPTS "$JETSON_HOST" "$remote_cmd" > "$tmp_json"
else
  # shellcheck disable=SC2086
  ssh $SSH_OPTS "$JETSON_HOST" "$remote_cmd" > "$tmp_json"
fi

python3 -m json.tool "$tmp_json" > "$OUTPUT_JSON"
echo "wrote $OUTPUT_JSON"
