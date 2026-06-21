const SAMPLE_STATUS = {
  schema_version: 1,
  collected_at: 1781424052.7143223,
  device_id: "binhan1-desktop",
  mode: "online_managed",
  elapsed_seconds: 5.38,
  health: {
    status: "healthy",
    failed_checks: [],
    checks: [
      { name: "edge_store", ok: true },
      { name: "model_artifacts", ok: true },
      { name: "flare_files", ok: true },
      { name: "flare_python", ok: true },
      { name: "sensor_capture_ready", ok: true },
    ],
  },
  host: {
    hostname: "binhan1-desktop",
    system: "Linux",
    release: "4.9.253-tegra",
    machine: "aarch64",
    python: "3.8.0",
    platform: "Linux-4.9.253-tegra-aarch64-with-glibc2.27",
    memory: {
      mem_total: 4156661760,
      mem_available: 3302289408,
      swap_total: 2078326784,
      swap_free: 1218564096,
    },
    disk: [
      {
        path: "/",
        total: 62712213504,
        used: 25837588480,
        free: 34166960128,
      },
    ],
    nvidia: {
      nv_tegra_release:
        "# R32 (release), REVISION: 7.1, BOARD: t210ref, EABI: aarch64",
      cuda_version: "CUDA Version 10.2.300",
      trtexec: "/usr/src/tensorrt/bin/trtexec",
    },
  },
  edge_store: {
    ok: true,
    state_dir: "/home/binhan1/fingerprint-edge-state-acceptance",
    db_path: "/home/binhan1/fingerprint-edge-state-acceptance/edge_store.sqlite3",
    enrollment_count: 1,
    subjects: 1,
    fingers: 1,
  },
  model_artifacts: {
    ok: true,
    artifact_dir: "/home/binhan1/fingerprint-edge-artifacts/flare-onnx-v0",
    validation: { ok: true, checked: 7 },
    list: {
      runtime: "onnx+tensorrt",
      artifact_count: 7,
      kind_counts: {
        metadata: 1,
        onnx: 2,
        onnx_dynamic_int8: 2,
        tensorrt_engine: 2,
      },
      artifacts: [
        {
          kind: "tensorrt_engine",
          relative_path: "engines/flare_fdd_embedding.fp16.engine",
          bytes: 221690164,
          sha256: "e91a3e56b319a25fb9b619d21096da4feb3370f30803e68c4241154e1ad4cd57",
        },
        {
          kind: "tensorrt_engine",
          relative_path: "engines/flare_votingpose_head.fp16.engine",
          bytes: 71998649,
          sha256: "f1c40ac71555ba0a081ff0f886372137d5382b2286cb37dc10dd84999b2d54db",
        },
        {
          kind: "onnx",
          relative_path: "flare_fdd_embedding.onnx",
          bytes: 172710652,
          sha256: "3abd1020916ce5a3902258f456f6f6fa715691e49710670047b47e6f43a19d80",
        },
      ],
    },
  },
  flare_runtime: {
    ok: true,
    flare_root: "/home/binhan1/infer_FLARE",
    python: {
      ok: true,
      python: "3.6.9",
      torch: "1.10.0",
      cuda_available: true,
      cuda_version: "10.2",
      cudnn_version: 8201,
    },
  },
  sensor: {
    ready_for_capture: true,
    blockers: [],
    next_action: "Sensor runtime appears capture-ready. Run the IBScan capture command.",
    devices: [
      {
        name: "IBScan FIVE-0",
        vendor_id: "113f",
        product_id: "1500",
        present: true,
        matches: ["bus 001 device 007: id 113f:1500"],
      },
    ],
    libraries: {
      "libIBScanUltimate.so": {
        present: true,
        loadable: true,
        path: "/opt/IBScanUltimate/lib/libIBScanUltimate.so",
      },
      "libIBScanNFIQ2.so": {
        present: true,
        loadable: true,
        path: "/opt/IBScanUltimate/lib/libIBScanNFIQ2.so",
      },
    },
    udev_rules: {
      installed: true,
      covered_devices: ["0483:5720", "113f:1500"],
    },
    usb_diagnostics: {
      has_enumeration_errors: false,
      recent_usb_errors: [],
    },
  },
};

const state = {
  status: SAMPLE_STATUS,
  view: "overview",
};

const LIVE_STATUS_URL = "./fixtures/edge-status.live.json";

const viewMeta = {
  overview: {
    title: "Overview",
    subtitle: "Fleet health, runtime readiness, and recent activity.",
  },
  fleet: {
    title: "Fleet",
    subtitle: "Managed Jetsons and their current readiness state.",
  },
  device: {
    title: "Device",
    subtitle: "Detailed heartbeat, sensor, runtime, and artifact state.",
  },
  deployments: {
    title: "Deployments",
    subtitle: "Read-only deployment posture before command APIs are enabled.",
  },
  events: {
    title: "Events",
    subtitle: "Recent recognition, deployment, and diagnostics events.",
  },
};

function $(id) {
  return document.getElementById(id);
}

function text(value, fallback = "-") {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }
  return String(value);
}

function yesNo(value) {
  return value ? "ready" : "not ready";
}

function bytes(value) {
  if (!Number.isFinite(Number(value))) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = Number(value);
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
}

function timeAgo(epochSeconds) {
  if (!epochSeconds) return "-";
  const date = new Date(epochSeconds * 1000);
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString();
}

function healthClass(status) {
  if (status === "healthy" || status === true) return "ok";
  if (status === "degraded" || status === "warning") return "warn";
  if (status === "unhealthy" || status === false) return "error";
  return "neutral";
}

function badge(label, cls) {
  return `<span class="badge ${cls}">${label}</span>`;
}

function render() {
  renderNavigation();
  renderBanner();
  renderOverview();
  renderFleet();
  renderDevice();
  renderDeployments();
  renderEvents();
}

function renderNavigation() {
  document.querySelectorAll(".nav-item").forEach((button) => {
    const active = button.dataset.view === state.view;
    button.classList.toggle("active", active);
  });

  document.querySelectorAll(".view").forEach((view) => {
    view.classList.toggle("active", view.id === state.view);
  });

  const meta = viewMeta[state.view] || viewMeta.overview;
  $("page-title").textContent = meta.title;
  $("page-subtitle").textContent = meta.subtitle;
}

function renderBanner() {
  const status = state.status;
  const failed = status.health?.failed_checks || [];
  const health = status.health?.status || "unknown";
  const sensorReady = Boolean(status.sensor?.ready_for_capture);
  $("status-banner").innerHTML = `
    <div>
      <strong>${text(status.device_id)}</strong>
      <span class="metric-note"> ${text(status.mode)} | ${text(status.host?.hostname)}</span>
    </div>
    <div>
      ${badge(health, healthClass(health))}
      ${badge(sensorReady ? "sensor ready" : "sensor blocked", sensorReady ? "ok" : "warn")}
      ${badge(`${failed.length} failed checks`, failed.length ? "warn" : "ok")}
    </div>
  `;
}

function renderOverview() {
  const status = state.status;
  const health = status.health?.status || "unknown";
  const failed = status.health?.failed_checks || [];
  const artifacts = status.model_artifacts;
  const artifactList = artifacts?.list;
  const flarePython = status.flare_runtime?.python;
  const sensorReady = Boolean(status.sensor?.ready_for_capture);

  $("metric-health").textContent = health;
  $("metric-failed").textContent = failed.length ? failed.join(", ") : "all checks passing";
  $("metric-sensor").textContent = sensorReady ? "ready" : "blocked";
  $("metric-sensor-note").textContent = status.sensor?.next_action || "-";
  $("metric-artifacts").textContent = artifacts?.ok ? "valid" : "invalid";
  $("metric-artifacts-note").textContent = `${artifactList?.artifact_count || 0} artifacts`;
  $("metric-runtime").textContent = flarePython?.cuda_available ? "CUDA ready" : "runtime check";
  $("metric-runtime-note").textContent = `torch ${text(flarePython?.torch)} | CUDA ${text(
    flarePython?.cuda_version,
  )}`;

  const checks = status.health?.checks || [];
  $("health-checks").innerHTML = checks
    .map(
      (check) => `
        <div class="check-row">
          <strong>${check.name}</strong>
          <span>${check.ok ? "Passed" : "Failed"}</span>
          ${badge(check.ok ? "ok" : "failed", check.ok ? "ok" : "error")}
        </div>
      `,
    )
    .join("");

  const mem = status.host?.memory || {};
  const disk = status.host?.disk?.[0] || {};
  $("host-resources").innerHTML = [
    ["Machine", `${text(status.host?.machine)} | ${text(status.host?.release)}`],
    ["Memory available", `${bytes(mem.mem_available)} / ${bytes(mem.mem_total)}`],
    ["Swap free", `${bytes(mem.swap_free)} / ${bytes(mem.swap_total)}`],
    ["Disk free", `${bytes(disk.free)} / ${bytes(disk.total)} (${text(disk.path)})`],
    ["CUDA", text(status.host?.nvidia?.cuda_version)],
    ["TensorRT", text(status.host?.nvidia?.trtexec)],
  ]
    .map(
      ([key, value]) => `
        <div class="resource-row">
          <strong>${key}</strong>
          <span>${value}</span>
        </div>
      `,
    )
    .join("");

  const pipelineRows = [
    ["Sensor capture", sensorReady, status.sensor?.next_action],
    ["Model artifacts", Boolean(artifacts?.ok), `${artifactList?.runtime || "-"} manifest`],
    ["FLARE runtime", Boolean(status.flare_runtime?.ok), status.flare_runtime?.flare_root],
    ["Local enrollment DB", Boolean(status.edge_store?.ok), `${status.edge_store?.enrollment_count || 0} enrollments`],
    ["Sync/outbox", true, "not implemented in read-only MVP"],
  ];

  $("pipeline-readiness").innerHTML = pipelineRows
    .map(
      ([name, ok, note]) => `
        <div class="timeline-row">
          <strong>${name}</strong>
          <span>${text(note)}</span>
          ${badge(ok ? "ready" : "blocked", ok ? "ok" : "warn")}
        </div>
      `,
    )
    .join("");
}

function renderFleet() {
  const status = state.status;
  const health = status.health?.status || "unknown";
  const row = `
    <tr>
      <td>${badge(health, healthClass(health))}</td>
      <td>
        <strong>${text(status.device_id)}</strong><br />
        <span class="metric-note">${text(status.host?.hostname)}</span>
      </td>
      <td>${text(status.mode)}</td>
      <td>${badge(yesNo(status.sensor?.ready_for_capture), status.sensor?.ready_for_capture ? "ok" : "warn")}</td>
      <td>
        ${text(status.flare_runtime?.python?.torch)}<br />
        <span class="metric-note">CUDA ${text(status.flare_runtime?.python?.cuda_version)}</span>
      </td>
      <td>${text(status.edge_store?.enrollment_count, "0")}</td>
      <td>${timeAgo(status.collected_at)}</td>
    </tr>
  `;
  $("fleet-table").innerHTML = row;
}

function renderDevice() {
  const status = state.status;
  const deviceRows = [
    ["Device ID", status.device_id],
    ["Mode", status.mode],
    ["Health", status.health?.status],
    ["Hostname", status.host?.hostname],
    ["Platform", status.host?.platform],
    ["Python", status.host?.python],
    ["JetPack", status.host?.nvidia?.nv_tegra_release],
    ["State dir", status.edge_store?.state_dir],
    ["Artifact dir", status.model_artifacts?.artifact_dir],
    ["Heartbeat", timeAgo(status.collected_at)],
  ];
  $("device-detail").innerHTML = toDefinitionList(deviceRows);

  const sensor = status.sensor || {};
  const ultimate = sensor.libraries?.["libIBScanUltimate.so"] || {};
  const nfiq = sensor.libraries?.["libIBScanNFIQ2.so"] || {};
  const presentDevice = (sensor.devices || []).find((device) => device.present);
  const sensorRows = [
    ["Ready", yesNo(sensor.ready_for_capture)],
    ["Device", presentDevice ? `${presentDevice.name} ${presentDevice.vendor_id}:${presentDevice.product_id}` : "-"],
    ["IBScan lib", `${ultimate.loadable ? "loadable" : "blocked"} | ${text(ultimate.path)}`],
    ["NFIQ2 lib", `${nfiq.loadable ? "loadable" : "blocked"} | ${text(nfiq.path)}`],
    ["Udev rules", sensor.udev_rules?.installed ? "installed" : "missing"],
    ["USB errors", sensor.usb_diagnostics?.has_enumeration_errors ? "present" : "none recent"],
    ["Next action", sensor.next_action],
  ];
  $("sensor-detail").innerHTML = toDefinitionList(sensorRows);

  const artifacts = status.model_artifacts?.list?.artifacts || [];
  $("artifact-table").innerHTML = artifacts
    .map(
      (artifact) => `
        <tr>
          <td>${text(artifact.kind)}</td>
          <td class="mono">${text(artifact.relative_path)}</td>
          <td>${bytes(artifact.bytes)}</td>
          <td class="mono truncate" title="${text(artifact.sha256)}">${text(artifact.sha256)}</td>
        </tr>
      `,
    )
    .join("");
}

function renderDeployments() {
  const status = state.status;
  const runtime = status.model_artifacts?.list?.runtime || "-";
  const counts = status.model_artifacts?.list?.kind_counts || {};
  $("active-model-set").textContent = `${runtime}; engines=${counts.tensorrt_engine || 0}; onnx=${
    counts.onnx || 0
  }`;
  $("active-sensor-runtime").textContent = status.sensor?.libraries?.["libIBScanUltimate.so"]?.path || "-";
}

function renderEvents() {
  const events = [
    {
      type: "heartbeat",
      message: `${state.status.device_id} reported ${state.status.health?.status}`,
      time: timeAgo(state.status.collected_at),
      status: state.status.health?.status === "healthy" ? "ok" : "warn",
    },
    {
      type: "sensor",
      message: state.status.sensor?.ready_for_capture
        ? "Sensor runtime is capture-ready"
        : "Sensor runtime needs attention",
      time: timeAgo(state.status.collected_at),
      status: state.status.sensor?.ready_for_capture ? "ok" : "warn",
    },
    {
      type: "model",
      message: `${state.status.model_artifacts?.validation?.checked || 0} artifacts validated`,
      time: timeAgo(state.status.collected_at),
      status: state.status.model_artifacts?.ok ? "ok" : "error",
    },
  ];

  $("events-list").innerHTML = events
    .map(
      (event) => `
        <div class="event-row">
          <strong>${event.type}</strong>
          <span>${event.message}</span>
          <span>${badge(event.status, event.status)}</span>
        </div>
      `,
    )
    .join("");
}

function toDefinitionList(rows) {
  return rows
    .map(
      ([key, value]) => `
        <dt>${key}</dt>
        <dd>${text(value)}</dd>
      `,
    )
    .join("");
}

function setView(view) {
  state.view = view;
  renderNavigation();
}

function bindEvents() {
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.view));
  });

  $("use-sample").addEventListener("click", () => {
    state.status = SAMPLE_STATUS;
    render();
  });

  $("status-file").addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const textValue = await file.text();
      state.status = JSON.parse(textValue);
      render();
    } catch (error) {
      window.alert(`Could not read status JSON: ${error.message}`);
    } finally {
      event.target.value = "";
    }
  });
}

async function loadLiveStatus() {
  try {
    const response = await fetch(`${LIVE_STATUS_URL}?ts=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) return;
    state.status = await response.json();
  } catch (error) {
    // Static MVP fallback: use embedded sample when the server has not pulled a live heartbeat yet.
  }
}

async function init() {
  bindEvents();
  await loadLiveStatus();
  render();
}

init();
