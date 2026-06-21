# Fingerprint Edge Platform

Architecture-first project for an end-to-end fingerprint recognition platform
running across a central server, site orchestrators, and Jetson edge devices.

The first milestone defines system boundaries and includes a small MVP runtime
for validating raw registration and FLARE-based matching. The existing
`jetson-fingerverify-app` is treated as the reference prototype for sensor
integration, local enrollment, embedding extraction, and FAISS-based matching.

## Current Scope

- Define the target architecture.
- Define monorepo boundaries.
- Define edge fingerprint pipelines.
- Document how this platform should use the existing IBScan sensor driver.
- Provide an MVP CLI for raw sample registration and FLARE/FDD matching.
- Provide Jetson acceptance checks for artifact validation, TensorRT engine
  benchmark, raw registration, FLARE matching, and sensor readiness.
- Provide a full Jetson acceptance script that includes UI smoke checks.
- Define web dashboard and offline PyQt5 operator UI design.
- Define online-mode server/orchestrator foundation with MQTT control plane,
  DVC/MinIO artifact storage, node-to-node job routing, and QC checks.
- Keep raw fingerprint samples as the source of truth.
- Treat embeddings, model indexes, TensorRT engines, and preprocessing outputs
  as model-versioned artifacts.

## Document Map

- [System Architecture](docs/00-system-architecture.md)
- [Monorepo Boundaries](docs/01-monorepo-boundaries.md)
- [Fingerprint Pipelines](docs/02-fingerprint-pipelines.md)
- [IBScan Sensor Driver Usage](docs/03-ibscan-sensor-driver.md)
- [Data Model Draft](docs/04-data-model-draft.md)
- [Current System Analysis](docs/05-current-system-analysis.md)
- [Online And Offline Modes](docs/06-online-offline-modes.md)
- [MVP Runtime And FLARE Matching](docs/07-mvp-runtime-and-flare.md)
- [Jetson Deploy Report](docs/08-jetson-deploy-report.md)
- [Model Export And Quantization](docs/09-model-export-quantization.md)
- [Edge Status Heartbeat](docs/10-edge-status-heartbeat.md)
- [UI Design](docs/11-ui-design.md)
- [UI Implementation Report](docs/12-ui-implementation-report.md)
- [Completion Audit](docs/13-completion-audit.md)
- [Usage Guide](docs/14-usage-guide.md)
- [UI/UX Redesign: Capture And Enrollment](docs/15-uiux-redesign-capture-enrollment.md)
- [Online Orchestrator, MQTT, DVC, And WebRTC](docs/16-online-orchestrator-mqtt-dvc-webrtc.md)
- [Online Mode QC Plan](docs/17-online-qc-plan.md)
- [Architecture Decisions](docs/adr/0001-raw-sample-source-of-truth.md), [Online Control Plane ADR](docs/adr/0002-online-control-plane-mqtt-node-to-node.md)

## Design Principles

1. Raw fingerprint image/signal is the durable source of truth.
2. Embeddings are always tied to `model_version` and `preprocess_version`.
3. Sensor SDK logic is isolated behind a stable sensor-agent interface.
4. Runtime setup happens outside the request path.
5. Edge devices can operate offline with local DB, local index, and deferred sync.
6. Deployment must support rollback for both model runtime and sensor runtime.
7. Online and offline modes share the same edge runtime, but expose different
   operator interfaces.

## Non-Goals For This Phase

- No database migration scripts yet.
- No production UI/dashboard code yet; the UI design contract is defined.
- No production model registry service yet; the online registry/scheduler are
  currently dependency-light contracts and QC scaffolding.
- No direct modification of `jetson-fingerverify-app`.
