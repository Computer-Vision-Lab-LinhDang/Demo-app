# Offline UI App

Local PyQt5 UI for Jetson offline standalone mode.

The complete screen and contract design is in:

```text
docs/11-ui-design.md
```

## Scope

The offline UI supports one Jetson operated with a local monitor, keyboard,
mouse, or touch screen.

Core workflows:

```text
Live View
Enrollment
Database
Verify
Identify
Device Diagnostics
Sync Queue
Settings
```

## Runtime Rule

The offline UI must call local edge services. It must not directly own model
runtime, sensor SDK lifecycle, local DB writes, or index mutation.

Correct boundary:

```text
PyQt5 UI
  -> local edge API or IPC
  -> edge-agent
  -> sensor-agent
  -> recognition-runtime
```

Temporary sensor bring-up may reuse the existing prototype command-queue
pattern, but production logic should move behind local services.

## Recommended Structure

```text
apps/offline-ui/
  fingerprint_offline_ui/
    app.py
    main_window.py
    state.py
    services/
      edge_api_client.py
      stream_client.py
    widgets/
      status_bar.py
      live_view.py
      enrollment.py
      verify.py
      identify.py
      device.py
      sync.py
      settings.py
```

## MVP Milestone

```text
launch on Jetson with PyQt5
show device/sensor/model status from local status API or CLI adapter
run sensor probe
run test capture
save enrollment raw sample
display capture result as a fingerprint image
require two accepted captures per selected finger
show capture timeout and capture success states clearly
```

The current Jetson sensor path is ready for this milestone: IBScan runtime is
installed, `sensor-probe` is ready, and `sensor-capture` opens the real FIVE-0
scanner.

## Current Implementation

This directory contains a PyQt5 shell backed by the current local CLI:

```text
run_offline_ui.py
fingerprint_offline_ui/
  app.py
  main_window.py
  workers.py
  state.py
  services/edge_cli_client.py
```

Run locally:

```bash
cd apps/offline-ui
python3 run_offline_ui.py
```

The first MVP actions are wired:

```text
Refresh Status -> fingerprint_edge.cli edge-status
Run Probe      -> fingerprint_edge.cli sensor-probe
Test Capture   -> fingerprint_edge.cli sensor-capture
Enroll Capture -> fingerprint_edge.cli sensor-capture with subject/finger inputs
Verify         -> sensor-capture probe, then selected backend as filtered 1:1 match
Identify       -> sensor-capture probe, then selected backend as 1:N search
```

The enrollment MVP now constrains finger selection to known finger positions,
renders accepted capture samples as image thumbnails, and shows live sensor
preview frames in both the Live and Enroll screens.
Operators can add multiple fingers to the enrollment queue. The UI requires two
accepted captures for each queued finger before the queue is complete.
The operator must enter a person ID before capture. Enrollment captures are
saved to the local edge store with that ID and finger code before any matching
or feature extraction flow uses them.

The Database tab reads `list-enrollments` from the local store, shows registered
IDs, and renders stored fingerprint images for the selected ID. The Verify tab
is a sensor-first 1:1 workflow: preview the placed finger, capture a temporary
probe image, match only against the claimed ID/finger, then display both the
captured probe and registered fingerprint image. The Identify tab is a
sensor-first 1:N workflow: preview the placed finger, capture a temporary probe
image without writing it into the enrollment DB, then run matching against all
enrolled samples and show captured probe, best-match image, and top-k candidates.

Settings includes a recognition model selector. `Jetson TRT v2` is the default
for operator Verify/Identify on Jetson Nano. `FLARE FDD` remains a fallback for
debugging and accuracy comparison, but it should not be used as the default
interactive path because the Python FLARE scripts are too slow on Nano.

For interactive matching, run the resident TensorRT service before launching
the UI:

```bash
cd ~/fingerprint-edge-platform
nohup ./scripts/run_jetson_trt_service.sh > /tmp/fingerprint-jetson-trt-service.log 2>&1 &
./scripts/run_offline_ui.sh
```

The UI tries `JETSON_TRT_SERVICE_URL` first and falls back to the CLI TensorRT
path when the service is not running. The fallback is useful for debugging but
slower because it imports TensorRT and loads the engine for every request.

Live preview uses a subprocess bridge because Jetson PyQt5 is available in
default `python3`, while the IBScan driver stack is stable in
`/usr/bin/python3.8`:

```text
PyQt5 UI process
  -> SensorStreamService(QThread)
  -> /usr/bin/python3.8 -m fingerprint_edge.sensor_stream_jsonl
  -> IBScanUltimate preview callbacks
```

Jetson environment overrides:

```text
FINGERPRINT_EDGE_STATE_DIR
FINGERPRINT_EDGE_ARTIFACT_DIR
FINGERPRINT_EDGE_CAPTURE_DIR
FINGERPRINT_EDGE_CLI_PYTHON
FINGERPRINT_EDGE_FLARE_WORK_DIR
FINGERPRINT_EDGE_PROBE_IMAGE
FINGERPRINT_EDGE_WAIT_FOR_FINGER_TIMEOUT
FLARE_ROOT
FLARE_PYTHON_BIN
FLARE_NUM_WORKERS
FLARE_BATCH_SIZE
GPU_ID
IBSCAN_DRIVER_ROOT
MDGT_IBSCAN_LIB_DIR
FINGERPRINT_EDGE_RECOGNITION_BACKEND
JETSON_TRT_PYTHON_BIN
JETSON_TRT_WORKER_ROOT
JETSON_TRT_ENGINE
JETSON_TRT_TIMEOUT_SECONDS
JETSON_TRT_SERVICE_URL
JETSON_TRT_SERVICE_TIMEOUT_SECONDS
```

On Jetson Nano, the UI should normally run with default `python3` because that
environment has PyQt5. The CLI adapter automatically prefers
`/usr/bin/python3.8` when the UI runtime is Python 3.6, which keeps the IBScan
driver compatibility layer available for `sensor-capture`.
