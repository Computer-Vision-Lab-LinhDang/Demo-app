#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.8}"
UI_PYTHON_BIN="${UI_PYTHON_BIN:-python3}"
FLARE_PYTHON_BIN="${FLARE_PYTHON_BIN:-$HOME/fingerprint-edge-flare-venv/bin/python}"
STATE_DIR="${STATE_DIR:-$HOME/fingerprint-edge-state-full-acceptance}"
ARTIFACT_DIR="${ARTIFACT_DIR:-$HOME/fingerprint-edge-artifacts/flare-onnx-v0}"
TRTEXEC="${TRTEXEC:-/usr/src/tensorrt/bin/trtexec}"
PROBE_IMAGE="${PROBE_IMAGE:-$HOME/fingerprint-edge-fixtures/00002313_L_500_plain_10.png}"
GALLERY_IMAGE="${GALLERY_IMAGE:-$HOME/fingerprint-edge-fixtures/00002313_P_500_plain_10.png}"
SUBJECT_ID="${SUBJECT_ID:-00002313}"
FINGER_ID="${FINGER_ID:-10}"
FLARE_ROOT="${FLARE_ROOT:-$HOME/infer_FLARE}"
WORK_DIR="${WORK_DIR:-$HOME/fingerprint-flare-work-full-acceptance}"
GPU_ID="${GPU_ID:-0}"
FLARE_NUM_WORKERS="${FLARE_NUM_WORKERS:-0}"
FLARE_BATCH_SIZE="${FLARE_BATCH_SIZE:-32}"
RUN_TRT_BENCHMARK="${RUN_TRT_BENCHMARK:-0}"
RUN_FLARE_MATCH="${RUN_FLARE_MATCH:-1}"
RUN_SENSOR_CAPTURE="${RUN_SENSOR_CAPTURE:-1}"
RUN_SENSOR_PREVIEW_MONITOR="${RUN_SENSOR_PREVIEW_MONITOR:-1}"
REQUIRE_SENSOR_CAPTURE_SUCCESS="${REQUIRE_SENSOR_CAPTURE_SUCCESS:-0}"
SENSOR_WAIT_FOR_FINGER_TIMEOUT="${SENSOR_WAIT_FOR_FINGER_TIMEOUT:-0}"
SENSOR_PREVIEW_DURATION="${SENSOR_PREVIEW_DURATION:-3}"
SENSOR_PREVIEW_SAMPLE_INTERVAL="${SENSOR_PREVIEW_SAMPLE_INTERVAL:-1}"
SENSOR_PREVIEW_OUTPUT_IMAGE="${SENSOR_PREVIEW_OUTPUT_IMAGE:-$HOME/fingerprint-edge-sensor-captures/debug-preview/full-acceptance-monitor.pgm}"
DASHBOARD_PORT="${DASHBOARD_PORT:-5188}"
RESET_STATE="${RESET_STATE:-1}"

export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"
export MDGT_IBSCAN_LIB_DIR="${MDGT_IBSCAN_LIB_DIR:-/opt/IBScanUltimate/lib}"

section() {
  echo
  echo "== $* =="
}

section "Runtime"
echo "root=$ROOT_DIR"
echo "python=$($PYTHON_BIN --version 2>&1)"
echo "ui_python=$($UI_PYTHON_BIN --version 2>&1)"
echo "flare_python=$($FLARE_PYTHON_BIN --version 2>&1 || true)"

section "Compile"
"$PYTHON_BIN" -m compileall -q "$ROOT_DIR/src"
"$UI_PYTHON_BIN" -m compileall -q "$ROOT_DIR/apps/offline-ui"
if command -v node >/dev/null 2>&1; then
  node --check "$ROOT_DIR/apps/dashboard/app.js"
else
  echo "node not installed; skip dashboard JS syntax check"
fi

section "Initialize State"
if [[ "$RESET_STATE" == "1" ]]; then
  rm -rf "$STATE_DIR"
fi
"$PYTHON_BIN" -m fingerprint_edge.cli init --state-dir "$STATE_DIR"

section "Dashboard HTTP Smoke"
(
  cd "$ROOT_DIR"
  timeout 20s env HOST=127.0.0.1 PORT="$DASHBOARD_PORT" PYTHON_BIN="$PYTHON_BIN" \
    ./scripts/run_dashboard.sh >/tmp/fingerprint-dashboard-full-acceptance.log 2>&1
) &
dashboard_pid=$!
sleep 2
"$PYTHON_BIN" - <<PY
from urllib.request import urlopen
body = urlopen("http://127.0.0.1:${DASHBOARD_PORT}/index.html", timeout=8).read().decode("utf-8")
assert "Fingerprint Edge Dashboard" in body
print({"dashboard_http_ok": True, "response_length": len(body)})
PY
kill "$dashboard_pid" >/dev/null 2>&1 || true
wait "$dashboard_pid" >/dev/null 2>&1 || true

section "Offline UI Client Smoke"
PYTHONPATH="$ROOT_DIR/apps/offline-ui:$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}" \
QT_QPA_PLATFORM=offscreen \
"$UI_PYTHON_BIN" - <<'PY'
from fingerprint_offline_ui.main_window import MainWindow
from fingerprint_offline_ui.services.edge_cli_client import EdgeCliClient

client = EdgeCliClient()
status = client.status()
probe = client.sensor_probe()
assert status.get("schema_version") == 1
assert status.get("health", {}).get("status") in ("healthy", "degraded", "unhealthy")
assert probe.get("ready_for_capture") is True
print({
    "offline_ui_import_ok": MainWindow.__name__ == "MainWindow",
    "cli_python": client.python_executable,
    "status": status.get("health", {}).get("status"),
    "sensor_ready": probe.get("ready_for_capture"),
    "sensor_blockers": probe.get("blockers"),
})
PY

section "Edge Status"
"$PYTHON_BIN" -m fingerprint_edge.cli edge-status \
  --device-id "$(hostname)" \
  --mode online_managed \
  --state-dir "$STATE_DIR" \
  --artifact-dir "$ARTIFACT_DIR" \
  --flare-root "$FLARE_ROOT" \
  --flare-python "$FLARE_PYTHON_BIN" \
  --trtexec "$TRTEXEC"

section "Sensor Probe"
"$PYTHON_BIN" -m fingerprint_edge.cli sensor-probe

if [[ "$RUN_SENSOR_PREVIEW_MONITOR" == "1" ]]; then
  section "Sensor Preview Monitor"
  mkdir -p "$(dirname "$SENSOR_PREVIEW_OUTPUT_IMAGE")"
  preview_output="$(
    PYTHONPATH="$ROOT_DIR/src:${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m fingerprint_edge.cli sensor-preview-monitor \
      --driver-root "${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}" \
      --duration "$SENSOR_PREVIEW_DURATION" \
      --sample-interval "$SENSOR_PREVIEW_SAMPLE_INTERVAL" \
      --output-image "$SENSOR_PREVIEW_OUTPUT_IMAGE"
  )"
  printf '%s\n' "$preview_output"
  PREVIEW_OUTPUT="$preview_output" "$PYTHON_BIN" - <<'PY'
import json
import os

payload = json.loads(os.environ["PREVIEW_OUTPUT"])
events = payload.get("sensor_events") or {}
latest_preview = events.get("latest_preview") or {}
preview_image = payload.get("preview_image") or {}
assert payload.get("ok") is True, payload
assert latest_preview.get("width") and latest_preview.get("height"), payload
assert preview_image.get("path"), payload
print({
    "preview_monitor_ok": True,
    "finger_seen": payload.get("finger_seen"),
    "preview_count": events.get("preview_count"),
    "latest_preview": {
        "width": latest_preview.get("width"),
        "height": latest_preview.get("height"),
        "bytes": latest_preview.get("bytes"),
        "mean": latest_preview.get("mean"),
        "stddev": latest_preview.get("stddev"),
    },
    "preview_image": preview_image.get("path"),
})
PY
fi

if [[ "$RUN_SENSOR_CAPTURE" == "1" ]]; then
  section "Sensor Capture Open Smoke"
  set +e
  capture_output="$(
    PYTHONPATH="$ROOT_DIR/src:${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m fingerprint_edge.cli sensor-capture \
      --driver-root "${IBSCAN_DRIVER_ROOT:-$HOME/SDK-Fingerprint-sensor/jetson-nano-fingerpint}" \
      --mode enroll \
      --capture-duration 4 \
      --wait-for-finger-timeout "$SENSOR_WAIT_FOR_FINGER_TIMEOUT" \
      --output-dir "$HOME/fingerprint-edge-sensor-captures" \
      --state-dir "$HOME/fingerprint-edge-state-sensor" \
      --subject-id sensor-full-acceptance \
      --finger-id 10
  )"
  capture_rc=$?
  set -e
  printf '%s\n' "$capture_output"
  CAPTURE_OUTPUT="$capture_output" REQUIRE_SENSOR_CAPTURE_SUCCESS="$REQUIRE_SENSOR_CAPTURE_SUCCESS" "$PYTHON_BIN" - <<'PY'
import json
import os

payload = json.loads(os.environ["CAPTURE_OUTPUT"])
require_success = os.environ.get("REQUIRE_SENSOR_CAPTURE_SUCCESS") == "1"
opened = bool(payload.get("device_info", {}).get("serial_number"))
ok = bool(payload.get("ok"))
timeout = payload.get("error") == "Capture timeout after enrollment wait"
events = payload.get("sensor_events") or {}
latest_preview = events.get("latest_preview") or {}
if require_success:
    assert ok, payload
else:
    assert ok or (opened and timeout), payload
print({
    "capture_ok": ok,
    "capture_source": payload.get("capture_source"),
    "device_opened": opened,
    "timeout_without_finger": timeout,
    "require_success": require_success,
    "serial": payload.get("device_info", {}).get("serial_number"),
    "preview_count": events.get("preview_count"),
    "latest_preview": {
        "width": latest_preview.get("width"),
        "height": latest_preview.get("height"),
        "bytes": latest_preview.get("bytes"),
        "mean": latest_preview.get("mean"),
        "stddev": latest_preview.get("stddev"),
    },
    "finger_count_events": events.get("finger_count_events"),
    "finger_quality_events": events.get("finger_quality_events"),
    "saved_image": payload.get("saved_image", {}).get("path"),
    "enrollment_id": payload.get("registered_enrollment", {}).get("id"),
})
PY
  if [[ "$capture_rc" != "0" ]]; then
    echo "sensor-capture returned non-zero; accepted only because device opened and timed out without a captured finger"
  fi
fi

section "State And Mock Registration"
"$PYTHON_BIN" -m fingerprint_edge.cli register \
  --state-dir "$STATE_DIR" \
  --image "$GALLERY_IMAGE" \
  --subject-id "$SUBJECT_ID" \
  --finger-id "$FINGER_ID" \
  --capture-mode jetson_full_acceptance_file
"$PYTHON_BIN" -m fingerprint_edge.cli list-enrollments --state-dir "$STATE_DIR"

section "Model Artifacts"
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

if [[ "$RUN_FLARE_MATCH" == "1" ]]; then
  section "FLARE Mock Match"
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
  echo "skip FLARE match; RUN_FLARE_MATCH=0"
fi

section "Full Acceptance Complete"
