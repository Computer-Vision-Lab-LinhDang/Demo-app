#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.8}"
DASHBOARD_PORT="${DASHBOARD_PORT:-5173}"
START_LOCAL_DASHBOARD="${START_LOCAL_DASHBOARD:-0}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-runtime-check}"
ARTIFACT_DIR="${ARTIFACT_DIR:-$HOME/fingerprint-edge-artifacts/flare-onnx-v0}"
FLARE_ROOT="${FLARE_ROOT:-$HOME/infer_FLARE}"
FLARE_PYTHON_BIN="${FLARE_PYTHON_BIN:-$HOME/fingerprint-edge-flare-venv/bin/python}"

export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"
export MDGT_IBSCAN_LIB_DIR="${MDGT_IBSCAN_LIB_DIR:-/opt/IBScanUltimate/lib}"

echo "[recover] host=$(hostname)"
echo "[recover] root=$ROOT_DIR"

echo "[recover] stop stale FLARE/match jobs"
pkill -f "[e]xtract_VotingPose.py" || true
pkill -f "[e]xtract_FDD.py" || true
pkill -f "[f]ingerprint_edge.cli match" || true
pkill -f "[j]etson_live_sensor_flare_match.sh" || true
pkill -f "[j]etson_match_latest_sensor_enrollment.sh" || true

if [[ "$START_LOCAL_DASHBOARD" == "1" ]]; then
  echo "[recover] ensure local dashboard preview on port $DASHBOARD_PORT"
  if ! pgrep -af "[h]ttp.server $DASHBOARD_PORT" >/dev/null; then
    nohup env HOST=0.0.0.0 PORT="$DASHBOARD_PORT" PYTHON_BIN="$PYTHON_BIN" \
      "$ROOT_DIR/scripts/run_dashboard.sh" \
      >"/tmp/fingerprint-dashboard-${DASHBOARD_PORT}.log" 2>&1 &
    sleep 2
  fi
  pgrep -af "[h]ttp.server $DASHBOARD_PORT" || true
else
  echo "[recover] skip local dashboard preview; online dashboard runs on server"
fi

echo "[recover] initialize runtime check state"
"$PYTHON_BIN" -m fingerprint_edge.cli init --state-dir "$STATE_DIR" >/dev/null

echo "[recover] sensor probe"
"$PYTHON_BIN" -m fingerprint_edge.cli sensor-probe

echo "[recover] edge status"
"$PYTHON_BIN" -m fingerprint_edge.cli edge-status \
  --device-id "$(hostname)" \
  --mode online_managed \
  --state-dir "$STATE_DIR" \
  --artifact-dir "$ARTIFACT_DIR" \
  --flare-root "$FLARE_ROOT" \
  --flare-python "$FLARE_PYTHON_BIN"

echo "[recover] done"
