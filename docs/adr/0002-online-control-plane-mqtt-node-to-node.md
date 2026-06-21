# ADR 0002: Online Control Plane Uses MQTT And Node-To-Node Data Routes

## Status

Accepted for the next implementation phase.

## Context

Online mode needs to manage Jetson and Ubuntu PC nodes, show live sensor state,
trigger enroll/identify/verify/PAD jobs, deploy model and driver packages, and
keep offline Jetson operation as the priority fallback.

The 4070 server has a GPU, but it should not be the default fingerprint compute
target. It should manage, schedule, audit, and store data/model artifacts.

Sensor preview and fingerprint images are too large and latency-sensitive to
route through MQTT as regular messages.

## Decision

Use MQTT as the control plane for:

- registration
- heartbeat
- capabilities
- deploy commands
- job requests/state/results
- preview session control and metadata

Use node-to-node data routes for raw probe/enroll payloads and WebRTC preview
when the network allows it. Route priority is:

1. same node
2. same LAN
3. Tailscale direct
4. server relay fallback

Use DVC with MinIO as the server-owned artifact/data pool. For the first scale
target, compute nodes pull the full gallery shard.

## Consequences

Benefits:

- Keeps online matching off the 4070 server by default.
- Keeps LAN identification fast.
- Lets a PC sensor node send probes to a Jetson compute node.
- Keeps MQTT reliable and lightweight.
- Preserves offline mode because Jetson nodes still hold local runtime assets.

Costs:

- Requires node address discovery and route health checks.
- Requires a WebRTC signaling implementation later.
- Requires DVC/gallery sync logic and version audit.
- Requires security hardening for MQTT ACLs, MinIO credentials, and node auth.
