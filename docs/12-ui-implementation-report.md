# UI Implementation Report

Date: 2026-06-14

This report records the first implemented UI slice and Jetson deployment test.

## Implemented UI Artifacts

Web dashboard:

```text
apps/dashboard/index.html
apps/dashboard/styles.css
apps/dashboard/app.js
apps/dashboard/fixtures/edge-status.sample.json
scripts/run_dashboard.sh
```

Offline PyQt5 UI:

```text
apps/offline-ui/run_offline_ui.py
apps/offline-ui/fingerprint_offline_ui/app.py
apps/offline-ui/fingerprint_offline_ui/main_window.py
apps/offline-ui/fingerprint_offline_ui/services/edge_cli_client.py
apps/offline-ui/fingerprint_offline_ui/state.py
apps/offline-ui/fingerprint_offline_ui/workers.py
scripts/run_offline_ui.sh
```

## Local Verification

```text
python3 -m compileall -q src apps/offline-ui
node --check apps/dashboard/app.js
dashboard HTTP smoke: html-ok true
offline UI import smoke: MainWindow and EdgeCliClient import OK
EdgeCliClient status JSON parse OK
```

## Jetson Deployment

Target:

```text
host: binhan1-desktop
tailscale: 100.119.114.90
project: /home/binhan1/fingerprint-edge-platform
```

Files deployed:

```text
apps/dashboard
apps/offline-ui
docs
src
scripts
README.md
pyproject.toml
```

## Server Web Dashboard Smoke

Command:

```bash
cd /home/linhdang/workspace2/fingerprint-edge-platform
JETSON_HOST=binhan1@100.119.114.90 ./scripts/server_pull_jetson_status.sh
HOST=0.0.0.0 PORT=5173 ./scripts/run_server_dashboard.sh
```

Server URL:

```text
http://127.0.0.1:5173/index.html
```

The dashboard currently runs as a static read-only server MVP. It auto-loads
`apps/dashboard/fixtures/edge-status.live.json` after the server pulls Jetson
status over SSH. A dashboard process on Jetson is only a local asset smoke test,
not online managed mode.

## Jetson Offline PyQt5 Smoke

PyQt5 availability:

```text
python3      3.6.9: PyQt5.QtCore OK, PyQt5.QtWidgets OK
/usr/bin/python3.8: PyQt5 top-level import only; QtCore/QtWidgets unavailable
```

The offline UI therefore runs with default `python3` on Jetson. Its
`EdgeCliClient` selects `/usr/bin/python3.8` for the platform CLI when the UI
runtime is Python 3.6, so the IBScan Python 3.8 compatibility path remains
available.

Offscreen launch smoke:

```bash
cd ~/fingerprint-edge-platform
QT_QPA_PLATFORM=offscreen ./scripts/run_offline_ui.sh
```

Result:

```text
timeout exit code=124 after 8s
meaning: app entered the Qt event loop and stayed running until the smoke
timeout stopped it
```

Offline client status/probe/capture smoke:

```text
ui-python-cli=/usr/bin/python3.8
client-status: health=healthy, sensor_ready=true
client-probe: ready_for_capture=true, blockers=[]
client-capture:
  ok=false
  error="Capture timeout after enrollment wait"
  device serial=02900067-000K
  abi_patch.applied=true
  preview_count=59
  latest_preview=1600x1000, 1600000 bytes
  finger_count_events=[3]
  latest_preview.mean=255.0 stddev=0.0
  driver_compat=["optional_ibsu_beeper_control", "auto_runtime_path"]
```

The capture result confirms the UI path can open the real IBScan FIVE-0 device.
The failure is currently a blank-platen live capture timeout: the SDK streams
preview frames, but reports `NON_FINGER` and the preview is all white.

Offline client wait-for-finger smoke:

```text
env: FINGERPRINT_EDGE_WAIT_FOR_FINGER_TIMEOUT=2
capture_source=wait_for_finger
error="Finger wait timeout"
preview_count=10
latest_preview=1600x1000
serial=02900067-000K
```

Offline client Verify/Identify FLARE smoke:

```text
entrypoint: EdgeCliClient.match_probe from the PyQt5 UI service layer
model=FLARE/FDD
top-1 subject_id=00002313
top-1 finger_id=10
score=0.7000875473022461
elapsed=108.38s
candidate_count=1
```

The Verify tab now runs a claimed-subject FLARE match and produces a local
threshold decision. The Identify tab runs the same FLARE match and renders the
top-k candidate table.

## Jetson Runtime Retest

`edge-status`:

```text
health.status=healthy
failed_checks=[]
sensor.ready_for_capture=true
model_artifacts.ok=true
flare_runtime.ok=true
```

`sensor-probe`:

```text
ready_for_capture=true
blockers=[]
USB device: 113f:1500 IBScan FIVE-0
libIBScanUltimate.so loadable=true
libIBScanNFIQ2.so loadable=true
```

`sensor-capture`:

```text
device product=FIVE-0
serial_number=02900067-000K
firmware_version=1.0.3
abi_patch.applied=true
preview_count=59
latest_preview=1600x1000, 1600000 bytes
finger_count_events=[3]
ok=false
error="Capture timeout after enrollment wait"
```

## Jetson FLARE Mock Register And Match Retest

Command used a same-ID NIST pair already deployed on Jetson:

```text
gallery: /home/binhan1/fingerprint-edge-fixtures/00002313_P_500_plain_10.png
probe:   /home/binhan1/fingerprint-edge-fixtures/00002313_L_500_plain_10.png
```

Result:

```text
registered subject_id=00002313 finger_id=10
top-1 subject_id=00002313 finger_id=10
score=0.7000875473022461
total_elapsed=95.73s
VotingPose_elapsed=43.60s
FDD_elapsed=52.13s
FLARE_NUM_WORKERS=0
```

The mock register -> FLARE match path remains functional after UI deployment.

## Jetson Full Acceptance Script

A single acceptance command now covers UI smoke, status, sensor readiness,
sensor open/capture smoke, model artifacts, mock registration, and optional
FLARE matching:

```text
scripts/jetson_full_acceptance.sh
```

Default Jetson command:

```bash
cd ~/fingerprint-edge-platform
RUN_FLARE_MATCH=1 RUN_TRT_BENCHMARK=0 ./scripts/jetson_full_acceptance.sh
```

Full FLARE acceptance result:

```text
dashboard_http_ok=true
offline_ui_import_ok=true
offline_ui_client_status=healthy
offline_ui_client_sensor_ready=true
edge-status health.status=healthy
sensor-probe ready_for_capture=true
sensor-capture-open:
  capture_ok=false
  device_opened=true
  timeout_without_finger=true
  serial=02900067-000K
artifact-validate ok=true checked=7
mock registration subject_id=00002313 finger_id=10
FLARE top-1 subject_id=00002313 finger_id=10
FLARE score=0.7000876069068909
FLARE elapsed=92.38s
VotingPose elapsed=42.68s
FDD elapsed=49.70s
```

Post-sensor-ABI fast acceptance result:

```text
command: RUN_FLARE_MATCH=0 RUN_TRT_BENCHMARK=0 SENSOR_PREVIEW_DURATION=2 ./scripts/jetson_full_acceptance.sh
dashboard_http_ok=true
offline_ui_import_ok=true
offline_ui_client_status=healthy
offline_ui_client_sensor_ready=true
edge-status health.status=healthy
sensor-probe ready_for_capture=true
sensor-preview-monitor:
  preview_monitor_ok=true
  finger_seen=false
  preview_count=11
  latest_preview=1600x1000, 1600000 bytes
  preview_image=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/full-acceptance-monitor.pgm
sensor-capture-open:
  capture_ok=false
  device_opened=true
  timeout_without_finger=true
  serial=02900067-000K
  capture_source=sdk_result
  preview_count=59
  latest_preview=1600x1000, 1600000 bytes
  latest_preview.mean=255.0 stddev=0.0
  finger_count_events=[3]
  finger_quality_events=[[0,0,0,0]]
artifact-validate ok=true checked=7
mock registration subject_id=00002313 finger_id=10
```

The full acceptance script treats `Capture timeout after enrollment wait` as a
non-fatal sensor-open smoke result only when the real device metadata is read.
A successful saved raw image from IBScan still requires a finger to be placed on
the scanner during the capture window; blank preview frames are not saved as
valid enrollments.

Machine-readable completion audit:

```bash
cd ~/fingerprint-edge-platform
AUDIT_RUN_FLARE_MATCH=1 AUDIT_RUN_SENSOR_MATCH=1 \
  AUDIT_SENSOR_MATCH_TIMEOUT_SECONDS=240 AUDIT_SENSOR_PREVIEW_DURATION=1 \
  AUDIT_SENSOR_WAIT_FOR_FINGER_TIMEOUT=1 AUDIT_SENSOR_CAPTURE_DURATION=1 \
  ./scripts/jetson_completion_audit.py > /tmp/fingerprint-completion-audit-flare.json
```

Latest summary:

```text
completion_ready=true
final_gate_passed=true
failed=[]
missing_or_unverified=[]
project_compiles=complete
web_dashboard_http=complete
offline_ui_client=complete
edge_status_healthy=complete
sensor_probe_ready=complete
sensor_preview_stream=complete
sensor_capture_device_open=complete
model_artifacts_valid=complete
mock_raw_registration=complete
flare_mock_match=complete
real_sensor_capture_registered=complete
real_sensor_enrollment_flare_match=complete
FLARE top-1 subject_id=00002313 finger_id=10 score=0.7000746130943298
sensor FLARE top-1 subject_id=sensor-live-flare finger_id=10 score=1.0
```

## Live IBScan Capture Helper

An operator-facing live capture helper was added:

```text
scripts/jetson_live_sensor_capture.sh
```

Default use on Jetson:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  ./scripts/jetson_live_sensor_capture.sh
```

Useful overrides:

```text
SUBJECT_ID=sensor-live-test
FINGER_ID=10
MODE=enroll
OUTPUT_DIR=~/fingerprint-edge-sensor-captures
DEBUG_PREVIEW_DIR=~/fingerprint-edge-sensor-captures/debug-preview
STATE_DIR=~/fingerprint-edge-state-live-sensor
WAIT_FOR_FINGER_TIMEOUT=20
WAIT_BEFORE_CAPTURE=5
```

Latest live attempt:

```text
probe.ready_for_capture=true
attempts=1
capture_duration=1s
wait_for_finger_timeout=2s
device_opened=true
serial=02900067-000K
capture_source=wait_for_finger
preview_count=10
latest_preview=1600x1000, 1600000 bytes
debug_preview_image=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/debug-preview-smoke_10_attempt1.pgm
debug_preview_header="P5\n1600 1000\n255\n"
debug_preview_pixel_min=255
debug_preview_pixel_max=255
finger_count_events=[3]
capture_ok=false
error="Finger wait timeout"
```

Latest independent preview-monitor smoke:

```text
command=./scripts/jetson_sensor_preview_monitor.sh
duration=3s
sensor-preview-monitor ok=true
ready_for_capture=true
finger_seen=false
preview_count=18
latest_preview=1600x1000, 1600000 bytes
preview_image=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm
preview mean=255.0 stddev=0.0
debug_preview_header="P5\n1600 1000\n255\n"
debug_preview_pixel_min=255
debug_preview_pixel_max=255
```

An end-to-end live sensor helper was also added for the final physical gate:

```text
scripts/jetson_live_sensor_flare_match.sh
```

Default use on Jetson:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  SUBJECT_ID=sensor-live-flare FINGER_ID=10 \
  ./scripts/jetson_live_sensor_flare_match.sh
```

This script initializes the edge state, opens the IBScan device, captures a PGM
image, registers it as a raw enrollment, stages the PGM as BMP for FLARE, then
runs FLARE against that registered gallery using the captured image as the
probe. Earlier no-finger smoke correctly stopped before FLARE:

```text
capture_source=wait_for_finger
device_opened=true
serial=02900067-000K
preview_count=10
latest_preview=1600x1000, 1600000 bytes
debug_preview_image=/home/binhan1/fingerprint-edge-sensor-captures/live-flare/debug-preview/live-flare-smoke_10_attempt1.pgm
capture_ok=false
error="Finger wait timeout"
live_sensor_flare_rc=1
```

The script is ready for the physical capture test. It now waits for a nonblank
finger preview before taking the image. Place and hold a finger on the IBScan
FIVE-0 scanner when the script prints `place finger on the IBScan scanner now`.
On success it prints the saved image path and registered enrollment ID. On
failure it still writes the latest preview frame under `DEBUG_PREVIEW_DIR` for
operator inspection.

Latest successful physical sensor gate:

```text
capture_ok=true
sensor serial=02900067-000K
saved_image=/home/binhan1/fingerprint-edge-sensor-captures/live-flare/sensor-live-flare_10_attempt1.pgm
registered_enrollment.id=sensor-live-flare_10_97c325522fd4
sample_path=/home/binhan1/fingerprint-edge-state-live-sensor-flare/raw_samples/sensor-live-flare/10/sensor-live-flare_10_97c325522fd4.pgm
pixel_min=36 pixel_max=255
FLARE top-1 subject_id=sensor-live-flare finger_id=10
FLARE score=1.0
FLARE elapsed=110.66s
```

## Remaining Work

```text
web dashboard:
  replace static heartbeat import with server-api ingestion
  add authenticated streaming updates
  add audited command APIs

offline UI:
  wire real preview stream
  show saved capture image in preview
  add local operator login
```
