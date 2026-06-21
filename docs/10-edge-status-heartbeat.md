# Edge Status Heartbeat

`edge-status` is the first operational payload for the online server or site
orchestrator. It gives one JSON object per Jetson edge device, covering host
health, local enrollment DB, model artifact state, FLARE runtime readiness, and
sensor readiness.

## Jetson Command

```bash
cd ~/fingerprint-edge-platform
./scripts/jetson_status.sh
```

The script uses these defaults:

```text
DEVICE_ID=$(hostname)
MODE=online_managed
STATE_DIR=~/fingerprint-edge-state-acceptance
ARTIFACT_DIR=~/fingerprint-edge-artifacts/flare-onnx-v0
FLARE_ROOT=~/infer_FLARE
FLARE_PYTHON_BIN=~/fingerprint-edge-flare-venv/bin/python
TRTEXEC=/usr/src/tensorrt/bin/trtexec
```

Run a deeper status check with TensorRT engine benchmark:

```bash
BENCHMARK_ARTIFACTS=1 ./scripts/jetson_status.sh
```

Skip sensor probing if the device is deployed without a sensor:

```bash
SKIP_SENSOR=1 ./scripts/jetson_status.sh
```

## Direct CLI

```bash
PYTHONPATH=src python -m fingerprint_edge.cli edge-status \
  --device-id binhan1-desktop \
  --mode online_managed \
  --state-dir ~/fingerprint-edge-state-acceptance \
  --artifact-dir ~/fingerprint-edge-artifacts/flare-onnx-v0 \
  --flare-root ~/infer_FLARE \
  --flare-python ~/fingerprint-edge-flare-venv/bin/python \
  --trtexec /usr/src/tensorrt/bin/trtexec
```

## Health Semantics

```text
healthy:
  edge store, model artifacts, FLARE runtime, and sensor are all ready

degraded:
  only sensor_capture_ready is false
  model/runtime path is still usable for mock-file and non-sensor tests

unhealthy:
  edge store, model artifacts, or FLARE runtime is missing/invalid
```

Current Jetson status on 2026-06-14:

```text
device_id=binhan1-desktop
mode=online_managed
health.status=healthy
failed_checks=[]

edge_store:
  ok=true
  enrollment_count=1
  subjects=1
  fingers=1

model_artifacts:
  ok=true
  artifact_count=7
  runtime=onnx+tensorrt

flare_runtime:
  files ok=true
  python=3.6.9
  torch=1.10.0
  cuda_available=true
  cuda_version=10.2
  cudnn_version=8201

sensor:
  ready_for_capture=true
  udev_rules.installed=true
  USB device present: 113f:1500
  libIBScanUltimate.so loadable=true
  libIBScanNFIQ2.so loadable=true
  next_action="Sensor runtime appears capture-ready. Run the IBScan capture command."
```

This payload is intentionally JSON-first so the server dashboard can ingest it
without scraping shell logs.

The first real capture retest opened the IBScan FIVE-0 device and read device
metadata, then timed out because no finger was captured during the enrollment
window. That is a capture-state result, not a runtime readiness failure.
