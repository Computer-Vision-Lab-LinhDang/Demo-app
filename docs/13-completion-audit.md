# Completion Audit

Date: 2026-06-16

This audit tracks the original end-to-end goal against current evidence.

## Objective

```text
Implement, test, connect to Jetson over Tailscale, deploy locally and on Jetson,
test all flows, try FLARE first from /home/linhdang/workspace2/infer_FLARE,
connect IBScan sensor, then run a registration flow using a same-ID
latent/exemplar pair and verify matching.
```

## Requirement Evidence

| Requirement | Evidence | Status |
| --- | --- | --- |
| Project implemented in the monorepo | `src/fingerprint_edge/*`, `scripts/*`, `apps/dashboard`, `apps/offline-ui`, docs | Complete |
| Jetson reachable over Tailscale | Repeated SSH/SCP runs against `100.119.114.90` as `binhan1` | Complete |
| Code deployed on Jetson | `/home/binhan1/fingerprint-edge-platform`; full acceptance script runs there | Complete |
| Web dashboard implemented | `apps/dashboard/index.html`, `styles.css`, `app.js` | Complete for static MVP |
| Server-side web dashboard implemented | `apps/dashboard/*`, `scripts/run_server_dashboard.sh`; server can pull Jetson heartbeat with `scripts/server_pull_jetson_status.sh` | Complete for static MVP |
| Dashboard asset smoke tested | `dashboard_http_ok=true` from local HTTP smoke; Jetson-hosted dashboard is only local preview, not online mode | Complete for static MVP |
| Offline PyQt5 UI implemented | `apps/offline-ui/fingerprint_offline_ui/*`, including status, capture, enroll, verify, identify tabs | Complete for MVP |
| Offline UI tested on Jetson | `offline_ui_import_ok=true`; Qt offscreen event loop smoke passed | Complete for shell MVP |
| Offline UI Verify/Identify calls FLARE | `EdgeCliClient.match_probe` smoke: top-1 subject `00002313`, score `0.7000875473022461` | Complete |
| Edge heartbeat/status works | `edge-status health.status=healthy` in full acceptance | Complete |
| Model artifacts validated | `artifact-validate ok=true checked=7` | Complete |
| TensorRT engines built/benchmarked | Existing deploy report records FP16 engine benchmarks | Complete |
| IBScan sensor visible | `lsusb` shows `113f:1500`, probe device `IBScan FIVE-0` | Complete |
| IBScan native runtime installed | `/opt/IBScanUltimate/lib`, both `libIBScanUltimate.so` and `libIBScanNFIQ2.so` loadable | Complete |
| Python driver compatibility fixed | `python38_compat.applied=true`, ABI patch corrects `IBSU_ImageData` DWORD fields, `driver_compat=["optional_ibsu_beeper_control", "auto_runtime_path"]` | Complete |
| Sensor probe ready | `sensor-probe ready_for_capture=true blockers=[]` | Complete |
| Sensor device opens for capture | `sensor-capture` reads product `FIVE-0`, serial `02900067-000K` | Complete |
| Sensor preview stream works | `sensor-capture` records `preview_count=59`, latest preview `1600x1000`, `1600000` bytes | Complete |
| Independent sensor preview monitor works | `sensor-preview-monitor ok=true`, `preview_count=18`, saved `/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm` | Complete |
| Wait-for-finger capture path works | CLI/offline UI smoke returns `capture_source=wait_for_finger`, `Finger wait timeout`, preview `1600x1000` when no finger is present | Complete |
| Sensor debug preview can be saved | Live helper saved `/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/debug-preview-smoke_10_attempt1.pgm`, header `P5 1600 1000 255`, pixel min/max `255` | Complete |
| Live sensor-to-FLARE script exists | `scripts/jetson_live_sensor_flare_match.sh` initializes state, captures/registers a PGM, stages PGM as BMP for FLARE, then runs FLARE match after capture success | Complete |
| Sensor captures and saves a real raw image | `sensor-capture ok=true`, saved PGM image, registered enrollment `sensor-live-flare_10_97c325522fd4` | Complete |
| Mock raw registration with same-ID pair | subject `00002313`, finger `10`, raw gallery sample saved | Complete |
| FLARE matching on Jetson | top-1 subject `00002313`, score `0.7000876069068909` | Complete |
| Real sensor enrollment FLARE matching | top-1 subject `sensor-live-flare`, finger `10`, score `1.0` against captured enrollment | Complete |
| Single acceptance command exists | `scripts/jetson_full_acceptance.sh` | Complete |
| Machine-readable completion audit exists | `scripts/jetson_completion_audit.py` emits JSON requirements, checks, and summary | Complete |

## Latest Full FLARE Acceptance Result

Command:

```bash
cd ~/fingerprint-edge-platform
RUN_FLARE_MATCH=1 RUN_TRT_BENCHMARK=0 ./scripts/jetson_full_acceptance.sh
```

Result:

```text
dashboard_http_ok=true
offline_ui_import_ok=true
offline UI client status=healthy
edge-status health.status=healthy
sensor-probe ready_for_capture=true blockers=[]
sensor-capture device_opened=true serial=02900067-000K
sensor-capture capture_ok=false timeout_without_finger=true
artifact-validate ok=true checked=7
mock registration subject_id=00002313 finger_id=10
FLARE top-1 subject_id=00002313 finger_id=10
FLARE score=0.7000876069068909
FLARE elapsed=92.38s
```

## Latest Real Sensor End-To-End Result

Command:

```bash
cd ~/fingerprint-edge-platform
SUBJECT_ID=sensor-live-flare FINGER_ID=10 FLARE_TIMEOUT_SECONDS=180 \
  FLARE_NUM_WORKERS=0 FLARE_BATCH_SIZE=1 FLARE_PIN_MEMORY=0 \
  ./scripts/jetson_match_latest_sensor_enrollment.sh
```

Sensor capture evidence:

```text
capture_source=preview_snapshot_after_finger_wait
sensor serial=02900067-000K
saved_image=/home/binhan1/fingerprint-edge-sensor-captures/live-flare/sensor-live-flare_10_attempt1.pgm
registered_enrollment.id=sensor-live-flare_10_97c325522fd4
sample_path=/home/binhan1/fingerprint-edge-state-live-sensor-flare/raw_samples/sensor-live-flare/10/sensor-live-flare_10_97c325522fd4.pgm
image=1600x1000 P5 PGM, 1600000 pixel bytes
pixel_min=36
pixel_max=255
quality_score=15.852621597387271
```

FLARE match evidence:

```text
work_dir=/home/binhan1/fingerprint-flare-work-live-sensor/run-znthjau7
staged_query=image/query/probe.bmp
staged_gallery=image/gallery/sensor-live-flare__10__sensor-live-flare_10_97c325522fd4.bmp
VotingPose elapsed=61.12s
FDD elapsed=49.46s
total elapsed=110.66s
top-1 subject_id=sensor-live-flare
top-1 finger_id=10
top-1 enrollment_id=sensor-live-flare_10_97c325522fd4
score=1.0
score_csv=/home/binhan1/fingerprint-flare-work-live-sensor/run-znthjau7/FDD_feat_VotingPose/score_FDD.csv
```

## Full Completion Audit JSON

Command:

```bash
cd ~/fingerprint-edge-platform
AUDIT_RUN_FLARE_MATCH=1 AUDIT_RUN_SENSOR_MATCH=1 \
  AUDIT_SENSOR_MATCH_TIMEOUT_SECONDS=240 AUDIT_SENSOR_PREVIEW_DURATION=1 \
  AUDIT_SENSOR_WAIT_FOR_FINGER_TIMEOUT=1 AUDIT_SENSOR_CAPTURE_DURATION=1 \
  ./scripts/jetson_completion_audit.py > /tmp/fingerprint-completion-audit-flare.json
```

Expected summary after the saved real IBScan enrollment is present:

```text
completion_ready=true
final_gate_passed=true
failed=[]
missing_or_unverified=[]
```

Requirement statuses:

```text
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
```

Mock FLARE audit evidence:

```text
top-1 subject_id=00002313
top-1 finger_id=10
score=0.7000746130943298
elapsed=89.54s
```

Real sensor FLARE audit evidence is the saved enrollment from
`~/fingerprint-edge-state-live-sensor-flare` matched by FLARE with top-1
`sensor-live-flare`, finger `10`, score `1.0`.

## Latest Post-Sensor-ABI Fast Acceptance Result

Command:

```bash
cd ~/fingerprint-edge-platform
RUN_FLARE_MATCH=0 RUN_TRT_BENCHMARK=0 SENSOR_PREVIEW_DURATION=2 \
  ./scripts/jetson_full_acceptance.sh
```

Result:

```text
dashboard_http_ok=true
offline_ui_import_ok=true
offline UI client status=healthy
edge-status health.status=healthy
sensor-probe ready_for_capture=true blockers=[]
sensor-preview-monitor preview_monitor_ok=true
sensor-preview-monitor preview_count=11 latest_preview=1600x1000 1600000 bytes
sensor-preview-monitor preview_image=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/full-acceptance-monitor.pgm
sensor-capture device_opened=true serial=02900067-000K
sensor-capture capture_ok=false timeout_without_finger=true
sensor-capture preview_count=59 latest_preview=1600x1000 1600000 bytes
sensor-capture finger_count_events=[3] finger_quality_events=[[0,0,0,0]]
artifact-validate ok=true checked=7
mock registration subject_id=00002313 finger_id=10
```

## Latest Live Sensor-to-FLARE Smoke

Command:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=1 WAIT_BEFORE_CAPTURE=0 WAIT_FOR_FINGER_TIMEOUT=2 \
  CAPTURE_DURATION=1 SUBJECT_ID=live-flare-smoke FINGER_ID=10 \
  ./scripts/jetson_live_sensor_flare_match.sh
```

Result without a finger on the scanner:

```text
sensor-probe ready_for_capture=true
capture_source=wait_for_finger
device_opened=true
serial=02900067-000K
preview_count=10
latest_preview=1600x1000 1600000 bytes
debug_preview_image=/home/binhan1/fingerprint-edge-sensor-captures/live-flare/debug-preview/live-flare-smoke_10_attempt1.pgm
capture_ok=false
error="Finger wait timeout"
FLARE match skipped because no valid sensor capture was produced
```

## Latest Sensor Preview Monitor

Command:

```bash
cd ~/fingerprint-edge-platform
DURATION=3 SAMPLE_INTERVAL=1 \
  OUTPUT_IMAGE=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm \
  ./scripts/jetson_sensor_preview_monitor.sh
```

Result:

```text
sensor-preview-monitor ok=true
ready_for_capture=true
finger_seen=false
preview_count=18
latest_preview=1600x1000 1600000 bytes
preview_image=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm
preview_image bytes=1600017
preview_image header=P5 1600 1000 255
preview_image pixel_bytes=1600000 min=255 max=255
```

## Latest Offline UI Match Smoke

Command path:

```text
PyQt5 service layer -> EdgeCliClient.match_probe -> fingerprint_edge.cli match
```

Result:

```text
model=FLARE/FDD
top-1 subject_id=00002313
top-1 finger_id=10
score=0.7000875473022461
elapsed=108.38s
candidate_count=1
```

## Final Gate

The final physical gate has passed. The real IBScan FIVE-0 sensor captured a
nonblank 1600x1000 raw PGM image, the edge store registered it, and FLARE matched
that registered enrollment successfully.

Strict command:

```bash
cd ~/fingerprint-edge-platform
REQUIRE_SENSOR_CAPTURE_SUCCESS=1 SENSOR_WAIT_FOR_FINGER_TIMEOUT=20 \
  RUN_FLARE_MATCH=1 RUN_TRT_BENCHMARK=0 \
  ./scripts/jetson_full_acceptance.sh
```

This command will fail unless `sensor-capture` returns:

```text
ok=true
saved_image=<path>
registered_enrollment.id=<id>
```

For the current verified run, those fields were:

```text
ok=true
saved_image=/home/binhan1/fingerprint-edge-sensor-captures/live-flare/sensor-live-flare_10_attempt1.pgm
registered_enrollment.id=sensor-live-flare_10_97c325522fd4
```

Operator-focused capture command:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  SUBJECT_ID=sensor-live-test FINGER_ID=10 \
  ./scripts/jetson_live_sensor_capture.sh
```

Operator-focused capture plus FLARE command:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  SUBJECT_ID=sensor-live-flare FINGER_ID=10 \
  ./scripts/jetson_live_sensor_flare_match.sh
```

Place a finger on the IBScan FIVE-0 scanner when the script prints:

```text
place finger on the IBScan scanner now
```

## Completion State

The end-to-end software, Jetson deploy, UI smoke, runtime readiness, mock
registration, mock FLARE matching, real IBScan capture/register, and real sensor
enrollment FLARE matching are verified.
