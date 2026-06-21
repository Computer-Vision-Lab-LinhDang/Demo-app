# Apps

Runnable applications live here.

Planned apps:

- `server-api`: central control plane API.
- `dashboard`: operator/admin web dashboard. See `apps/dashboard/README.md`.
- `orchestrator`: site-level orchestrator for LAN Jetson fleet.
- `edge-agent`: Jetson lifecycle, sync, deployment, and telemetry agent.
- `sensor-agent`: isolated process owning sensor SDKs and hardware state.
- `recognition-runtime`: local fingerprint pipeline runtime.
- `offline-ui`: local PyQt5 operator UI for Jetson offline mode. See
  `apps/offline-ui/README.md`.

No production app implementation is added in the architecture phase. UI screen,
state, and API contracts are defined in `docs/11-ui-design.md`.
