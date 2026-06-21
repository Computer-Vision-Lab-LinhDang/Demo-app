# Online Mode Infrastructure

This folder is the server-side foundation for online mode.

## Shape

- `server`: API/dashboard/orchestrator container. The current image runs `online-qc`; the production server will mount the same protocol modules.
- `mqtt`: Mosquitto control-plane broker for node registration, heartbeat, commands, job state, preview metadata, and deployment state.
- `postgres`: durable metadata store for nodes, sensors, drivers, model versions, jobs, enrollments, and audit records.
- `minio`: S3-compatible storage for DVC objects, raw captures, enhanced images, model artifacts, TensorRT engines, gallery shards, and driver packages.
- `agent/docker-compose.node.yml`: per-node runtime contract for Jetson or PC sensor nodes.

The scaffold uses floating MinIO tags for easy local bootstrap. Pin image
digests before production rollout.

## Server Bootstrap

```bash
cd infra/online
cp .env.example .env
docker compose --env-file .env up -d --build
docker compose --env-file .env ps
```

Run local contract QC without Docker:

```bash
PYTHONPATH=src python3 -m fingerprint_edge.cli online-qc
PYTHONPATH=src python3 -m fingerprint_edge.cli online-sample-plan
```

## Node Bootstrap Contract

Each registered node receives:

- `NODE_ID`, `NODE_ROLES`, `SERVER_URL`, `MQTT_URL`.
- A sensor driver package ID such as `ibscan-ultimate-4.3.0-arm64` or `ibscan-ultimate-4.3.0-x64`.
- Active model IDs selected by the server.
- DVC paths for model artifacts and the full gallery shard.

For the first deployment target, every compute node pulls the full gallery. That avoids online fanout during identification and keeps the target path under the 5s online budget.

## Transport Policy

The scheduler ranks routes in this order:

1. Same node: sensor and compute on the same Jetson.
2. Same LAN: PC sensor or Jetson sensor streams probe data directly to a LAN compute Jetson.
3. Tailscale direct: used when LAN is unavailable.
4. Server relay: fallback only; online mode reports an error if even relay cannot route.

Preview should use WebRTC for live frames. MQTT only carries control messages and preview metadata, not image frames.
