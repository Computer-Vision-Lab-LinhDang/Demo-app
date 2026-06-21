# Online And Offline Modes

The platform must support two operating modes on each Jetson edge device:

- Online managed mode.
- Offline standalone mode.

The key rule is that both modes share the same local runtime components. The
mode changes the control surface, not the biometric pipeline implementation.

## 1. Component View

```text
Jetson Edge Device
  edge-agent
    - mode manager
    - sync manager
    - telemetry collector
    - deployment applier

  sensor-agent
    - IBScan/legacy/mock sensor drivers
    - capture sessions
    - preview stream
    - sensor status

  recognition-runtime
    - quality
    - enhancement
    - PAD
    - embedding extraction
    - verify
    - identify
    - local index

  local stores
    - metadata DB
    - raw sample store
    - embedding store
    - index artifacts
    - outbox queue

  offline-ui
    - PyQt5 local operator app
    - enabled only in offline/standalone operation
```

## 2. Online Managed Mode

Online mode means the Jetson is managed by server/orchestrator.

```text
Central Server Dashboard
  -> server-api
  -> site orchestrator
  -> edge-agent on Jetson
  -> sensor-agent / recognition-runtime
```

### Primary Behavior

- Jetson can run headless with no monitor.
- Server dashboard visualizes current Jetson status.
- Orchestrator/server controls desired model versions.
- Sensor runtime and model runtime are managed remotely.
- Logs, metrics, and audit events sync continuously.
- Recognition can still run locally on Jetson.
- Operator can inspect device health from the dashboard.

The first concrete edge status payload is provided by:

```bash
PYTHONPATH=src python -m fingerprint_edge.cli edge-status
```

On Jetson, use `scripts/jetson_status.sh`. The payload includes host resources,
model artifact validation, FLARE runtime readiness, local enrollment counts,
and sensor readiness. This is the status contract the online server/orchestrator
should ingest before a richer agent API exists.

### Online Dashboard Should Show

Per Jetson:

```text
device online/offline
mode: online | offline | degraded
hostname / IP / location
JetPack / CUDA / TensorRT version
active model set
active sensor runtime
sensor connected/disconnected
sensor serial and firmware
current pipeline state
GPU/CPU temperature
RAM / disk usage
local DB size
raw sample queue size
pending sync events
embedding backlog
index version
last capture timestamp
latency p50/p95/p99
PAD rejects
quality rejects
enrollment count
verification/identification count
recent errors
```

### Online Control Actions

From server/orchestrator:

```text
deploy model version
rollback model version
deploy sensor runtime
restart sensor-agent
restart recognition-runtime
set thresholds
set PAD policy
set enhancement policy
rebuild local index
trigger benchmark
pull diagnostics bundle
switch device to offline-allowed mode
```

### Online Data Flow

```text
fingerprint request
  -> local sensor-agent
  -> local recognition-runtime
  -> local result
  -> local audit event
  -> async sync to orchestrator/server
```

The server does not need to be in the low-latency biometric request path.

## 3. Offline Standalone Mode

Offline mode means the Jetson is operated directly with monitor, keyboard, and
mouse connected to the device.

The reference UI style is the existing PyQt app in:

```text
/home/linhdang/workspace2/jetson-fingerverify-app/mdgt_edge/ui
```

For Jetson compatibility, the offline UI should target PyQt5 first. The
prototype already uses a Qt compatibility layer and selects PyQt5 on aarch64 in
`requirements.txt`.

### Primary Behavior

- Jetson displays a local operator UI.
- The device can enroll, verify, and identify without server connectivity.
- Local raw samples, embeddings, index, and audit logs remain available.
- Sync is deferred through a local outbox queue.
- Runtime activation uses the last known-good model and sensor runtime.
- Server-managed policy is cached locally before going offline.

### Offline UI Should Include

Minimum screens:

```text
Live View
  - sensor preview
  - finger count
  - finger quality
  - sensor connection state

Enrollment
  - select/create subject
  - select finger
  - capture N samples
  - quality gate
  - NFIQ2 gate when available
  - PAD gate
  - save raw sample
  - queue embedding extraction

Verify
  - select claimed subject
  - capture probe
  - show score/threshold/decision
  - show model version

Identify
  - capture probe
  - top-k candidates
  - score and threshold
  - local index version

Device
  - sensor status
  - model status
  - local DB/index status
  - sync queue status
  - temperature/RAM/disk

Settings
  - thresholds
  - PAD enable/level
  - enhancement policy
  - NFIQ2 threshold
  - operator feedback LED/beep
```

### Offline Data Flow

```text
operator action in PyQt UI
  -> local edge API or local IPC
  -> sensor-agent
  -> recognition-runtime
  -> local DB/index/sample store
  -> local audit log
  -> outbox event queued for future sync
```

The PyQt UI should call the same local service APIs that online mode uses.
It should not directly own a separate recognition pipeline.

## 4. Mode Manager

`edge-agent` owns the mode state.

Suggested states:

```text
online_managed
offline_standalone
degraded_online
maintenance
```

State definitions:

`online_managed`:

- Server/orchestrator reachable.
- Desired deployment state can be fetched.
- Telemetry and events sync normally.
- Local UI may be disabled or read-only.

`offline_standalone`:

- Local UI enabled.
- Server/orchestrator not required.
- Writes go to local DB and outbox.
- Deployment changes are restricted to cached/approved artifacts.

`degraded_online`:

- Network is unstable or server partially reachable.
- Local biometric operations continue.
- Sync retries in background.

`maintenance`:

- Used for updates, runtime migration, diagnostics, or safe shutdown.
- Biometric request path may be disabled.

## 5. UI Activation Policy

Offline UI can be started in several ways:

```text
manual local launch
systemd service enabled for kiosk mode
edge-agent starts UI when offline mode is activated
operator switches from dashboard to offline-allowed mode before disconnect
```

Recommended Jetson deployment:

```text
online mode:
  edge-agent.service
  sensor-agent.service
  recognition-runtime.service
  offline-ui.service disabled

offline kiosk mode:
  edge-agent.service
  sensor-agent.service
  recognition-runtime.service
  offline-ui.service enabled
```

## 6. Sync Model

Offline operations produce durable events:

```text
subject_created
sample_captured
enrollment_completed
embedding_created
verification_completed
identification_completed
settings_changed
device_diagnostic_event
```

Events are stored in a local outbox:

```text
outbox_event_id
event_type
payload
payload_sha256
created_at
sync_status
retry_count
last_error
```

When connectivity returns:

```text
edge-agent
  -> authenticates with orchestrator/server
  -> uploads pending raw samples
  -> uploads metadata/events
  -> reconciles server acknowledgements
  -> marks outbox events synced
```

Conflict rule:

- Raw sample and recognition events are append-only.
- Subject/profile edits need conflict policy.
- Server policy changes should not silently rewrite historical local decisions.

## 7. Security Differences

Online:

- Server can rotate credentials and policies.
- Dashboard access controls apply.
- Remote diagnostics possible.

Offline:

- Local operator login is required.
- Local DB and raw samples must be encrypted.
- Audit log must be append-only.
- Offline permissions should be cached with expiry if possible.

## 8. Design Implications

Do not build separate online and offline pipelines.

Wrong split:

```text
online API pipeline
offline PyQt pipeline
```

Correct split:

```text
shared local services:
  sensor-agent
  recognition-runtime
  local storage

different control surfaces:
  online dashboard
  offline PyQt UI
```

This lets the PyQt5 offline UI reuse the same sensor driver, model runtime,
quality/PAD/enhancement policy, and local DB/index as the managed online mode.

## 9. Prototype Reuse

Useful parts from `jetson-fingerverify-app`:

```text
mdgt_edge/ui/main_window.py
  - tab structure
  - offline operator workflow
  - local FAISS integration
  - embedding worker integration

mdgt_edge/ui/services/ibscan_service.py
  - command queue for IBScan SDK calls
  - callback-to-UI signal pattern

mdgt_edge/ui/widgets/
  - live view
  - enroll tab
  - identify tab
  - settings tab
  - database tab

mdgt_edge/sensor/
  - IBScan driver
  - legacy USB driver
  - mock driver
```

Migration rule:

- Reuse UI concepts and sensor worker pattern.
- Move business logic out of PyQt widgets into local services.
- Let PyQt call local API/IPC instead of directly owning DB/model/index logic.
