# System Architecture

## High-Level View

```text
Central Server
  - API gateway
  - Dashboard
  - Device registry
  - Model registry
  - Sensor runtime registry
  - Deployment controller
  - Artifact store
  - Fingerprint metadata DB
  - Object store for raw samples
  - Vector/index services
  - Telemetry, logs, audit

Site Orchestrator
  - Manages Jetson devices in one LAN/site
  - Caches model and sensor runtime artifacts
  - Applies rollout/rollback plans
  - Collects device telemetry
  - Maintains local queue when server is unreachable
  - Optionally hosts a larger site-level identification index

Jetson Edge Device
  - Edge agent
  - Sensor agent
  - Recognition runtime
  - Offline PyQt operator UI when standalone mode is enabled
  - Local SQLite/Postgres-lite metadata store
  - Local encrypted raw sample store
  - Local model-versioned embedding store
  - Local FAISS/HNSW index
  - Telemetry collector
```

## Control Plane

The control plane manages system state and deployment state.

Responsibilities:

- Device onboarding and identity.
- Sensor inventory and runtime compatibility.
- Model version registry.
- Desired deployment state per device or device group.
- Rollout, canary, rollback.
- Runtime health and benchmark result collection.
- Operator dashboard and audit log.

The control plane must not be required for every fingerprint request. Edge
devices should keep serving local verify/identify/register flows when the
server is offline.

## Operating Modes

Each Jetson supports two operating modes.

Online managed mode:

```text
server/dashboard
  -> orchestrator
  -> edge-agent
  -> sensor-agent + recognition-runtime
```

The Jetson can run headless. Operators monitor and manage it from the central
dashboard. Device status, model version, sensor status, pipeline latency, GPU
temperature, queue size, and recognition statistics are streamed back to the
server/orchestrator.

Offline standalone mode:

```text
local monitor + keyboard/mouse
  -> offline PyQt UI on Jetson
  -> local edge runtime
  -> local DB/index/sample store
```

The Jetson exposes a local PyQt5 application for direct operation. This mode is
used when the device is disconnected from the management server or deployed in
a location where direct local control is required.

Both modes must use the same underlying `sensor-agent`, `recognition-runtime`,
local DB, and local index. The UI/control surface changes; the biometric
runtime should not fork into two separate implementations.

## Data Plane

The data plane handles biometric operations.

Responsibilities:

- Capture fingerprint sample from sensor.
- Evaluate quality and finger presence.
- Run NFIQ2 if available.
- Enhance low-quality images.
- Run PAD.
- Extract embedding with the selected model version.
- Run verify or identification.
- Persist raw sample, metadata, result, and audit trail.

The data plane runs primarily on Jetson. For large 1:N matching, the probe
embedding can be sent to the site orchestrator index over LAN.

## Runtime Boundaries

```text
sensor-agent
  owns vendor SDK calls and hardware state

recognition-runtime
  owns preprocessing, PAD model, verify model, identify model, and index access

edge-agent
  owns device lifecycle, deployment state, sync, telemetry, and local policy
```

The fingerprint pipeline should not import vendor SDK code directly. It should
request a `FingerprintSample` from `sensor-agent`.

## Artifact Types

Model artifacts:

- PyTorch checkpoint.
- ONNX model.
- TensorRT engine.
- Quantized TensorRT engine.
- Model manifest.
- Benchmark report.

Sensor runtime artifacts:

- Native shared libraries.
- Udev rules.
- Runtime manifest.
- Smoke test scripts.
- Capability report.

Index artifacts:

- FAISS/HNSW index files.
- ID mapping files.
- Index manifest.
- Source model version and embedding metric.

## Latency Target

The target for `register -> match -> output` is under 10 seconds for the online
path. Runtime setup must not happen during this path.

Runtime setup includes:

- Downloading model files.
- Installing sensor libraries.
- Building TensorRT engines.
- Rebuilding large indexes.
- Running model compatibility checks.

These jobs run before activation. Request-time code should use already-loaded
models and ready indexes.

## Deployment Strategy

Each edge device keeps:

- Active model set.
- Previous known-good model set.
- Active sensor runtime.
- Previous known-good sensor runtime.
- Current index version.
- Last successful benchmark report.

Activation flow:

```text
download artifact
  -> verify checksum/signature
  -> install into versioned directory
  -> run smoke test
  -> run benchmark
  -> mark candidate healthy
  -> switch active pointer
  -> report activation event
```

Rollback is pointer-based whenever possible.
