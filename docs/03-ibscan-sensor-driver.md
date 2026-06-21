# IBScan Sensor Driver Usage

This document defines how the new platform should use the IBScan sensor code
from the existing prototype:

```text
/home/linhdang/workspace2/jetson-fingerverify-app
```

The relevant prototype files are:

```text
mdgt_edge/sensor/base.py
mdgt_edge/sensor/ibscan_driver.py
mdgt_edge/sensor/ibscan_types.py
mdgt_edge/sensor/remote_driver.py
web/backend/services/sensor_service.py
mdgt_edge/ui/services/ibscan_service.py
tools/install_ibscan_jetson.sh
```

## Driver Layers In The Prototype

```text
SensorDriver
  abstract base interface

IBScanUltimateDriver
  low-level ctypes wrapper over libIBScanUltimate.so and libIBScanNFIQ2.so

IBScanSensorDriver
  high-level adapter implementing SensorDriver

IBScanService
  Qt/QThread command-queue wrapper used by the desktop UI

SensorService
  FastAPI singleton wrapper used by the web backend
```

For this platform, the best long-term design is:

```text
sensor-agent
  -> imports IBScanSensorDriver or a future migrated package
  -> owns all SDK calls
  -> exposes stable HTTP/gRPC/WebSocket API

recognition-runtime
  -> never imports IBScan SDK directly
  -> receives FingerprintSample from sensor-agent
```

## Jetson Runtime Requirements

IBScanUltimate requires native shared libraries on the Jetson host.

The prototype driver searches these locations:

```text
MDGT_IBSCAN_LIB_DIR
IBSCAN_LIB_DIR
/usr/lib
/usr/local/lib
/usr/lib/aarch64-linux-gnu
/opt/IBScanUltimate/lib
/opt/IBScanUltimate/lib/aarch64-linux-gnu
```

Required core library:

```text
libIBScanUltimate.so
```

Optional NFIQ2 library:

```text
libIBScanNFIQ2.so
```

The prototype install helper:

```bash
sudo bash tools/install_ibscan_jetson.sh /path/to/IBScanUltimate_sdk
export MDGT_IBSCAN_LIB_DIR=/opt/IBScanUltimate/lib
```

The install helper also adds udev rules for:

```text
IBScan FIVE-0: 113f:1500
Legacy USB:   0483:5720
```

In the new platform this should become a managed `sensor_runtime` artifact, not
a manual install step.

If the vendor SDK package is not available yet, install only USB access rules:

```bash
sudo bash drivers/ibscan/install_usb_rules_jetson.sh
```

This prepares permissions for sensor detection, but capture still requires
`libIBScanUltimate.so`.

Structured readiness probe:

```bash
PYTHONPATH=src python -m fingerprint_edge.cli sensor-probe
```

If `sensor-probe` reports `usb_enumeration_error`, the device has not reached
the user-space IBScan driver yet. Typical Jetson-side causes are insufficient
USB power, a charge-only or weak data cable, a problematic hub port, or a device
that needs a full unplug/replug/power cycle. In that state `lsusb` will not show
`113f:1500` or `0483:5720`, so installing Python wrappers alone will not fix
capture.

## Jetson ctypes ABI Compatibility

The vendor wrapper deployed on the Jetson can map `DWORD` to `c_ulong` inside
`IBSU_ImageData`. The official Linux header defines:

```c
typedef unsigned int DWORD;
```

On aarch64, `c_ulong` is 8 bytes, while the SDK structure expects 4-byte
`DWORD` fields. If this is not corrected, preview callbacks fire but image
metadata is corrupted.

The platform CLI preloads `mdgt_edge.sensor.ibscan_types` and patches these
fields at runtime before importing `ibscan_driver`:

```text
IBSU_ImageData.Width        c_ulong -> c_uint
IBSU_ImageData.Height       c_ulong -> c_uint
IBSU_ImageData.ProcessThres c_ulong -> c_uint
```

Latest Jetson evidence after this compatibility patch:

```text
device product=FIVE-0
serial=02900067-000K
abi_patch.applied=true
preview_count=59
latest_preview=1600x1000, 1600000 bytes
finger_count_events=[3]        # NON_FINGER
finger_quality_events=[[0,0,0,0]]
preview mean=255.0 stddev=0.0 # blank platen, no finger image
```

For driver diagnostics that should not register or save an enrollment, use the
preview monitor. It opens the IBScan device, streams preview frames for a short
window, and optionally saves the latest preview as a PGM image.

```bash
cd ~/fingerprint-edge-platform
DURATION=3 SAMPLE_INTERVAL=1 \
  OUTPUT_IMAGE=~/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm \
  ./scripts/jetson_sensor_preview_monitor.sh
```

Latest monitor evidence:

```text
sensor-preview-monitor ok=true
ready_for_capture=true
finger_seen=false
preview_count=18
latest_preview=1600x1000, 1600000 bytes
preview_image=/home/binhan1/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm
preview mean=255.0 stddev=0.0
pgm header="P5\n1600 1000\n255\n"
pgm pixel_bytes=1600000 min=255 max=255
```

When the native SDK and USB device are ready, capture one sample through the
platform CLI:

```bash
PYTHONPATH=src python -m fingerprint_edge.cli sensor-capture \
  --driver-root /home/binhan1/SDK-Fingerprint-sensor/jetson-nano-fingerpint \
  --mode enroll \
  --capture-duration 4 \
  --wait-for-finger-timeout 20 \
  --debug-preview-image ~/fingerprint-edge-sensor-captures/debug-preview/latest.pgm \
  --output-dir ~/fingerprint-edge-sensor-captures \
  --state-dir ~/fingerprint-edge-state-sensor \
  --subject-id sensor-test \
  --finger-id 10
```

With `--wait-for-finger-timeout`, the command starts preview streaming, waits
for a nonblank/finger preview, then keeps the finger stable for
`--capture-duration` seconds before taking the result. The command saves the
captured grayscale image, then registers it in the edge state directory when
`--state-dir`, `--subject-id`, and `--finger-id` are all provided. If USB,
native runtime, or finger detection is missing, it returns structured JSON with
the embedded `sensor-probe` result and `sensor_events` telemetry.

`--debug-preview-image` saves the latest preview frame even when the capture is
not a valid fingerprint enrollment. This is for operator diagnostics only; it is
not registered in the edge store unless the main capture result is `ok=true`.

For the physical end-to-end gate, use the live sensor-to-FLARE helper. It
captures a PNG, registers it in the local edge state, then runs FLARE matching
against that registered gallery.

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  SUBJECT_ID=sensor-live-flare FINGER_ID=10 \
  ./scripts/jetson_live_sensor_flare_match.sh
```

If no finger is detected, the helper exits before FLARE and saves only the
diagnostic preview frame. Latest no-finger smoke returned
`capture_source=wait_for_finger`, `preview_count=10`, `latest_preview=1600x1000`,
and `error="Finger wait timeout"`.

## Minimal Direct Usage

This is the direct usage pattern from the current driver. It is acceptable for
local tests, but production code should wrap it inside `sensor-agent`.

```python
from mdgt_edge.sensor.ibscan_driver import IBScanSensorDriver

sensor = IBScanSensorDriver()

if not sensor.open():
    raise RuntimeError("IBScan sensor is not available")

try:
    info = sensor.get_info()
    print(info.name, info.serial_number, info.firmware_version)

    capture = sensor.capture_image()
    if not capture.success:
        raise RuntimeError(capture.error)

    raw = capture.image_data
    width = capture.width
    height = capture.height
    quality = capture.quality_score
    has_finger = capture.has_finger

finally:
    sensor.close()
```

## Enrollment Capture Usage

Enrollment should prefer a longer capture window so the sensor can collect a
better sample.

```python
from mdgt_edge.sensor.ibscan_driver import IBScanSensorDriver

sensor = IBScanSensorDriver()
sensor.open()

try:
    result = sensor.capture_image_for_enroll(capture_duration=4.0)
    if not result.success:
        raise RuntimeError(result.error)

    raw = result.image_data
    width = result.width
    height = result.height
    finger_count = result.finger_count
    segments = result.segment_images
    segment_qualities = result.segment_qualities

finally:
    sensor.close()
```

Enrollment flow should save `raw` before embedding extraction.

## NFIQ2 Usage

Use NFIQ2 only when the runtime library is available.

```python
if sensor.supports_nfiq2:
    nfiq2_score = sensor.get_nfiq2_score(raw, width, height)
else:
    nfiq2_score = None
```

Platform behavior:

- If NFIQ2 is available, store the numeric score.
- If unavailable, store `null` and fall back to software quality scoring.
- Do not silently pretend NFIQ2 was run.

## PAD / Spoof Usage

IBScanUltimate can expose hardware PAD/spoof support depending on device and
SDK configuration.

```python
if sensor.supports_spoof_detection:
    sensor.enable_spoof_detection(True)
    sensor.set_spoof_level(3)
    is_spoof = sensor.is_spoof_detected(raw, width, height)
else:
    is_spoof = None
```

Platform behavior:

- Hardware PAD result is one signal in the PAD stage.
- Model-based PAD can still run after capture.
- The final PAD decision must record which sources were used.

Example PAD result:

```json
{
  "hardware_supported": true,
  "hardware_is_spoof": false,
  "model_used": "pad-v1.2.0",
  "model_score": 0.03,
  "decision": "live"
}
```

## LED And Beep Usage

The driver supports simple operator feedback.

```python
from mdgt_edge.sensor.base import LEDColor

sensor.led_on(LEDColor.GREEN)
sensor.beep(100)
sensor.led_off()
```

In the platform this should be policy-driven:

```text
capture_success      -> green LED + short beep
capture_fail         -> red LED
spoof_detected       -> red LED + longer beep
enrollment_complete  -> green LED + short beep
```

## Export Usage

IBScanUltimate can export formats useful for forensic workflows.

```python
png_path = sensor.export_image(raw, width, height, format="png")
wsq_bytes = sensor.wsq_encode_mem(raw, width, height)
iso_template = sensor.convert_to_iso_template(raw, width, height)
```

For the platform:

- Store raw image as the primary source.
- Store WSQ/PNG/JP2/ISO as derived artifacts.
- Tie exports to `sample_id`, `sensor_runtime_version`, and `export_format`.

## Proposed Sensor-Agent API

The platform should expose a stable API around this driver.

### Status

```text
GET /sensor/status
```

Response:

```json
{
  "connected": true,
  "vendor": "Integrated Biometrics",
  "product_name": "IB FIVE-0",
  "serial_number": "...",
  "firmware_version": "...",
  "resolution_dpi": 500,
  "capabilities": {
    "preview": true,
    "nfiq2": true,
    "pad": true,
    "multi_finger": true,
    "wsq": true,
    "iso_template": true,
    "led": true,
    "beep": true
  }
}
```

### Capture

```text
POST /sensor/capture
```

Request:

```json
{
  "mode": "verify",
  "image_type": "flat_single",
  "resolution_dpi": 500,
  "timeout_ms": 10000,
  "enroll_capture_duration_ms": 4000
}
```

Response:

```json
{
  "sample_id": "local-sample-id",
  "success": true,
  "width": 800,
  "height": 750,
  "dpi": 500,
  "format": "raw_gray8",
  "raw_sha256": "...",
  "raw_object_uri": "edge://samples/local-sample-id.raw",
  "quality_score": 45.2,
  "nfiq2_score": 62,
  "has_finger": true,
  "finger_count": 1,
  "pad": {
    "hardware_supported": true,
    "hardware_is_spoof": false
  },
  "latency_ms": 830
}
```

### Preview Stream

```text
WS /sensor/preview
```

The preview stream should publish frames and finger status. It must not race
with request-time capture. A capture session manager should own locking.

## Capture Session Manager

The prototype has two useful patterns:

- FastAPI uses `run_in_executor` to avoid blocking the event loop.
- Qt UI uses a command queue in `IBScanService`.

The platform should use a command queue or actor-style worker:

```text
sensor-agent process
  - one driver instance
  - one command queue
  - one active capture session
  - preview subscribers
  - capture lock
```

This avoids concurrent calls such as:

```text
live preview capture
verify capture
enroll capture
NFIQ2/PAD check
```

from corrupting sensor state.

## Known Prototype Gaps To Fix During Migration

The prototype is useful, but the platform should clean up these issues:

- `web/backend/services/sensor_service.py` expects methods such as
  `capture_multi_finger`, `check_spoof`, and `set_spoof_config`, while
  `IBScanSensorDriver` currently exposes different method names.
- `IBScanSensorDriver.check_finger()` currently returns whether the driver is
  open, not a true finger-presence signal. Prefer finger-count callbacks or
  capture result `finger_count`.
- The web endpoint returns base64 image data. Internal platform services should
  prefer object URIs and hashes to avoid copying large images through JSON.
- Runtime installation is script-based. It should become a versioned
  `sensor_runtime` artifact.
- Sensor runtime health should be included in deployment state, just like model
  runtime health.

## Target Integration Rule

No code outside `sensor-agent` or driver packages should import:

```python
mdgt_edge.sensor.ibscan_driver
```

Other services should depend only on:

```text
sensor-protocol
fingerprint-schemas
```
