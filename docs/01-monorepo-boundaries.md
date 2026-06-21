# Monorepo Boundaries

Initial target layout:

```text
fingerprint-edge-platform/
  apps/
    server-api/
    dashboard/
    orchestrator/
    edge-agent/
    sensor-agent/
    recognition-runtime/

  packages/
    fingerprint-schemas/
    fingerprint-pipeline/
    model-manifest/
    model-runtime-sdk/
    sensor-protocol/
    deployment-protocol/
    telemetry/
    security/

  drivers/
    ibscanultimate/
    legacy-usb/
    remote-sensor/
    mock-sensor/

  services/
    model-packager/
    embedding-backfill/
    index-builder/
    deployment-controller/
    compatibility-agent/

  infra/
    docker/
    jetson/
    server/
    orchestrator/
    monitoring/

  docs/
    adr/
```

## App Boundaries

`server-api`:

- Source of truth for device/model/deployment metadata.
- Does not perform request-time fingerprint matching for edge devices.

`orchestrator`:

- Site-level coordinator.
- Caches artifacts.
- Manages local Jetson fleet.
- Can host a larger site-level 1:N index.

`edge-agent`:

- Runs on Jetson.
- Applies desired deployment state.
- Syncs with orchestrator/server.
- Supervises `sensor-agent` and `recognition-runtime`.

`sensor-agent`:

- Owns sensor SDKs.
- Exposes stable capture/control API.
- Handles preview stream, capture sessions, LED, beep, NFIQ2, PAD capability,
  WSQ/ISO export when supported by hardware SDK.

`recognition-runtime`:

- Owns preprocessing, enhancement, PAD model, verify model, identify model,
  embedding extraction, local index, and result generation.

## Package Boundaries

`fingerprint-schemas`:

- Shared data contracts such as `FingerprintSample`, `QualityResult`,
  `PadResult`, `EmbeddingRecord`, `RecognitionResult`.

`sensor-protocol`:

- HTTP/gRPC/WebSocket contracts between edge-agent and sensor-agent.

`model-runtime-sdk`:

- Runtime abstraction for ONNX, TensorRT, PyTorch, subprocess workers, and
  containerized workers.

`deployment-protocol`:

- Desired state, actual state, activation event, benchmark report, rollback
  event.

## Driver Boundaries

Drivers are implementation packages, not business logic packages.

Each driver should provide:

- Capability discovery.
- Open/close lifecycle.
- Capture session.
- Optional preview stream.
- Optional NFIQ2.
- Optional PAD/spoof.
- Optional duplicate/geometry check.
- Optional WSQ/ISO export.

The rest of the system must depend on `sensor-protocol`, not directly on a
driver package.
