# UI Design

This document defines the operator UI for both control surfaces:

- Central web dashboard for server/orchestrator managed mode.
- Jetson local PyQt5 UI for offline standalone mode.

Both UIs must use the same underlying edge services and data contracts. The UI
surface changes by mode; the fingerprint pipeline does not.

## 1. Shared Product Rules

### Runtime Ownership

```text
web dashboard
  -> server-api
  -> orchestrator
  -> edge-agent
  -> sensor-agent / recognition-runtime

offline PyQt5 UI
  -> local edge API or IPC
  -> edge-agent
  -> sensor-agent / recognition-runtime
```

The UI must not call model code, sensor SDK code, or database tables directly.
It can call APIs and subscribe to streams exposed by local or remote services.

### UI Priorities

```text
1. Show whether the device can capture and match now.
2. Show which model, index, and sensor runtime are active.
3. Keep register, verify, and identify flows short and unambiguous.
4. Make rollout/rollback actions explicit and auditable.
5. Preserve raw sample lineage and model-version traceability.
6. Keep online and offline behavior visually consistent where possible.
```

### Common Status Vocabulary

```text
device health:
  healthy
  degraded
  unhealthy
  maintenance

capture state:
  idle
  warming_up
  waiting_for_finger
  capturing
  quality_check
  pad_check
  enhancing
  extracting_embedding
  matching
  completed
  failed
  cancelled

deployment state:
  active
  candidate
  downloading
  validating
  benchmarking
  staged
  activating
  failed
  rolled_back

sync state:
  synced
  pending
  retrying
  conflict
  blocked
```

### Shared Visual Language

The UIs are operational tools, not marketing surfaces.

```text
density: compact but readable
shape: 4-8 px radius, no nested cards
color: neutral base with status accents
motion: only for progress, live preview, and state transitions
tables: first-class for fleet, audit, deployments, and candidates
charts: small operational time-series, not decorative
icons: use recognizable symbols for status, actions, and tabs
```

Recommended status colors:

```text
healthy/success: green
warning/degraded: amber
error/unhealthy: red
info/active: blue
offline/unknown: gray
maintenance: violet only as accent, not dominant palette
```

### Shared Data Cards

Use these fields consistently across both UIs:

```text
device_id
hostname
site_id
mode
health.status
failed_checks
sensor.ready_for_capture
sensor.serial_number
sensor.firmware_version
active_model_set_id
active_sensor_runtime_id
active_index_id
enrollment_count
embedding_backlog
outbox_pending_count
latency_p50_ms
latency_p95_ms
last_capture_at
last_heartbeat_at
```

## 2. Web Dashboard

### Role

The web dashboard is the remote operations console. It manages many Jetsons,
site orchestrators, model versions, sensor runtimes, deployments, audits, and
diagnostics.

It is optimized for:

```text
fleet monitoring
deployment control
remote diagnostics
model/sensor runtime governance
audit review
operational triage
```

It is not the low-latency fingerprint request path.

### Information Architecture

```text
/login
/overview
/fleet
/sites
/sites/:site_id
/devices
/devices/:device_id
/devices/:device_id/pipeline
/devices/:device_id/sensor
/devices/:device_id/models
/devices/:device_id/data
/devices/:device_id/logs
/deployments
/deployments/:deployment_id
/models
/models/:model_id/versions/:version
/sensor-runtimes
/sensor-runtimes/:runtime_id
/subjects
/subjects/:subject_id
/recognition-events
/audit
/diagnostics
/settings
```

### App Shell

```text
+----------------------------------------------------------------------------+
| top bar: tenant/site selector | search | alerts | current user              |
+----------------------+-----------------------------------------------------+
| primary navigation   | page header: title, status, primary actions         |
|                      +-----------------------------------------------------+
| Overview             | content toolbar: filters, time range, view options   |
| Fleet                +-----------------------------------------------------+
| Sites                |                                                     |
| Devices              | page body                                           |
| Deployments          |                                                     |
| Models               |                                                     |
| Sensor Runtimes      |                                                     |
| Subjects             |                                                     |
| Events               |                                                     |
| Audit                |                                                     |
| Diagnostics          |                                                     |
| Settings             |                                                     |
+----------------------+-----------------------------------------------------+
```

The dashboard should use a fixed left navigation on desktop and a collapsible
navigation on tablet. Mobile can be read-only for triage; deployment actions
should remain desktop-first.

### Overview Page

Purpose: one-screen operational summary for the whole system.

Layout:

```text
summary strip:
  healthy devices
  degraded devices
  offline devices
  active deployments
  pending sync events
  failed capture sessions

left column:
  fleet health by site
  deployment risk panel
  sensor readiness panel

right column:
  recent critical events
  devices needing action
  latest model activation events

bottom:
  latency trend
  PAD/quality reject trend
  enrollment/verify/identify volume
```

Primary actions:

```text
open fleet
open deployments
pull diagnostics for selected device
acknowledge alert
```

Empty states:

```text
no devices onboarded -> show device onboarding command
no heartbeat received -> show orchestrator connectivity checklist
```

### Fleet Page

Purpose: scan and filter all Jetsons.

Table columns:

```text
health
device_id
site
mode
hostname
sensor
model set
index
pending sync
embedding backlog
last heartbeat
last error
actions
```

Filters:

```text
site
health
mode
model set
sensor runtime
has pending deployment
has failed checks
last heartbeat age
```

Row actions:

```text
open device
restart edge-agent
restart sensor-agent
restart recognition-runtime
pull diagnostics
switch to maintenance
```

Bulk actions must require explicit confirmation and show affected device count.

### Site Detail Page

Purpose: manage an orchestrator and all Jetsons in one LAN/site.

Sections:

```text
site status:
  orchestrator health
  server connectivity
  cached model artifacts
  cached sensor runtime artifacts
  site-level index status

device matrix:
  device health by row
  model set by column
  sensor runtime by column
  pending actions

artifact cache:
  model versions available locally
  sensor runtime versions available locally
  cache size
  last refresh

site controls:
  prefetch model
  prefetch sensor runtime
  rebuild site index
  pause rollout
```

### Device Detail Page

Device detail is the most important web page. It must answer:

```text
Can this Jetson capture now?
Which model/index/sensor runtime is active?
What failed recently?
What changed recently?
What action is safe?
```

Header:

```text
device name
health badge
mode badge
site
last heartbeat
primary action: pull diagnostics
secondary actions: restart agents, maintenance mode
```

Tabs:

```text
Overview
Pipeline
Sensor
Models
Data
Sync
Logs
Controls
```

Overview tab:

```text
left:
  health checklist
  sensor readiness
  active model set
  active index
  local DB summary

right:
  host resources
  temperature if available
  RAM/disk/swap
  JetPack/CUDA/TensorRT

bottom:
  recent recognition events
  recent deployment events
  recent errors
```

Pipeline tab:

```text
current pipeline state
last N sessions
latency breakdown:
  sensor capture
  quality/NFIQ2
  enhancement
  PAD
  embedding
  matching
  output persistence

reject breakdown:
  quality reject
  PAD reject
  no finger
  timeout
  runtime error
```

Sensor tab:

```text
connection:
  USB ids
  serial number
  firmware version
  ready_for_capture
  udev rules
  native library paths

capabilities:
  preview
  flat capture
  roll capture
  NFIQ2
  hardware PAD/spoof
  WSQ/ISO export
  LED/beep

actions:
  run sensor probe
  test capture
  restart sensor-agent
  deploy sensor runtime
```

Models tab:

```text
active model set:
  PAD model version
  verify model version
  identify model version
  enhancement model version
  preprocess version
  index version

artifact validation:
  ONNX checksum
  TensorRT engine checksum
  benchmark result
  compatibility result

actions:
  stage candidate
  activate candidate
  rollback
  rebuild embeddings
  rebuild local index
```

Data tab:

```text
local samples
local embeddings
local index
raw sample storage
enrollment counts
embedding backlog
failed extraction jobs
```

Sync tab:

```text
server connectivity
orchestrator connectivity
outbox queue
retry count
last sync error
conflicts
upload raw samples progress
```

Logs tab:

```text
agent logs
sensor logs
recognition logs
deployment logs
kernel USB tail
```

Controls tab:

Controls are high-risk and must be separated from passive status.

```text
restart edge-agent
restart sensor-agent
restart recognition-runtime
switch mode
run benchmark
pull diagnostics
enter maintenance
leave maintenance
```

Every destructive or service-impacting action must produce an audit event.

### Deployments Page

Purpose: manage rollout and rollback of model/sensor artifacts.

Deployment list columns:

```text
deployment_id
target type: device | site | group
artifact type: model | sensor runtime | index | policy
target count
state
progress
created_by
created_at
last_error
```

Deployment detail layout:

```text
plan:
  target selector
  artifact versions
  activation strategy
  benchmark gate
  rollback policy

progress:
  download
  checksum validation
  install
  smoke test
  benchmark
  activation
  post-activation heartbeat

target table:
  device_id
  current version
  target version
  stage
  last update
  error
  action
```

Canary controls:

```text
stage to one device
activate canary
observe for N minutes/events
expand to site
pause
rollback failed targets
rollback all
```

### Model Registry Page

Purpose: show model lineage and deployability.

Model version detail:

```text
model family: PAD | verify | identify | enhancement
model id
model version
architecture
input shape
embedding dimension
metric
preprocess version
training dataset reference
artifact manifest
supported runtimes: pytorch | onnx | tensorrt
supported devices: nano | xavier | orin | server-gpu
benchmark results
known incompatibilities
```

Actions:

```text
upload/register artifact
validate manifest
create deployment
mark deprecated
compare versions
```

### Sensor Runtime Registry Page

Purpose: manage IBScan/native runtime versions.

Runtime detail:

```text
runtime id
vendor
version
arch
supported usb ids
library manifest
udev rules
capabilities
checksum
tested JetPack versions
known symbol compatibility patches
```

Actions:

```text
register runtime
validate runtime
create deployment
mark previous known-good
```

### Subjects Page

Purpose: inspect subjects and biometric source data without mixing model
versions.

Subject detail:

```text
profile
enrolled fingers
raw samples
sample quality
model-versioned embeddings
last verification events
last identification hits
sync state
```

Critical rule:

```text
Do not show an embedding as reusable unless the active model/preprocess version
matches the target operation.
```

### Recognition Events Page

Purpose: audit recognition operations.

Columns:

```text
event_id
timestamp
mode
device
operator
subject/probe
decision
score
threshold
quality
PAD decision
model version
latency
```

Event detail:

```text
request timeline
raw sample pointer
quality/NFIQ2/PAD results
enhancement used
embedding model
matching index
top-k results
audit metadata
```

### Web API Contracts

Initial read-only dashboard can ingest the current `edge-status` JSON. The
production API should expose these contracts:

```text
GET    /api/v1/overview
GET    /api/v1/sites
GET    /api/v1/sites/{site_id}
GET    /api/v1/devices
GET    /api/v1/devices/{device_id}
GET    /api/v1/devices/{device_id}/status
GET    /api/v1/devices/{device_id}/events
GET    /api/v1/devices/{device_id}/logs
POST   /api/v1/devices/{device_id}/commands

GET    /api/v1/model-versions
GET    /api/v1/model-versions/{model_version_id}
POST   /api/v1/model-versions
POST   /api/v1/model-versions/{model_version_id}/validate

GET    /api/v1/sensor-runtimes
GET    /api/v1/sensor-runtimes/{runtime_id}
POST   /api/v1/sensor-runtimes
POST   /api/v1/sensor-runtimes/{runtime_id}/validate

GET    /api/v1/deployments
GET    /api/v1/deployments/{deployment_id}
POST   /api/v1/deployments
POST   /api/v1/deployments/{deployment_id}/pause
POST   /api/v1/deployments/{deployment_id}/resume
POST   /api/v1/deployments/{deployment_id}/rollback

GET    /api/v1/subjects
GET    /api/v1/subjects/{subject_id}
GET    /api/v1/recognition-events
GET    /api/v1/recognition-events/{event_id}
GET    /api/v1/audit-events
```

Command request:

```json
{
  "command_id": "uuid",
  "type": "restart_sensor_agent",
  "reason": "operator_requested_after_capture_timeout",
  "requested_by": "operator_id",
  "idempotency_key": "uuid"
}
```

Command response:

```json
{
  "command_id": "uuid",
  "state": "queued",
  "accepted_at": 1781424052.7143223
}
```

Streaming topics:

```text
device.heartbeat
device.health_changed
device.pipeline_state
device.log
deployment.progress
deployment.failed
recognition.event_created
sync.queue_changed
audit.event_created
```

Use WebSocket or SSE for the dashboard. Use polling only for fallback.

## 3. Offline PyQt5 UI

### Role

The offline UI is the local operator app running directly on Jetson with a
monitor, keyboard, mouse, or touch screen.

It is optimized for:

```text
single-device operation
fast enrollment
local verify/identify
clear capture feedback
offline-safe sync queue
local diagnostics
```

### Technology Choice

Use PyQt5 first for Jetson Nano compatibility. The reference prototype already
uses Qt widgets and an IBScan service pattern. The new UI should keep the UI
thin and move business logic into local services.

Recommended structure:

```text
apps/offline-ui/
  README.md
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
      settings.py
```

### Offline App Shell

```text
+----------------------------------------------------------------------------+
| status bar: mode | sensor | model set | sync | clock | operator            |
+-------------+--------------------------------------------------------------+
| tab rail     | screen header: workflow title, current state, action buttons |
|             +--------------------------------------------------------------+
| Live        |                                                              |
| Enroll      | main workflow area                                           |
| Verify      |                                                              |
| Identify    |                                                              |
| Device      |                                                              |
| Sync        |                                                              |
| Settings    |                                                              |
+-------------+--------------------------------------------------------------+
| footer: last event | latency | local DB | warnings                          |
+----------------------------------------------------------------------------+
```

The UI should remain usable at 1366x768 and 1920x1080. Avoid dense controls
inside fixed-height panels unless they can scroll.

### Global Status Bar

Always visible:

```text
mode: offline_standalone | online_managed | degraded_online | maintenance
sensor: connected | disconnected | busy | error
active model set
active index
sync pending count
storage free
current operator
```

Clicking a status item opens the related Device or Sync screen.

### Live View Screen

Purpose: verify that the scanner and runtime are ready before starting a
workflow.

Layout:

```text
left:
  live sensor preview
  finger count
  quality state
  PAD state when available

right:
  sensor details
  active model set
  capture controls
  latest capture result

bottom:
  recent capture events
```

Actions:

```text
start preview
stop preview
test capture
clear sensor
open sensor diagnostics
```

States:

```text
disconnected:
  show USB/runtime checklist

ready:
  enable capture actions

capturing:
  disable navigation that would interrupt capture

failed:
  show concise error and retry action
```

### Enrollment Screen

Purpose: register raw fingerprint samples and queue model-specific embedding
jobs.

Workflow:

```text
1. Select or create subject.
2. Select finger position.
3. Confirm capture policy:
   sample count
   NFIQ2 threshold
   PAD required
   enhancement policy
4. Capture sample.
5. Show quality/PAD result.
6. Accept or recapture.
7. Save raw sample.
8. Queue embedding extraction for active enrollment models.
9. Show enrollment completion and sync state.
```

Layout:

```text
top:
  subject selector
  finger selector
  sample progress

center-left:
  live preview / captured image

center-right:
  quality result
  NFIQ2 score
  PAD decision
  image dimensions
  capture duration
  model extraction queue status

bottom:
  capture
  accept
  recapture
  complete enrollment
```

Rules:

```text
raw sample is saved before embedding extraction
embedding is tied to model_version and preprocess_version
failed embedding extraction does not delete raw sample
operator must see why a sample is rejected
```

### Verify Screen

Purpose: one-to-one verification against a claimed subject.

Workflow:

```text
1. Select claimed subject.
2. Select finger if required.
3. Capture probe.
4. Run quality/PAD/enhancement.
5. Extract embedding with active verify model.
6. Compare against claimed subject gallery for same model version.
7. Show score, threshold, and decision.
8. Save recognition event locally and queue sync.
```

Layout:

```text
left:
  claimed subject panel
  enrolled fingers
  selected gallery samples

center:
  probe preview/result image
  capture controls

right:
  decision badge
  score
  threshold
  model version
  latency breakdown
  quality/PAD details
```

Decision display:

```text
match
non_match
inconclusive
quality_reject
pad_reject
runtime_error
```

### Identify Screen

Purpose: local 1:N search.

Workflow:

```text
1. Capture probe.
2. Run quality/PAD/enhancement.
3. Extract embedding with active identify model.
4. Search active local index.
5. Show top-k candidates.
6. Save recognition event locally and queue sync.
```

Layout:

```text
left:
  probe image and capture controls

right:
  candidate table
    rank
    subject id
    finger
    score
    threshold state
    sample count
    last enrolled

bottom:
  model/index version
  latency
  audit event id
```

Rules:

```text
do not search an index built for another model/preprocess version
show index version and embedding count
show "index stale" warning if raw samples lack embeddings for active model
```

### Device Screen

Purpose: local diagnostics and readiness.

Sections:

```text
device health checklist
sensor readiness
IBScan runtime libraries
USB device list
model artifacts
TensorRT engines
FLARE/PyTorch runtime
local DB summary
host resource summary
recent errors
```

Actions:

```text
run sensor probe
run edge status
run artifact validation
run TensorRT benchmark
export diagnostics bundle
restart local services
```

High-risk actions should require operator confirmation.

### Sync Screen

Purpose: make offline behavior visible.

Sections:

```text
server/orchestrator connectivity
outbox event counts
raw sample upload queue
metadata sync queue
conflicts
last sync attempt
last sync error
```

Actions:

```text
retry sync
pause sync
resume sync
view event payload
export pending queue summary
```

### Settings Screen

Settings should be grouped by policy source.

Server-managed cached policy:

```text
thresholds
PAD policy
enhancement policy
NFIQ2 threshold
active model set
```

Local operator settings:

```text
sound feedback
LED feedback
screen brightness hint
capture timeout
language
diagnostic logging level
```

Rules:

```text
show when a setting is locally overridden
show expiry for cached offline permissions
write every policy change to audit/outbox
```

### Local API Contracts

The offline UI should call a local API exposed by edge-agent. Initial
implementation can wrap current CLI functions, then evolve into a resident
service.

```text
GET    /local/v1/status
GET    /local/v1/sensor/status
POST   /local/v1/sensor/probe
POST   /local/v1/capture
POST   /local/v1/enrollments
POST   /local/v1/verify
POST   /local/v1/identify
GET    /local/v1/subjects
GET    /local/v1/subjects/{subject_id}
GET    /local/v1/outbox
POST   /local/v1/outbox/retry
GET    /local/v1/settings
PATCH  /local/v1/settings
POST   /local/v1/diagnostics/export
```

Capture request:

```json
{
  "capture_id": "uuid",
  "mode": "enroll",
  "subject_id": "sensor-test",
  "finger_id": "10",
  "capture_duration_seconds": 4,
  "quality_policy": {
    "nfiq2_min": 40,
    "enhance_if_low_quality": true
  },
  "pad_policy": {
    "enabled": true,
    "reject_on_spoof": true
  }
}
```

Capture result:

```json
{
  "capture_id": "uuid",
  "success": true,
  "sample_id": "uuid",
  "raw_object_uri": "local://raw_samples/subject/finger/sample.pgm",
  "width": 1600,
  "height": 1500,
  "dpi": 500,
  "quality_score": 72.4,
  "nfiq2_score": 55,
  "pad_decision": "live",
  "elapsed_ms": 3900
}
```

### PyQt Threading Model

```text
MainWindow
  -> screen widgets
  -> Qt signals/actions
  -> EdgeApiClient worker
  -> local edge API / IPC
  -> sensor-agent / recognition-runtime
```

Temporary migration path:

```text
PyQt widget
  -> IBScanService QThread command queue
  -> IBScan driver
```

The temporary path is acceptable only for sensor UI bring-up. Business logic
must move behind edge-agent/local API before production.

### Offline Error Handling

Common operator-facing messages:

```text
sensor not connected:
  "Scanner is not connected. Check USB and rerun sensor probe."

runtime missing:
  "Sensor runtime is not installed. Use a packaged runtime or switch device."

capture timeout:
  "No fingerprint was captured in the time window."

quality reject:
  "Quality is below policy threshold. Recapture or use enhancement."

PAD reject:
  "Presentation attack detection rejected this sample."

model unavailable:
  "Active model is unavailable. Use last known-good model or enter maintenance."

index stale:
  "Local index does not include all active embeddings for this model version."
```

## 4. Shared API/Event Model

### Heartbeat Payload

The dashboard and offline Device screen both consume the same status shape:

```text
schema_version
collected_at
device_id
mode
health
host
edge_store
model_artifacts
flare_runtime
sensor
elapsed_seconds
```

The current implementation is `fingerprint_edge.cli edge-status`.

### Recognition Event Timeline

Every biometric operation should produce a timeline:

```text
request_created
sensor_capture_started
sensor_capture_completed
quality_completed
enhancement_completed_or_skipped
pad_completed
embedding_completed
matching_completed
result_persisted
outbox_event_queued
```

Each stage should include:

```text
started_at
completed_at
elapsed_ms
status
error_code
error_message
```

### Deployment Event Timeline

```text
desired_state_received
artifact_download_started
artifact_download_completed
manifest_validated
runtime_installed
smoke_test_completed
benchmark_completed
candidate_staged
activation_started
activation_completed
post_activation_heartbeat_received
rollback_started
rollback_completed
```

## 5. Component Inventory

Shared web/offline concepts:

```text
HealthBadge
ModeBadge
SensorStatus
ModelSetSummary
IndexVersionSummary
LatencyBreakdown
QualityResult
PadResult
CapturePreview
PipelineTimeline
DeploymentTimeline
OutboxSummary
AuditEventTable
DiagnosticsPanel
```

Web-specific components:

```text
FleetTable
SiteMatrix
DeviceHeader
DeploymentPlanner
CanaryProgress
ModelVersionTable
SensorRuntimeTable
RecognitionEventExplorer
LogTail
```

PyQt-specific widgets:

```text
KioskStatusBar
TabRail
LivePreviewWidget
FingerSelector
SubjectSelector
CaptureActionBar
CandidateResultsTable
SyncQueueWidget
LocalDiagnosticsWidget
```

## 6. Implementation Phases

### Phase 0: Contract And Static UI Skeleton

```text
docs/11-ui-design.md
apps/dashboard/README.md
apps/offline-ui/README.md
```

Use current CLI outputs as fixtures:

```text
edge-status
sensor-probe
sensor-capture
artifact-list
artifact-validate
artifact-benchmark
```

Current Phase 0 implementation:

```text
apps/dashboard/index.html
apps/dashboard/styles.css
apps/dashboard/app.js
apps/dashboard/fixtures/edge-status.sample.json

apps/offline-ui/run_offline_ui.py
apps/offline-ui/fingerprint_offline_ui/
```

### Phase 1: Read-Only Web Dashboard

```text
server-api ingests heartbeat JSON
dashboard shows overview, fleet, device detail
no remote mutation actions yet
```

Acceptance:

```text
device status appears within one heartbeat interval
sensor ready state is visible
model artifact validation is visible
FLARE/TensorRT runtime state is visible
```

### Phase 2: Offline PyQt5 Shell

```text
offline app launches on Jetson
Device screen calls local status/probe
Live View can test capture
Enrollment can save raw sample
Verify/Identify can run through existing runtime adapters
```

Acceptance:

```text
UI starts on Jetson without server
sensor readiness matches CLI probe
capture timeout and capture success are displayed clearly
raw sample is saved before embedding extraction
```

### Phase 3: Deployment Controls

```text
model/sensor runtime registry
deployment planner
canary rollout
rollback
diagnostics bundle
audit trail
```

Acceptance:

```text
every command has command_id and idempotency key
every command produces audit event
failed activation can rollback to previous known-good runtime
```

### Phase 4: Production Hardening

```text
operator roles and permissions
offline permission cache
encrypted local stores
append-only audit logs
conflict resolution for offline sync
live WebSocket/SSE streams
```

## 7. Open Decisions

```text
web frontend stack:
  recommended: React + TypeScript + TanStack Query + chart/table libraries

server API stack:
  recommended: FastAPI first, because existing runtime is Python

offline UI runtime:
  PyQt5 first for Jetson Nano compatibility

local API transport:
  HTTP on localhost is easiest for MVP
  Unix domain socket or gRPC can be considered later

preview stream:
  local PyQt signal path for MVP
  MJPEG/WebSocket stream once sensor-agent is resident
```

## 8. Done Criteria For UI Design

This design is complete enough to start implementation when:

```text
web route map exists
offline screen map exists
common status vocabulary exists
device detail fields map to edge-status payload
capture/enrollment/verify/identify flows are explicit
deployment controls are separated from passive monitoring
API and event contracts are defined
acceptance phases are defined
```
