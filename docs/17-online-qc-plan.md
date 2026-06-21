# Online Mode QC Plan

## Local Contract QC

Run from repository root:

```bash
PYTHONPATH=src python3 -m fingerprint_edge.cli online-qc
PYTHONPATH=src python3 -m unittest discover -s tests
```

Required checks:

- IBScan x64 and arm64 driver packages are registered.
- Active FLARE TensorRT matching model exists.
- Compute nodes support the active model.
- Compute nodes use full-gallery replication for the initial target.
- Scheduler picks direct LAN route when sensor and compute share LAN.
- Scheduler falls back to relay only when direct route is unavailable.
- Estimated online identify route is within 5s.
- DVC remote points to MinIO.
- Deployment plan has rollback and model smoke tests.
- MQTT topic templates are deterministic.

## Server Compose QC

Run:

```bash
cd infra/online
cp .env.example .env
docker compose --env-file .env up -d --build
docker compose --env-file .env ps
docker compose --env-file .env logs server --tail=80
```

Pass criteria:

- `postgres`, `mqtt`, and `minio` are running.
- `createbuckets` exits successfully.
- `server` prints `online-qc` JSON with `"ok": true`.
- MinIO contains the `fingerprint-dvc` bucket.

## Node Registration QC

For each node:

- Node publishes registration.
- Node publishes heartbeat at configured interval.
- Server records OS as Ubuntu and architecture as either `x86_64` or `aarch64`.
- Sensor node reports IBScan driver ID.
- Compute node reports active matching model and PAD model.
- Server can build deploy plan for the node.

## Sensor QC

For a sensor node:

- Driver package is pulled by ID.
- USB device is visible.
- `fingerprint-edge sensor-probe` passes.
- Preview starts and stops from server command.
- WebRTC preview frame rate is stable enough for operator use.
- Capture returns raw image and quality metadata.

## Identification Performance QC

Target:

- Online identify: under 5s.
- Offline identify: continue optimizing toward under 3s.
- Enrollment capture path: under 10s.

Measure:

- Preview start latency.
- Capture latency.
- Transfer latency from sensor node to compute node.
- Quality/enhance/alignment latency.
- Model inference latency.
- Gallery matching latency.
- Result publish latency.

Fail conditions:

- UI blocks while model runs.
- Preview stops after first frame.
- Sensor capture blocks MQTT heartbeat.
- Scheduler sends LAN-routable jobs through server relay.
- Compute node uses a model different from server active model without an override.

## Data QC

Enrollment must keep raw sample as source of truth:

- Raw sample exists in DVC/MinIO.
- Embedding/template records include model ID and preprocess profile.
- Finger and subject IDs are editable in DB.
- Deletes create auditable tombstones before object cleanup.
- Gallery shard version changes after enrollment/template rebuild.

## Deployment QC

Every deploy must report:

- Docker image digest.
- Driver IDs.
- Model IDs.
- DVC paths.
- Smoke test results.
- Rollback result if a smoke test fails.
