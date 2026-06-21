# Current System Analysis

This document analyzes the current prototype architecture in:

```text
/home/linhdang/workspace2/jetson-fingerverify-app
```

The current system is best understood as a Jetson edge prototype with two
application fronts:

- A PyQt desktop application with richer real sensor behavior.
- A FastAPI web backend with real sensor endpoints but simulated
  verify/identify/enroll logic.

It is not yet a complete server/orchestrator/edge platform.

## 1. Current Component Map

```text
jetson-fingerverify-app/
  run_ui.py
  mdgt_edge/
    sensor/
    pipeline/
    database/
    ui/
  web/
    backend/
    frontend/
  tools/
  deploy/
  config/
```

## 2. Application Entry Points

### Desktop UI

Main path:

```text
run_ui.py
  -> mdgt_edge/app.py
  -> mdgt_edge/ui/main_window.py
```

This path contains the richest edge flow:

- IBScan sensor startup.
- Preview frames.
- Enrollment wizard.
- Identification tab.
- Local SQLite persistence.
- Background embedding extraction.
- Local FAISS index.
- Sensor LED/beep feedback.

### Web Backend

Main path:

```text
web/backend/main.py
  -> routers/sensor.py
  -> routers/verification.py
  -> routers/users.py
  -> routers/models.py
  -> routers/system.py
```

This path has useful API boundaries but is less complete:

- Sensor API is connected to actual drivers.
- User/database APIs use SQLite repositories.
- Verify/identify/enroll in `PipelineService` are currently simulated.
- Model management scans/uploads/activates files but does not fully integrate
  with the active inference runtime.

## 3. Main Use Cases

### Sensor Status

Current flow:

```text
GET /api/v1/sensor/status
  -> SensorService.get_info()
  -> driver.get_info()
  -> return connection and hardware metadata
```

Supported details:

- Connected state.
- USB vendor/product.
- Resolution.
- Hardware user count for legacy USB device.
- Real hardware vs mock fallback.

Gap:

- Capability reporting is not formalized.
- IBScan-specific serial and firmware exist in driver, but web response does
  not expose everything consistently.

### Live Preview

Current desktop flow:

```text
IBScanService.begin_capture()
  -> IBScanUltimateDriver.begin_capture()
  -> SDK preview callback
  -> Qt signal preview_frame
  -> LiveView / Enroll / Identify tabs
  -> MainWindow caches latest frame
```

Current web flow:

```text
WS /sensor/stream
  -> repeated capture_image()
  -> base64 frame response
```

Design observation:

- Desktop preview uses the native SDK callback model and is closer to the right
  architecture.
- Web preview repeatedly calls capture, which can fight with request-time
  capture and should be replaced by a capture-session/preview-stream model.

### Enrollment

Current desktop flow:

```text
select/create user
  -> select finger(s)
  -> start or reuse live preview
  -> grab latest preview frame
  -> reject blank/white frames
  -> pass sample to enrollment tab
  -> save user if needed
  -> create fingerprint DB row with embedding_enc=None
  -> save raw image as .raw + .meta under ~/.mdgt_edge/images
  -> enqueue EmbeddingWorker job
  -> preprocess + infer embedding in background
  -> update DB embedding bytes
  -> add embedding to FAISS index
```

Strength:

- This already follows the right principle: save raw sample first, derive
  embedding asynchronously.

Gaps:

- Raw image persistence is file-based and not encrypted/object-store based.
- Embedding schema is fixed to 256 dimensions.
- Embedding has no `model_version` or `preprocess_version`.
- Enrollment snapshot quality currently uses placeholder values in parts of
  the desktop flow.
- NFIQ2 and PAD are available in the sensor service but not consistently
  enforced in the actual enrollment path.

### Identification

Current desktop flow:

```text
identify requested
  -> ensure sensor open
  -> wait for cached preview frame
  -> snapshot raw bytes
  -> preprocess_for_model()
       - reshape raw gray image
       - deskew
       - CLAHE
       - resize to 224x224
       - grayscale to 3-channel tensor
  -> inference.infer_image()
  -> FAISS search
  -> threshold and show top-k
```

Strength:

- Simple, local, low-latency path.
- Does not require server.
- Uses FAISS exact/IVF selection with numpy fallback.

Gaps:

- Identification is tied to 256-dim embeddings.
- It assumes image-based model input and bypasses the graph-based
  `VerificationPipeline`.
- Index is not versioned.
- Thresholding is local config only, not tied to model manifest.

### Verification

Current state:

- Web `verify_1to1()` is simulated.
- Desktop toolbar routes verification UX toward the identify tab.
- The lower-level `VerificationPipeline.verify()` exists, but it is not the
  primary wired production path.

Gap:

- A real 1:1 verify use case needs a first-class service method:

```text
capture probe
  -> quality/PAD/enhance
  -> extract embedding
  -> load claimed subject embeddings for same model version
  -> score
  -> decision
  -> audit log
```

### Model Management

Current web flow:

```text
models/ directory scan
  -> list .onnx/.trt/.engine/.pt/.pth
  -> upload files
  -> set active model id in memory
  -> simulate conversion/profile
```

Current desktop flow:

```text
startup searches hardcoded model paths
  -> loads ONNX model if found
  -> TRT engine status support exists
```

Strength:

- Multiple runtime backends exist.
- TensorRT subprocess worker is a practical Jetson Nano solution.

Gaps:

- Model activation is not a persistent model registry.
- Active model in web service is not wired into the recognition runtime.
- No model manifest.
- No model compatibility matrix.
- No deployment rollback.
- No model-versioned embedding/index rebuild.

## 4. Sensor Component Design

### Existing Interfaces

```text
SensorDriver
  open()
  close()
  is_connected()
  capture_image()
  check_finger()
  get_info()
  led_on()
  led_off()
  beep()
```

Implementations:

- `USBSensorDriver`: legacy `fingerprint.py` USB device.
- `IBScanSensorDriver`: high-level IBScan adapter.
- `RemoteSensorDriver`: HTTP bridge.
- `MockSensorDriver`: development fallback.

### IBScan Stack

```text
IBScanUltimateDriver
  -> ctypes over libIBScanUltimate.so
  -> callbacks for preview, finger count, quality, result
  -> NFIQ2
  -> PAD/spoof
  -> LED/beeper
  -> WSQ/JP2/PNG/ISO export
  -> duplicate and geometry checks

IBScanSensorDriver
  -> wraps low-level driver into SensorDriver interface
```

### Strong Design Point

`mdgt_edge/ui/services/ibscan_service.py` uses a worker thread and command
queue. This is the right shape for the future `sensor-agent`.

Reason:

- Vendor SDK calls are blocking/native.
- Sensor state is not safely concurrent.
- Preview, enrollment, verification, and PAD/NFIQ2 calls must not race.

### Current Sensor Gaps

- Web `SensorService` expects methods not present on `IBScanSensorDriver` under
  the same names.
- `check_finger()` in `IBScanSensorDriver` does not provide true finger
  presence; it returns whether the device is open.
- Web stream repeatedly calls capture instead of using preview callbacks.
- Sensor capabilities are implicit, not exposed as a stable contract.

## 5. Recognition Pipeline Design

There are two recognition designs in the prototype.

### Graph-Based Pipeline

File:

```text
mdgt_edge/pipeline/pipeline.py
```

Flow:

```text
raw image
  -> FingerprintPreprocessor
  -> minutiae extractor
  -> graph builder
  -> ONNX/TensorRT inference
  -> FAISS search
```

This fits OMFR-style graph/minutiae models.

### Image-Based Desktop Pipeline

File:

```text
mdgt_edge/ui/main_window.py
```

Flow:

```text
raw gray image
  -> deskew
  -> CLAHE
  -> resize 224
  -> 3-channel tensor
  -> infer_image()
  -> FAISS search
```

This fits ViT/FLARE-like fixed image models.

### Architecture Issue

Both pipelines exist, but there is no unified `PipelineRunner` abstraction that
selects based on model manifest.

Target design:

```text
model manifest says:
  input_kind: image | graph | minutiae | signal
  preprocess_version: ...
  embedding_dim: ...
  metric: cosine | l2

PipelineRunner selects:
  image pipeline
  graph pipeline
  PAD pipeline
  enhancement pipeline
```

## 6. Inference Runtime Design

Existing backends:

- `ONNXBackend`
- `TensorRTBackend`
- `TRTCtypesBackend`
- `TRTSubprocessBackend`

Strong design point:

- `TRTSubprocessBackend` handles Jetson Nano Python/TensorRT mismatch by
  running TensorRT inference in a subprocess under system Python.

This should become a formal runtime isolation pattern:

```text
recognition-runtime
  -> model worker process/container
  -> stable binary or RPC protocol
  -> health check
  -> warmup
  -> benchmark
```

Current gaps:

- Runtime selection is ad hoc.
- No manifest-driven selection.
- No per-device benchmark acceptance gate.
- No long-lived model registry state.

## 7. Database And Storage Design

Current local DB:

```text
SQLite
  users
  fingerprints
  verification_logs
  devices
  system_config
```

Strengths:

- Thread-local SQLite connections.
- WAL mode.
- Repository abstraction.
- Immutable dataclass models.

Gaps:

- `fingerprints.embedding_enc` has no explicit model version.
- `Embedding` value object is fixed at 256 dimensions.
- Raw image is not represented as a first-class DB/object-store record.
- Verification log does not capture enough forensic/model metadata.
- No sync/outbox model for orchestrator/server sync.

## 8. Index Design

Current index:

```text
FAISSIndexManager
  -> IndexFlatIP for small galleries
  -> IndexIVFFlat for larger galleries
  -> numpy fallback
```

Strength:

- Good local 1:N starting point.

Gaps:

- Index has no `model_version`.
- Index has no `preprocess_version`.
- Index is updated incrementally but not managed as an activation artifact.
- Delete/deactivate requires rebuild but no versioned rebuild workflow.

## 9. Deployment And Operations

Current state:

- `tools/install_ibscan_jetson.sh` installs IBScan runtime manually.
- `tools/ssh_setup.py`, `ssh_deploy.py`, and model conversion tools support
  development operations.
- `deploy/litestream.yml` suggests SQLite backup replication.

Gaps:

- No central device registry.
- No orchestrator.
- No desired-vs-actual deployment state.
- No rollback flow.
- No model/sensor runtime compatibility matrix.
- No secure artifact distribution.

## 10. Main Architectural Diagnosis

The prototype has strong local building blocks:

- IBScan native driver wrapper.
- Sensor command queue pattern.
- Raw-first enrollment idea.
- Background embedding worker.
- ONNX/TensorRT runtime abstractions.
- FAISS local index.
- SQLite repository layer.
- Desktop UI proving practical operator flows.

The current weaknesses are integration boundaries:

- Desktop and web paths duplicate concepts but are not aligned.
- Real sensor capture is not consistently wired into real recognition APIs.
- Model lifecycle is file-based, not registry/manifest-based.
- Embeddings and indexes are not model-versioned.
- Sensor runtime is manually installed, not managed.
- Server/orchestrator/control-plane does not exist yet.

## 11. Recommended Refactor Direction

Phase 1:

```text
extract sensor-agent boundary
  -> migrate IBScan command queue pattern
  -> expose stable capture/status/preview API
  -> keep existing IBScan driver code mostly intact
```

Phase 2:

```text
extract recognition-runtime boundary
  -> define PipelineRunner
  -> support image and graph model pipelines
  -> make model manifest required
```

Phase 3:

```text
fix data model
  -> raw sample table/object store
  -> model-versioned embedding table
  -> model-versioned index artifact
  -> richer recognition event audit
```

Phase 4:

```text
add edge-agent
  -> supervise sensor-agent and recognition-runtime
  -> collect telemetry
  -> manage local desired state
```

Phase 5:

```text
add orchestrator and server control plane
  -> device registry
  -> model registry
  -> sensor runtime registry
  -> rollout/rollback
  -> dashboard
```

## 12. Target Component Split

```text
sensor-agent
  owns:
    IBScan SDK
    USB/udev/native library state
    capture sessions
    preview stream
    sensor hardware PAD/NFIQ2

recognition-runtime
  owns:
    preprocessing
    enhancement
    model inference
    embedding extraction
    FAISS/HNSW index
    verify/identify decisions

edge-agent
  owns:
    local config
    deployment state
    process supervision
    telemetry
    sync queue

orchestrator
  owns:
    site-level device coordination
    artifact cache
    optional large local index

server
  owns:
    source-of-truth registry
    dashboard
    audit
    model/sensor runtime governance
```

This split preserves the useful prototype code while creating the boundaries
needed for a maintainable multi-device platform.
