# Jetson Deploy Report

Date: 2026-06-13

Target:

```text
host: binhan1-desktop
kernel: Linux 4.9.253-tegra aarch64
JetPack: R32.7.1
CUDA: 10.2
```

## Deployed Artifacts

The project was deployed to:

```text
/home/binhan1/fingerprint-edge-platform
```

Mock pair fixtures were deployed to:

```text
/home/binhan1/fingerprint-edge-fixtures/00002313_L_500_plain_10.png
/home/binhan1/fingerprint-edge-fixtures/00002313_P_500_plain_10.png
```

## Verified On Jetson

Command:

```bash
cd ~/fingerprint-edge-platform
PYTHON_BIN=/usr/bin/python3.8 \
STATE_DIR=~/fingerprint-edge-state \
GALLERY_IMAGE=~/fingerprint-edge-fixtures/00002313_P_500_plain_10.png \
PROBE_IMAGE=~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png \
./scripts/jetson_smoke.sh
```

Result:

```text
Python 3.8.0
state initialized: /home/binhan1/fingerprint-edge-state/edge_store.sqlite3
registered subject_id=00002313 finger_id=10
raw sample saved under /home/binhan1/fingerprint-edge-state/raw_samples/00002313/10/
list-enrollments returned the registered sample
```

This verifies the Jetson-side raw registration and local SQLite metadata flow.

## Local FLARE Verification

FLARE was verified on the local GPU machine using the same pair:

```text
probe:   00002313_L_500_plain_10.png
gallery: 00002313_P_500_plain_10.png
score:   0.7009987
elapsed: about 4.5-5.0 seconds on RTX 4070
```

The wrapper creates a temporary FLARE dataset, runs `extract_VotingPose.py`,
runs `extract_FDD.py`, and parses `FDD_feat_VotingPose/score_FDD.csv`.

## Jetson FLARE Verification

A dedicated FLARE venv was provisioned at:

```text
~/fingerprint-edge-flare-venv
```

Installed runtime:

```text
Python 3.6.9
torch 1.10.0
cuda True
cuda_version 10.2
cudnn 8201
```

FLARE was copied to:

```text
~/infer_FLARE
```

Jetson match command:

```bash
cd ~/fingerprint-edge-platform
PYTHON_BIN=~/fingerprint-edge-flare-venv/bin/python \
STATE_DIR=~/fingerprint-edge-state-flare-jetson \
GALLERY_IMAGE=~/fingerprint-edge-fixtures/00002313_P_500_plain_10.png \
PROBE_IMAGE=~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png \
FLARE_ROOT=~/infer_FLARE \
WORK_DIR=~/fingerprint-flare-work-jetson \
GPU_ID=0 \
./scripts/jetson_smoke.sh
```

Result:

```text
registered subject_id=00002313 finger_id=10
top-1 score=0.7001141309738159
work_dir=/home/binhan1/fingerprint-flare-work-jetson/run-1c0gawhy
total elapsed=138.25s
VotingPose elapsed=72.61s
FDD elapsed=65.64s
```

This verifies the Jetson-side register -> FLARE match -> ranked output flow.
It does not meet the future 10s latency target. The current adapter runs the
original FLARE batch scripts and reloads models per request. Production needs a
resident model worker, lower DataLoader worker count on Nano, cached gallery
embeddings, and likely TensorRT/ONNX optimization.

## Jetson Export And TensorRT Status

FLARE ONNX artifacts were exported locally and deployed to:

```text
/home/binhan1/fingerprint-edge-artifacts/flare-onnx-v0
```

Exported ONNX files:

```text
flare_votingpose_head.onnx
flare_votingpose_head.dynamic_int8.onnx
flare_fdd_embedding.onnx
flare_fdd_embedding.dynamic_int8.onnx
```

TensorRT FP16 engines were built and benchmarked on Jetson:

```text
flare_fdd_embedding.fp16.engine
  sha256=e91a3e56b319a25fb9b619d21096da4feb3370f30803e68c4241154e1ad4cd57
  build=401.63s
  latency_mean=108.23ms
  latency_p99=114.21ms

flare_votingpose_head.fp16.engine
  sha256=f1c40ac71555ba0a081ff0f886372137d5382b2286cb37dc10dd84999b2d54db
  build=571.56s
  latency_mean=95.07ms
  latency_p99=96.25ms
```

## IBScan Sensor Status

USB rules were installed on the Jetson:

```text
/etc/udev/rules.d/99-fingerprint.rules
113f:1500  IBScan FIVE-0
0483:5720  legacy USB fingerprint sensor
```

Sensor probe command:

```bash
cd ~/fingerprint-edge-platform
PYTHON_BIN=/usr/bin/python3.8 ./scripts/jetson_sensor_probe.sh
PYTHONPATH=src /usr/bin/python3.8 -m fingerprint_edge.cli sensor-probe
```

Observed:

```text
udev rules installed and reloaded
lsusb shows only Realtek hub devices
/opt/IBScanUltimate/lib does not exist
libIBScanUltimate.so missing
libIBScanNFIQ2.so missing
structured sensor-probe ready_for_capture=false
next_action="Plug in or replug the IBScan sensor, then rerun sensor-probe."
```

No IBScan device was visible at the time of testing. The installed repos contain
Python IBScan wrapper code, but no vendor aarch64 runtime libraries. To enable
real sensor capture:

```bash
sudo bash drivers/ibscan/install_usb_rules_jetson.sh
sudo bash drivers/ibscan/install_ibscan_jetson.sh /path/to/IBScanUltimate_sdk
export MDGT_IBSCAN_LIB_DIR=/opt/IBScanUltimate/lib
```

Then replug the device and rerun `scripts/jetson_sensor_probe.sh`.

## Acceptance Command

The Jetson-side acceptance script runs the current deploy checks in one place:

```bash
cd ~/fingerprint-edge-platform
PYTHON_BIN=/usr/bin/python3.8 \
FLARE_PYTHON_BIN=~/fingerprint-edge-flare-venv/bin/python \
STATE_DIR=~/fingerprint-edge-state-acceptance \
ARTIFACT_DIR=~/fingerprint-edge-artifacts/flare-onnx-v0 \
GALLERY_IMAGE=~/fingerprint-edge-fixtures/00002313_P_500_plain_10.png \
PROBE_IMAGE=~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png \
FLARE_ROOT=~/infer_FLARE \
WORK_DIR=~/fingerprint-flare-work-acceptance \
./scripts/jetson_acceptance.sh
```

It verifies:

```text
Python import/compile
raw registration and local enrollment DB
model artifact manifest hashes
TensorRT engine execution through trtexec
FLARE mock pair matching
IBScan runtime and USB readiness probe
```

Latest acceptance run on 2026-06-14:

```text
artifact manifest: ok=true, checked=7

TensorRT benchmark:
  flare_fdd_embedding.fp16.engine
    latency_mean=108.175ms
    latency_p99=113.365ms
    gpu_compute_mean=108.146ms

  flare_votingpose_head.fp16.engine
    latency_mean=94.4324ms
    latency_p99=94.7285ms
    gpu_compute_mean=93.4896ms

FLARE mock pair match:
  subject_id=00002313
  finger_id=10
  score=0.7001141309738159
  total_elapsed=129.68s
  VotingPose_elapsed=63.85s
  FDD_elapsed=65.81s

FLARE worker-tuned mock pair match:
  FLARE_NUM_WORKERS=4
    score=0.7000876069068909
    total_elapsed=103.51s
    VotingPose_elapsed=45.65s
    FDD_elapsed=57.85s
  FLARE_NUM_WORKERS=0
    score=0.7000747323036194
    total_elapsed=99.07s
    VotingPose_elapsed=50.11s
    FDD_elapsed=48.95s

Sensor probe before IBScan SDK install:
  ready_for_capture=false
  udev_rules_installed=true
  USB devices visible: Realtek hub only
  libIBScanUltimate.so: missing
  libIBScanNFIQ2.so: missing
```

The platform now includes `sensor-capture`, which is wired to the existing
`mdgt_edge.sensor.ibscan_driver.IBScanSensorDriver` adapter when a driver root is
provided.

## IBScan SDK 4.3.0 Install And Capture Retest

The updated ARM driver package was copied to the Jetson and extracted under:

```text
/home/binhan1/ibscan-sdk/IBScanUltimate_armv8a_4.3.0
```

The installer placed the runtime at:

```text
/opt/IBScanUltimate/lib
  libIBScanUltimate.so
  libIBScanNFIQ2.so
  libAKXUS.so*
  libuvc.so*
```

Latest sensor probe after SDK install:

```text
lsusb: Bus 001 Device 007: ID 113f:1500
sensor.ready_for_capture=true
sensor.blockers=[]
libIBScanUltimate.so loadable=true
libIBScanNFIQ2.so loadable=true
udev_rules.installed=true
usb_diagnostics.has_enumeration_errors=false
```

The existing Python wrapper needed two compatibility fixes on Jetson:

```text
Python 3.8 annotation compatibility for mdgt_edge.sensor.ibscan_types
IBScanUltimate 4.3.0 beeper symbol compatibility: IBSU_BeeperControl -> IBSU_SetBeeper
```

After the compatibility layer was applied, `sensor-capture` opened the real
device successfully:

```text
product_name=FIVE-0
serial_number=02900067-000K
firmware_version=1.0.3
interface_type=USB
is_locked=false
```

The capture test ended with:

```text
ok=false
error="Capture timeout after enrollment wait"
finger_count=0
image_bytes=0
```

This is now a live capture timeout rather than a driver/runtime failure. The
next physical test should place a finger on the scanner during the capture
window and rerun `sensor-capture`.

## Edge Status Heartbeat

Command:

```bash
cd ~/fingerprint-edge-platform
./scripts/jetson_status.sh
```

Latest status on 2026-06-14:

```text
health.status=healthy
failed_checks=[]
elapsed=5.38s

edge_store.ok=true
edge_store.enrollment_count=1

model_artifacts.ok=true
model_artifacts.checked=7

flare_runtime.ok=true
flare_python=3.6.9
torch=1.10.0
cuda_available=true
cuda_version=10.2
cudnn_version=8201

host.machine=aarch64
JetPack=R32.7.1
CUDA=10.2.300
TensorRT trtexec=/usr/src/tensorrt/bin/trtexec

sensor.ready_for_capture=true
sensor.udev_rules.installed=true
sensor.next_action="Sensor runtime appears capture-ready. Run the IBScan capture command."
```
