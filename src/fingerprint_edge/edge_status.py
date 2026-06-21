import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from .edge_store import EdgeStore
from .model_artifact import list_artifacts, validate_artifact
from .sensor_probe import probe_sensor
from .trt_benchmark import benchmark_artifact_engines


def collect_edge_status(
    device_id=None,
    mode="online_managed",
    state_dir=None,
    artifact_dir=None,
    manifest_name="model_manifest.json",
    flare_root=None,
    flare_python=None,
    trtexec="/usr/src/tensorrt/bin/trtexec",
    benchmark_artifacts=False,
    sensor=True,
):
    started = time.time()
    payload = {
        "schema_version": 1,
        "device_id": device_id or socket.gethostname(),
        "mode": mode,
        "collected_at": started,
        "host": collect_host_status(),
        "paths": {
            "state_dir": str(Path(state_dir).expanduser()) if state_dir else None,
            "artifact_dir": str(Path(artifact_dir).expanduser()) if artifact_dir else None,
            "flare_root": str(Path(flare_root).expanduser()) if flare_root else None,
        },
    }

    if state_dir:
        payload["edge_store"] = collect_store_status(state_dir)
    if artifact_dir:
        payload["model_artifacts"] = collect_artifact_status(
            artifact_dir,
            manifest_name,
            trtexec,
            benchmark_artifacts,
        )
    if flare_root:
        payload["flare_runtime"] = collect_flare_status(flare_root, flare_python)
    if sensor:
        payload["sensor"] = probe_sensor()

    payload["health"] = summarize_health(payload)
    payload["elapsed_seconds"] = time.time() - started
    return payload


def collect_host_status():
    uname = platform.uname()
    return {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "system": uname.system,
        "release": uname.release,
        "machine": uname.machine,
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "uptime_seconds": read_uptime_seconds(),
        "disk": collect_disk_status(),
        "memory": collect_memory_status(),
        "nvidia": collect_nvidia_status(),
    }


def collect_store_status(state_dir):
    state_dir = Path(state_dir).expanduser().resolve()
    result = {
        "state_dir": str(state_dir),
        "db_path": str(state_dir / "edge_store.sqlite3"),
        "exists": state_dir.exists(),
        "enrollment_count": 0,
        "subjects": 0,
        "fingers": 0,
        "latest_created_at": None,
        "ok": False,
        "error": None,
    }
    try:
        if not state_dir.exists():
            result["error"] = "state_dir does not exist"
            return result
        if not (state_dir / "edge_store.sqlite3").is_file():
            result["error"] = "edge_store.sqlite3 does not exist"
            return result
        store = EdgeStore(state_dir)
        enrollments = store.list_enrollments()
        subject_ids = set()
        subject_fingers = set()
        latest = None
        for enrollment in enrollments:
            subject_ids.add(enrollment.subject_id)
            subject_fingers.add((enrollment.subject_id, enrollment.finger_id))
            latest = max(latest or enrollment.created_at, enrollment.created_at)
        result.update(
            {
                "exists": state_dir.exists(),
                "enrollment_count": len(enrollments),
                "subjects": len(subject_ids),
                "fingers": len(subject_fingers),
                "latest_created_at": latest,
                "ok": True,
            }
        )
    except Exception as exc:
        result["error"] = "{}: {}".format(type(exc).__name__, exc)
    return result


def collect_artifact_status(artifact_dir, manifest_name, trtexec, benchmark_artifacts):
    artifact_dir = Path(artifact_dir).expanduser().resolve()
    result = {
        "artifact_dir": str(artifact_dir),
        "manifest": str(artifact_dir / manifest_name),
        "exists": artifact_dir.exists(),
        "ok": False,
        "list": None,
        "validation": None,
        "benchmark": None,
        "error": None,
    }
    try:
        result["list"] = list_artifacts(artifact_dir, manifest_name)
        result["validation"] = validate_artifact(artifact_dir, manifest_name)
        result["ok"] = bool(result["validation"].get("ok"))
        if benchmark_artifacts:
            result["benchmark"] = benchmark_artifact_engines(
                artifact_dir=artifact_dir,
                manifest_name=manifest_name,
                trtexec=trtexec,
                duration_seconds=1,
                warm_up_ms=100,
                iterations=3,
                timeout_seconds=180,
            )
            result["ok"] = result["ok"] and bool(result["benchmark"].get("ok"))
    except Exception as exc:
        result["error"] = "{}: {}".format(type(exc).__name__, exc)
    return result


def collect_flare_status(flare_root, flare_python=None):
    flare_root = Path(flare_root).expanduser().resolve()
    required = [
        "extract_VotingPose.py",
        "extract_FDD.py",
        "model_weights/VotingPose.pth",
        "model_weights/desc_model.pth.tar",
        "model_weights/desc_configs.yaml",
    ]
    files = []
    ok = flare_root.is_dir()
    for relative in required:
        path = flare_root / relative
        exists = path.is_file()
        ok = ok and exists
        files.append({"relative_path": relative, "exists": exists})

    python_status = None
    if flare_python:
        python_status = probe_python_runtime(flare_python)

    return {
        "flare_root": str(flare_root),
        "exists": flare_root.is_dir(),
        "ok": ok,
        "required_files": files,
        "python": python_status,
    }


def probe_python_runtime(python_executable):
    python_executable = str(Path(python_executable).expanduser())
    command = [
        python_executable,
        "-c",
        (
            "import json, sys\n"
            "payload={'python': sys.version.split()[0], 'executable': sys.executable}\n"
            "try:\n"
            " import torch\n"
            " payload['torch']=torch.__version__\n"
            " payload['cuda_available']=bool(torch.cuda.is_available())\n"
            " payload['cuda_version']=getattr(torch.version, 'cuda', None)\n"
            " payload['cudnn_version']=torch.backends.cudnn.version()\n"
            "except Exception as exc:\n"
            " payload['torch_error']='{}: {}'.format(type(exc).__name__, exc)\n"
            "print(json.dumps(payload, sort_keys=True))\n"
        ),
    ]
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=30,
            check=False,
        )
        payload = {}
        if completed.stdout.strip():
            payload = json.loads(completed.stdout.strip().splitlines()[-1])
        payload.update(
            {
                "command": command,
                "returncode": completed.returncode,
                "stderr_tail": completed.stderr[-2000:],
                "ok": completed.returncode == 0 and not payload.get("torch_error"),
            }
        )
        return payload
    except Exception as exc:
        return {
            "command": command,
            "ok": False,
            "error": "{}: {}".format(type(exc).__name__, exc),
        }


def summarize_health(payload):
    checks = []
    edge_store = payload.get("edge_store")
    if edge_store is not None:
        checks.append({"name": "edge_store", "ok": bool(edge_store.get("ok"))})

    artifacts = payload.get("model_artifacts")
    if artifacts is not None:
        checks.append({"name": "model_artifacts", "ok": bool(artifacts.get("ok"))})

    flare = payload.get("flare_runtime")
    if flare is not None:
        flare_python = flare.get("python") or {}
        checks.append({"name": "flare_files", "ok": bool(flare.get("ok"))})
        if flare.get("python") is not None:
            checks.append({"name": "flare_python", "ok": bool(flare_python.get("ok"))})

    sensor = payload.get("sensor")
    if sensor is not None:
        checks.append({"name": "sensor_capture_ready", "ok": bool(sensor.get("ready_for_capture"))})

    failed = [check["name"] for check in checks if not check["ok"]]
    if not failed:
        status = "healthy"
    elif failed == ["sensor_capture_ready"]:
        status = "degraded"
    else:
        status = "unhealthy"
    return {
        "status": status,
        "checks": checks,
        "failed_checks": failed,
    }


def collect_disk_status():
    paths = [Path("/"), Path.home()]
    seen = set()
    result = []
    for path in paths:
        raw = str(path)
        if raw in seen:
            continue
        seen.add(raw)
        try:
            usage = shutil.disk_usage(str(path))
            result.append(
                {
                    "path": raw,
                    "total": usage.total,
                    "used": usage.used,
                    "free": usage.free,
                }
            )
        except Exception as exc:
            result.append({"path": raw, "error": "{}: {}".format(type(exc).__name__, exc)})
    return result


def collect_memory_status():
    path = Path("/proc/meminfo")
    if not path.is_file():
        return None
    values = {}
    for line in path.read_text().splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        parts = raw.strip().split()
        if not parts:
            continue
        try:
            values[key] = int(parts[0]) * 1024
        except ValueError:
            pass
    return {
        "mem_total": values.get("MemTotal"),
        "mem_available": values.get("MemAvailable"),
        "swap_total": values.get("SwapTotal"),
        "swap_free": values.get("SwapFree"),
    }


def collect_nvidia_status():
    tegra = Path("/etc/nv_tegra_release")
    status = {
        "nv_tegra_release": tegra.read_text().strip() if tegra.is_file() else None,
        "cuda_version": read_text_file("/usr/local/cuda/version.txt"),
        "trtexec": shutil.which("trtexec") or ("/usr/src/tensorrt/bin/trtexec" if Path("/usr/src/tensorrt/bin/trtexec").is_file() else None),
    }
    return status


def read_uptime_seconds():
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except Exception:
        return None


def read_text_file(path):
    path = Path(path)
    if not path.is_file():
        return None
    return path.read_text().strip()
