# Online Orchestrator, MQTT, DVC, And WebRTC

## Target Decision

Online mode is hosted on the 4070 server as the control plane, dashboard, registry, and orchestrator. The 4070 server should not be the default compute node for fingerprint matching. Compute stays on registered edge nodes unless an explicit future policy allows server GPU fallback.

The system supports node-to-node data transfer. The server schedules and audits the job; the selected sensor node sends the captured probe directly to the selected compute node when LAN or Tailscale can route it.

## Nodes

### Server Node

Responsibilities:

- Admin dashboard and API.
- Node, sensor, driver, model, gallery, and job registry.
- MQTT broker ownership.
- DVC metadata management with MinIO object storage.
- Deployment plan generation.
- Audit logs and QC result collection.
- Live session control for preview, identify, verify, PAD, and enroll workflows.

### Sensor Node

Can be a Jetson or an Ubuntu PC with an IBScan sensor attached.

Responsibilities:

- Own the sensor driver process.
- Publish sensor status and preview metadata over MQTT.
- Serve live preview via WebRTC.
- Capture raw fingerprint image/signal.
- Send raw probe/enroll data directly to compute node when scheduled.

### Compute Node

Initially a Jetson-class node.

Responsibilities:

- Pull active model artifacts, TensorRT engines, preprocess configs, and full-gallery DVC shard.
- Run NFIQ2, enhancement, pose/alignment, PAD, verify, and 1:N identification.
- Return job state and result to the server.
- Keep a local offline-capable DB/cache where applicable.

### Offline UI Node

Usually the same Jetson as sensor/compute.

Responsibilities:

- Run the PyQt5 offline UI directly on the device.
- Continue operating if online mode is unavailable.
- Report sync/error status when the server is reachable again.

## Control Plane

MQTT carries small control messages only:

- node registration
- heartbeat
- capabilities
- deploy commands
- job state
- job result metadata
- preview start/stop commands
- preview metadata

MQTT does not carry raw fingerprint frames. Raw images and preview frames are routed via HTTP/WebRTC paths.

Core topics are defined in `src/fingerprint_edge/online_protocol.py`:

- `nodes/{node_id}/register`
- `nodes/{node_id}/heartbeat`
- `nodes/{node_id}/commands`
- `sensors/{node_id}/{sensor_id}/preview/control`
- `sensors/{node_id}/{sensor_id}/preview/meta`
- `jobs/{job_id}/request`
- `jobs/{job_id}/state`
- `jobs/{job_id}/result`
- `deploy/{node_id}/command`
- `deploy/{node_id}/state`

QoS policy:

- Heartbeat and preview metadata: QoS 0.
- Commands, deploy messages, job state, and job result: QoS 1.

## Data Plane

Data route priority:

1. Same node: sensor and compute are on one Jetson.
2. Same LAN: sensor node posts probe data to compute node directly.
3. Tailscale direct: fallback when LAN routing is unavailable.
4. Server relay: last resort.

The first scale target uses full-gallery replication on each compute node. This keeps 1:N identification local to the compute node and avoids server-side matching fanout.

## DVC And MinIO

The server owns the DVC remote and metadata policy. MinIO stores:

- raw enrollment samples
- enhanced samples
- calibration images
- model weights
- TensorRT engines
- gallery shards
- driver packages

Canonical layout:

- `data/raw/{subject_id}/{finger_id}/{sample_id}.pgm`
- `data/enhanced/{subject_id}/{finger_id}/{sample_id}.pgm`
- `models/{family}/{version}`
- `gallery/full/{version}`
- `data/calibration`

Compute nodes pull:

- active matching model
- active PAD model
- active preprocess/enhance model
- full-gallery shard
- driver package if the node also owns a sensor

## Online Usecases

### Live Preview

1. Admin selects a registered sensor from the dashboard.
2. Server sends preview start command over MQTT.
3. Sensor node starts WebRTC session and publishes session metadata.
4. Dashboard renders live fingerprint stream.
5. Server can stop the session or mark it stale on heartbeat timeout.

### Online Enrollment

1. Admin selects sensor, subject ID, finger, and number of captures.
2. Dashboard shows live preview.
3. Sensor node captures raw sample.
4. Raw sample is saved to MinIO/DVC under the server-owned data pool.
5. Server schedules post-capture extraction on an eligible compute node.
6. Compute node generates model-versioned embedding/template.
7. Server updates enrollment DB and gallery shard version.
8. Compute nodes pull the updated full-gallery shard.

Enrollment budget remains 10s for capture plus local validation. Gallery rebuild/sync may be asynchronous if the shard is large.

### Online Identification

1. Admin selects `Identification`.
2. Dashboard shows live preview from the chosen sensor.
3. Sensor node captures one probe.
4. Server schedules the job to a compute node with active matching model and full gallery.
5. Sensor node transfers the raw probe directly to compute node when possible.
6. Compute node runs quality, optional enhancement, alignment, extraction, and 1:N matching.
7. Server receives top-k result and latency metrics.

Budget: up to 5s online latency for initial target.

### Online Verification

1. Admin selects claimed subject/finger and sensor.
2. Server schedules the job to a compute node with matching model and relevant gallery.
3. Compute node compares probe against selected templates.
4. Server returns match score, decision, and quality metrics.

### Online PAD

1. Sensor node captures or streams the selected frame.
2. Server schedules PAD model to an eligible compute node.
3. Compute node returns live/spoof decision and confidence.

## Deployment Flow

1. Node registers with OS, arch, roles, network addresses, sensors, compute capability, and current agent version.
2. Server resolves required driver package by `sensor_type`, `os`, and `arch`.
3. Server resolves active model versions.
4. Server builds a deploy plan with Docker image, DVC paths, driver IDs, env keys, and smoke tests.
5. Node pulls image/packages/artifacts.
6. Node runs smoke tests:
   - agent health
   - driver probe
   - model load
   - identify smoke
7. Server records deploy result and rolls back on failure.

## First Implementation Boundary

Implemented now:

- Dependency-light online protocol dataclasses.
- In-memory registry for tests and future DB mapping.
- Scheduler with same-node/LAN/Tailscale/relay route policy.
- DVC/MinIO path planner.
- Deployment plan builder.
- Docker Compose scaffold for server-side services.
- CLI QC and sample plan.

Not implemented yet:

- Production FastAPI backend.
- Production WebRTC signaling/media bridge.
- Real MQTT agent loop.
- Postgres migrations.
- DVC push/pull execution from API.
