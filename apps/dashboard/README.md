# Dashboard App

Central web UI for online managed mode.

The complete screen and contract design is in:

```text
docs/11-ui-design.md
```

## Scope

The dashboard manages and visualizes:

```text
fleet health
site orchestrators
Jetson device detail
sensor runtime readiness
model/index/runtime versions
deployments and rollbacks
recognition events
audit events
diagnostics
```

The dashboard is not in the low-latency fingerprint request path. Fingerprint
capture and matching still run on Jetson or a site orchestrator.

## Recommended Stack

```text
frontend:
  React
  TypeScript
  TanStack Query
  table/chart libraries selected during implementation

backend:
  server-api, preferably FastAPI for the first production slice

streaming:
  WebSocket or SSE for heartbeat, logs, deployment progress, and recognition events
```

## Initial Routes

```text
/overview
/fleet
/sites
/devices/:device_id
/deployments
/models
/sensor-runtimes
/subjects
/recognition-events
/audit
/diagnostics
/settings
```

## MVP Milestone

Read-only dashboard:

```text
ingest edge-status JSON
show overview
show fleet table
show device detail
show sensor/model/runtime readiness
```

No remote mutation actions should be added until command audit and idempotency
contracts are implemented.

## Current Implementation

This directory contains a static read-only MVP:

```text
index.html
styles.css
app.js
fixtures/edge-status.sample.json
```

Run on the server/control-plane host:

```bash
cd /home/linhdang/workspace2/fingerprint-edge-platform
JETSON_HOST=binhan1@100.119.114.90 ./scripts/server_pull_jetson_status.sh
HOST=0.0.0.0 PORT=5173 ./scripts/run_server_dashboard.sh
```

Then open:

```text
http://127.0.0.1:5173
```

The app auto-loads `fixtures/edge-status.live.json` when the server has pulled
a live Jetson heartbeat. It also includes an embedded sample heartbeat and can
manually import a real `edge-status` JSON file exported from a Jetson.

Running this static dashboard on a Jetson is only a local asset smoke test. In
online managed mode, the dashboard belongs on the server/control plane.
