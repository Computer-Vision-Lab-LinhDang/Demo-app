# UI/UX Redesign: Capture And Enrollment

Date: 2026-06-16

This note records the required UI/UX correction after reviewing the current MVP
offline UI and the local reference project at:

```text
/home/linhdang/workspace2/jetson-fingerverify-app
```

## 1. Current Problems

### Capture Result Is Not Operator-Centric

Current implementation:

```text
apps/offline-ui/fingerprint_offline_ui/main_window.py
  _build_enrollment_tab()
    -> Capture Result = QPlainTextEdit
  _on_worker_finished("capture")
    -> self.capture_result.setPlainText(JSON)
    -> self.preview_label.setText("Captured <path>")
```

Problem:

```text
The operator sees JSON and a file path instead of the captured fingerprint image.
This is not acceptable for a sensor-driven enrollment workflow.
```

Required behavior:

```text
Primary result = grayscale fingerprint image
Secondary result = quality/PAD/NFIQ2/status badges
Debug JSON = hidden/collapsible diagnostics only
```

### No Real Live Sensor Stream In The Offline UI

Current implementation calls blocking CLI commands:

```text
EdgeCliClient.sensor_capture()
  -> python -m fingerprint_edge.cli sensor-capture
  -> returns JSON after completion
```

Problem:

```text
There is no continuously updating preview frame while the operator places a finger.
The operator cannot correct pressure/position before capture.
```

Reference project pattern:

```text
mdgt_edge/ui/services/ibscan_service.py
  -> QThread owns IBScan driver
  -> emits preview_frame(bytes, width, height)
  -> emits finger_count_changed(count)
  -> emits finger_quality_changed(list)
  -> emits capture_complete(result)

mdgt_edge/ui/widgets/live_view.py
  -> converts bytes to QImage/QPixmap
  -> displays live grayscale sensor stream
  -> shows FPS, finger count, quality indicators
```

Required behavior:

```text
Offline UI must subscribe to a sensor stream service.
Preview display updates from sensor frames, not from JSON polling.
Capture button freezes/saves the accepted frame/result image.
```

### Enrollment Uses Free-Text Finger ID

Current implementation:

```text
finger_input = QLineEdit("10")
```

Problem:

```text
Operators should not type numeric finger IDs during normal enrollment.
Finger selection must be visual/explicit and constrained to known positions.
```

Required behavior:

```text
Use a hand/finger selector or constrained combo.
Map display names to durable finger codes.
Show selected finger in all capture instructions.
```

### No Operator-Facing Enrollment List

Problem:

```text
After registration, the operator cannot browse saved person IDs and inspect the
fingerprint images stored for each ID.
```

Required behavior:

```text
Add a Database/List page.
Left side = registered person IDs.
Right side = fingerprint image thumbnails and metadata for the clicked ID.
The list must read the local edge store, not a transient UI session cache.
```

### Identification Is Not A Sensor-First 1:N Flow

Problem:

```text
The previous Identify screen accepted a probe image path, which is useful for
debugging but not the real biometric workflow.
```

Required behavior:

```text
Show live preview.
Capture a temporary probe image from the sensor.
Do not register this probe into the enrollment DB.
Run matching against all enrolled samples.
Return top-k candidates and a top-1 decision for the person ID and finger.
```

### Enrollment Does Not Enforce Two Captures Per Finger

Current implementation captures once per click and immediately registers one
sample. There is no session-level progress for repeated captures.

Required behavior:

```text
Each selected finger requires exactly 2 accepted captures.
The UI shows Sample 1 and Sample 2 thumbnails for each finger.
The operator can retake either sample before final confirmation.
```

## 2. Target Offline Enrollment Workflow

### Screen Structure

```text
Top status strip
  device | mode | sensor | active model | sync queue

Left rail
  subject info
  finger selector
  selected finger list with progress

Center
  live sensor image stream
  current instruction
  capture button
  finger count / quality / PAD indicators

Right rail
  current finger sample slots
    sample 1 thumbnail + status
    sample 2 thumbnail + status
  retake controls
  final confirm button

Bottom
  concise event/status text
  debug drawer only when needed
```

### Step Flow

```text
1. Select or create subject.
2. Select one or more fingers from a hand diagram or fixed combo/list.
3. For each selected finger:
   a. Show current finger name and target sample number.
   b. Start live preview.
   c. Operator places finger.
   d. UI shows live frame, finger count, quality, PAD.
   e. Capture Sample 1.
   f. Show Sample 1 image thumbnail and metadata.
   g. Capture Sample 2.
   h. Show Sample 2 image thumbnail and metadata.
   i. If either sample fails quality/PAD, request retake.
4. Review all selected fingers and two thumbnails per finger.
5. Confirm enrollment.
6. Store raw samples; embeddings remain model-versioned derived artifacts.
```

The persisted order matters:

```text
capture image
  -> save raw image
  -> register row in edge_store.sqlite3 with person ID and finger ID
  -> backend/model runtime may extract embeddings for the active model/index
```

Embedding extraction must be a backend/model-runtime concern. The PyQt UI only
submits the capture and renders state.

## 2.1 Target Offline Identification Workflow

```text
1. Open Identify tab.
2. Start preview and place a finger on the sensor.
3. Capture probe image in verify mode.
4. Save probe as a temporary capture artifact only.
5. Run 1:N match against all enrolled DB samples.
6. Show top-1 identified ID/finger when score passes threshold.
7. Show top-k table for operator review.
```

The probe capture must not create an enrollment row. Enrollment DB mutation is
owned only by the registration flow.

## 2.2 Target Database/List Workflow

```text
1. Open Database tab.
2. Refresh enrollment list from `fingerprint_edge.cli list-enrollments`.
3. Select a person ID.
4. Render every stored fingerprint sample for that ID as an image thumbnail.
5. Show finger label, sample ID, capture mode, quality, and stored path.
```

## 3. Finger Mapping

Use constrained durable IDs. Keep the display names localizable but never store
free text as the finger code.

```text
1  Right thumb
2  Right index
3  Right middle
4  Right ring
5  Right little
6  Left thumb
7  Left index
8  Left middle
9  Left ring
10 Left little
```

Current examples use `finger_id=10`; the UI should display `Left little` while
the store keeps `"10"`.

## 4. Capture Result Contract

Visible UI object:

```text
CaptureSampleView
  image thumbnail
  status: accepted | rejected | retake_required | pending
  quality score
  NFIQ2 score
  PAD: live | spoof | unavailable
  source: sensor serial
  sample path
  timestamp
```

Debug-only object:

```text
raw CLI / service JSON
stderr tail
driver diagnostics
```

The raw JSON should not be the primary display.

## 5. Live Stream Contract

Preferred offline implementation:

```text
PyQt5 UI
  -> SensorStreamService(QThread)
  -> fingerprint_edge IBScan session wrapper
  -> IBScanUltimate callbacks
```

Signals:

```text
preview_frame(bytes, width, height, stats)
finger_count_changed(count)
finger_quality_changed(scores)
capture_completed(CaptureResult)
capture_failed(error)
device_status_changed(status)
```

Frame rendering:

```text
QImage(frame_bytes, width, height, width, QImage.Format_Grayscale8)
QPixmap.fromImage(qimage).scaled(... KeepAspectRatio ...)
```

The service should own sensor I/O off the main thread. The UI thread only
receives Qt signals and renders images.

## 6. Online Dashboard Scope

Online dashboard runs on the server/control plane. It should not be the primary
capture console unless a secured edge stream is explicitly enabled.

Server dashboard should show:

```text
device health
sensor ready/blocked
last heartbeat
last capture summary, if policy allows
model/runtime versions
```

Optional future live preview path:

```text
Jetson edge-agent WebSocket /sensor/stream
  -> server relay/auth
  -> dashboard device-detail live preview
```

This path must be protected because fingerprint images are biometric data.

## 7. MVP Patch Sequence

### Patch 1: Image-First Capture Result

```text
Replace enrollment QPlainTextEdit result with image slots.
Read saved PGM/PNG from sensor-capture result.
Render it in QLabel via QImage/QPixmap.
Move JSON into debug text only.
```

Status: implemented in `apps/offline-ui/fingerprint_offline_ui/main_window.py`.

### Patch 2: Constrained Finger Selection

```text
Replace free-text finger ID with fixed finger selector.
Store durable finger ID string.
Display human-readable finger name.
```

Status: implemented in `apps/offline-ui/fingerprint_offline_ui/main_window.py`.

### Patch 3: Two Captures Per Finger

```text
Enrollment state tracks current subject/finger and two accepted captures.
Capture button text changes: Capture Sample 1 / Capture Sample 2.
After two accepted captures, button disables until operator resets or selects
another finger.
```

Status: implemented. The offline UI can queue multiple selected fingers and
requires two accepted captures per queued finger.

### Patch 4: True Preview Stream

```text
Factor IBScan session from CLI into an importable service.
Add PyQt SensorStreamService modelled after the reference project.
Connect preview_frame to Live and Enroll screens.
```

Status: implemented as a Python 3.8 subprocess bridge:

```text
src/fingerprint_edge/sensor_stream_jsonl.py
apps/offline-ui/fingerprint_offline_ui/services/sensor_stream_service.py
```

Reason: on the Jetson, PyQt5 is available in default `python3`, while the IBScan
driver stack runs correctly in `/usr/bin/python3.8`. The subprocess bridge lets
the Python 3.8 process own the native sensor runtime and stream downsampled
grayscale frames to the PyQt5 process. The UI renders frames as images; JSONL is
an internal transport, not operator-facing output.

Verified on Jetson:

```text
device_opened=true
frame_count=9
source_frame=1600x1000
display_frame=534x334
data_bytes=178356
cli_python=/usr/bin/python3.8
```

### Patch 5: Multi-Finger Wizard

```text
Add hand diagram and selected-finger queue.
Repeat two-capture flow for every selected finger.
Final review shows a grid: one column per finger, two sample thumbnails per
finger.
```

Status: implemented for queue/progress. The current MVP shows the active
finger's two capture slots and the queue progress list. A richer final review
grid is still a polish item.

### Patch 6: Database/List Page

```text
Add a Database tab.
Read local enrollments from edge_store.sqlite3 through the CLI adapter.
Group rows by person ID.
Render fingerprint thumbnails for the selected ID.
```

Status: implemented in `apps/offline-ui/fingerprint_offline_ui/main_window.py`.

### Patch 7: Sensor-First 1:N Identify

```text
Replace path-first Identify UI with live preview plus Capture & Identify.
Capture a probe image without state-dir/subject/finger arguments.
Run match against all enrollments and render top-k table plus top-1 decision.
```

Status: implemented with `EdgeCliClient.sensor_capture_probe()` and the
Identify tab in `apps/offline-ui/fingerprint_offline_ui/main_window.py`.

## 8. Acceptance Criteria

The redesigned offline UI is acceptable only when:

```text
Capture result area shows fingerprint image, not raw JSON.
Live tab displays live grayscale sensor frames while streaming.
Enroll tab prevents arbitrary finger text entry.
Every selected finger requires 2 accepted captures.
Each capture has visible image thumbnail and quality/PAD state.
Operator can retake a failed or bad sample before confirmation.
Raw samples are saved and registered; embeddings are generated later per model.
Registered IDs are browsable, and clicking an ID shows its fingerprint images.
Identify captures from sensor and performs 1:N matching against the enrollment DB.
Identify probe captures do not create enrollment rows.
Debug JSON is still available but visually secondary.
```
