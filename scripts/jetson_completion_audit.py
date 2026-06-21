#!/usr/bin/env python3
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen


ROOT_DIR = Path(__file__).resolve().parents[1]
HOME = Path.home()


def main():
    cfg = _config()
    started = time.time()
    checks = {}

    checks["compile"] = _compile(cfg)
    checks["mock_registration"] = _mock_registration(cfg)
    checks["dashboard_http"] = _dashboard_http(cfg)
    checks["offline_ui_client"] = _offline_ui_client(cfg)
    checks["edge_status"] = _edge_status(cfg)
    checks["sensor_probe"] = _sensor_probe(cfg)
    checks["sensor_preview_monitor"] = _sensor_preview_monitor(cfg)
    checks["sensor_capture"] = _sensor_capture(cfg)
    checks["sensor_existing_enrollment"] = _sensor_existing_enrollment(cfg)
    checks["model_artifacts"] = _model_artifacts(cfg)
    checks["flare_mock_match"] = _flare_mock_match(cfg, checks["mock_registration"])
    checks["sensor_existing_match"] = _sensor_existing_match(cfg, checks["sensor_existing_enrollment"])

    requirements = _requirements(checks, cfg)
    missing = [item["name"] for item in requirements if item["status"] in ("missing", "failed", "skipped")]
    failed = [item["name"] for item in requirements if item["status"] == "failed"]
    completion_ready = not missing
    payload = {
        "schema_version": 1,
        "generated_at": time.time(),
        "elapsed_seconds": time.time() - started,
        "host": _hostname(),
        "root_dir": str(ROOT_DIR),
        "config": cfg,
        "checks": checks,
        "requirements": requirements,
        "summary": {
            "completion_ready": completion_ready,
            "final_gate_passed": _real_sensor_registered_ok(checks)
            and _sensor_existing_match_ok(checks.get("sensor_existing_match", {}), cfg),
            "missing_or_unverified": missing,
            "failed": failed,
        },
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if not failed else 1


def _config():
    return {
        "python_bin": os.environ.get("PYTHON_BIN", "/usr/bin/python3.8"),
        "ui_python_bin": os.environ.get("UI_PYTHON_BIN", "python3"),
        "flare_python_bin": os.environ.get("FLARE_PYTHON_BIN", str(HOME / "fingerprint-edge-flare-venv/bin/python")),
        "state_dir": os.environ.get("AUDIT_STATE_DIR", str(HOME / "fingerprint-edge-state-completion-audit")),
        "sensor_state_dir": os.environ.get("AUDIT_SENSOR_STATE_DIR", str(HOME / "fingerprint-edge-state-completion-audit-sensor")),
        "sensor_match_state_dir": os.environ.get("AUDIT_SENSOR_MATCH_STATE_DIR", str(HOME / "fingerprint-edge-state-live-sensor-flare")),
        "sensor_match_subject_id": os.environ.get("AUDIT_SENSOR_MATCH_SUBJECT_ID", "sensor-live-flare"),
        "sensor_match_finger_id": os.environ.get("AUDIT_SENSOR_MATCH_FINGER_ID", "10"),
        "artifact_dir": os.environ.get("ARTIFACT_DIR", str(HOME / "fingerprint-edge-artifacts/flare-onnx-v0")),
        "probe_image": os.environ.get("PROBE_IMAGE", str(HOME / "fingerprint-edge-fixtures/00002313_L_500_plain_10.png")),
        "gallery_image": os.environ.get("GALLERY_IMAGE", str(HOME / "fingerprint-edge-fixtures/00002313_P_500_plain_10.png")),
        "subject_id": os.environ.get("SUBJECT_ID", "00002313"),
        "finger_id": os.environ.get("FINGER_ID", "10"),
        "flare_root": os.environ.get("FLARE_ROOT", str(HOME / "infer_FLARE")),
        "work_dir": os.environ.get("WORK_DIR", str(HOME / "fingerprint-flare-work-completion-audit")),
        "sensor_match_work_dir": os.environ.get("AUDIT_SENSOR_MATCH_WORK_DIR", str(HOME / "fingerprint-flare-work-live-sensor-audit")),
        "gpu_id": os.environ.get("GPU_ID", "0"),
        "flare_num_workers": os.environ.get("FLARE_NUM_WORKERS", "0"),
        "flare_batch_size": os.environ.get("FLARE_BATCH_SIZE", "32"),
        "sensor_match_timeout_seconds": int(os.environ.get("AUDIT_SENSOR_MATCH_TIMEOUT_SECONDS", "240")),
        "driver_root": os.environ.get("IBSCAN_DRIVER_ROOT", str(HOME / "SDK-Fingerprint-sensor/jetson-nano-fingerpint")),
        "sensor_preview_duration": float(os.environ.get("AUDIT_SENSOR_PREVIEW_DURATION", "2")),
        "sensor_capture_duration": float(os.environ.get("AUDIT_SENSOR_CAPTURE_DURATION", "1")),
        "sensor_wait_for_finger_timeout": float(os.environ.get("AUDIT_SENSOR_WAIT_FOR_FINGER_TIMEOUT", "2")),
        "sensor_output_image": os.environ.get(
            "AUDIT_SENSOR_OUTPUT_IMAGE",
            str(HOME / "fingerprint-edge-sensor-captures/completion-audit/completion-audit-sensor.pgm"),
        ),
        "sensor_debug_preview_image": os.environ.get(
            "AUDIT_SENSOR_DEBUG_PREVIEW_IMAGE",
            str(HOME / "fingerprint-edge-sensor-captures/completion-audit/completion-audit-preview.pgm"),
        ),
        "preview_output_image": os.environ.get(
            "AUDIT_PREVIEW_OUTPUT_IMAGE",
            str(HOME / "fingerprint-edge-sensor-captures/completion-audit/completion-audit-monitor.pgm"),
        ),
        "run_flare_match": os.environ.get("AUDIT_RUN_FLARE_MATCH", "0") == "1",
        "run_sensor_match": os.environ.get("AUDIT_RUN_SENSOR_MATCH", os.environ.get("AUDIT_RUN_FLARE_MATCH", "0")) == "1",
    }


def _compile(cfg):
    commands = [
        [cfg["python_bin"], "-m", "compileall", "-q", str(ROOT_DIR / "src")],
        [cfg["ui_python_bin"], "-m", "compileall", "-q", str(ROOT_DIR / "apps/offline-ui")],
    ]
    results = [_run(command, timeout=60, env=_base_env(cfg)) for command in commands]
    return {"ok": all(item["ok"] for item in results), "commands": results}


def _dashboard_http(cfg):
    port = _free_port()
    env = _base_env(cfg)
    env.update({"HOST": "127.0.0.1", "PORT": str(port), "PYTHON_BIN": cfg["python_bin"]})
    process = subprocess.Popen(
        [str(ROOT_DIR / "scripts/run_dashboard.sh")],
        cwd=str(ROOT_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    try:
        time.sleep(1.5)
        body = urlopen("http://127.0.0.1:{}/index.html".format(port), timeout=8).read().decode("utf-8")
        ok = "Fingerprint Edge Dashboard" in body
        return {"ok": ok, "port": port, "response_length": len(body)}
    except Exception as exc:
        return {"ok": False, "port": port, "error": "{}: {}".format(type(exc).__name__, exc)}
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except Exception:
            process.kill()


def _offline_ui_client(cfg):
    code = """
import json
from fingerprint_offline_ui.main_window import MainWindow
from fingerprint_offline_ui.services.edge_cli_client import EdgeCliClient

client = EdgeCliClient()
status = client.status()
probe = client.sensor_probe()
print(json.dumps({
    "offline_ui_import_ok": MainWindow.__name__ == "MainWindow",
    "status": status.get("health", {}).get("status"),
    "sensor_ready": probe.get("ready_for_capture"),
    "sensor_blockers": probe.get("blockers"),
    "cli_python": client.python_executable,
}, sort_keys=True))
"""
    env = _base_env(cfg)
    env["PYTHONPATH"] = "{}:{}{}".format(
        ROOT_DIR / "apps/offline-ui",
        ROOT_DIR / "src",
        (os.pathsep + env["PYTHONPATH"]) if env.get("PYTHONPATH") else "",
    )
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["FINGERPRINT_EDGE_CLI_PYTHON"] = cfg["python_bin"]
    env["FINGERPRINT_EDGE_STATE_DIR"] = cfg["state_dir"]
    env["FINGERPRINT_EDGE_ARTIFACT_DIR"] = cfg["artifact_dir"]
    env["FLARE_ROOT"] = cfg["flare_root"]
    env["FLARE_PYTHON_BIN"] = cfg["flare_python_bin"]
    result = _run([cfg["ui_python_bin"], "-c", code], timeout=90, env=env)
    parsed = _parse_json_output(result["stdout"])
    return {"ok": result["ok"] and bool(parsed), "command": result, "json": parsed}


def _edge_status(cfg):
    return _cli_json(
        cfg,
        [
            "edge-status",
            "--device-id",
            _hostname(),
            "--mode",
            "online_managed",
            "--state-dir",
            cfg["state_dir"],
            "--artifact-dir",
            cfg["artifact_dir"],
            "--flare-root",
            cfg["flare_root"],
            "--flare-python",
            cfg["flare_python_bin"],
        ],
        timeout=90,
    )


def _sensor_probe(cfg):
    return _cli_json(cfg, ["sensor-probe"], timeout=30)


def _sensor_preview_monitor(cfg):
    Path(cfg["preview_output_image"]).expanduser().parent.mkdir(parents=True, exist_ok=True)
    return _cli_json(
        cfg,
        [
            "sensor-preview-monitor",
            "--driver-root",
            cfg["driver_root"],
            "--duration",
            str(cfg["sensor_preview_duration"]),
            "--sample-interval",
            "1",
            "--output-image",
            cfg["preview_output_image"],
        ],
        timeout=max(30, int(cfg["sensor_preview_duration"]) + 20),
        include_driver=True,
    )


def _sensor_capture(cfg):
    Path(cfg["sensor_output_image"]).expanduser().parent.mkdir(parents=True, exist_ok=True)
    Path(cfg["sensor_debug_preview_image"]).expanduser().parent.mkdir(parents=True, exist_ok=True)
    return _cli_json(
        cfg,
        [
            "sensor-capture",
            "--driver-root",
            cfg["driver_root"],
            "--mode",
            "enroll",
            "--capture-duration",
            str(cfg["sensor_capture_duration"]),
            "--wait-for-finger-timeout",
            str(cfg["sensor_wait_for_finger_timeout"]),
            "--output-image",
            cfg["sensor_output_image"],
            "--debug-preview-image",
            cfg["sensor_debug_preview_image"],
            "--state-dir",
            cfg["sensor_state_dir"],
            "--subject-id",
            "completion-audit-sensor",
            "--finger-id",
            cfg["finger_id"],
        ],
        timeout=max(45, int(cfg["sensor_capture_duration"] + cfg["sensor_wait_for_finger_timeout"]) + 35),
        include_driver=True,
        allow_failure_json=True,
    )


def _model_artifacts(cfg):
    return _cli_json(cfg, ["artifact-validate", "--artifact-dir", cfg["artifact_dir"]], timeout=60)


def _sensor_existing_enrollment(cfg):
    list_result = _cli_json(
        cfg,
        [
            "list-enrollments",
            "--state-dir",
            cfg["sensor_match_state_dir"],
            "--subject-id",
            cfg["sensor_match_subject_id"],
            "--finger-id",
            cfg["sensor_match_finger_id"],
        ],
        timeout=20,
    )
    enrollments = ((list_result.get("json") or {}).get("enrollments") or [])
    selected = enrollments[0] if enrollments else None
    image = _inspect_sample_image(selected.get("sample_path")) if selected else {"exists": False}
    metadata = (selected or {}).get("metadata") or {}
    ok = bool(
        list_result.get("ok")
        and selected
        and selected.get("subject_id") == cfg["sensor_match_subject_id"]
        and selected.get("finger_id") == cfg["sensor_match_finger_id"]
        and str(selected.get("capture_mode") or "").startswith("ibscan_")
        and metadata.get("sensor") == "IBScan"
        and image.get("exists")
        and image.get("nonblank")
    )
    return {
        "ok": ok,
        "list": list_result,
        "selected": selected,
        "image": image,
    }


def _mock_registration(cfg):
    init_result = _cli_json(cfg, ["init", "--state-dir", cfg["state_dir"]], timeout=20)
    register_result = _cli_json(
        cfg,
        [
            "register",
            "--state-dir",
            cfg["state_dir"],
            "--image",
            cfg["gallery_image"],
            "--subject-id",
            cfg["subject_id"],
            "--finger-id",
            cfg["finger_id"],
            "--sample-id",
            "completion-audit-gallery",
            "--capture-mode",
            "completion_audit_file",
        ],
        timeout=30,
    )
    list_result = _cli_json(cfg, ["list-enrollments", "--state-dir", cfg["state_dir"]], timeout=20)
    return {
        "ok": init_result["ok"] and register_result["ok"] and list_result["ok"],
        "init": init_result,
        "register": register_result,
        "list": list_result,
    }


def _flare_mock_match(cfg, registration_check):
    if not cfg["run_flare_match"]:
        return {"ok": None, "skipped": True, "reason": "Set AUDIT_RUN_FLARE_MATCH=1 to run FLARE match."}
    if not registration_check.get("ok"):
        return {"ok": False, "skipped": True, "reason": "Mock registration failed."}
    return _cli_json(
        cfg,
        [
            "match",
            "--state-dir",
            cfg["state_dir"],
            "--probe-image",
            cfg["probe_image"],
            "--flare-root",
            cfg["flare_root"],
            "--work-dir",
            cfg["work_dir"],
            "--gpu",
            cfg["gpu_id"],
            "--top-k",
            "5",
            "--flare-num-workers",
            cfg["flare_num_workers"],
            "--flare-batch-size",
            cfg["flare_batch_size"],
            "--keep-work",
        ],
        timeout=300,
        python_bin=cfg["flare_python_bin"],
    )


def _sensor_existing_match(cfg, existing_enrollment_check):
    if not cfg["run_sensor_match"]:
        return {"ok": None, "skipped": True, "reason": "Set AUDIT_RUN_SENSOR_MATCH=1 to run sensor enrollment FLARE match."}
    if not existing_enrollment_check.get("ok"):
        return {"ok": False, "skipped": True, "reason": "No verified IBScan enrollment is available."}
    selected = existing_enrollment_check["selected"]
    return _cli_json(
        cfg,
        [
            "match",
            "--state-dir",
            cfg["sensor_match_state_dir"],
            "--probe-image",
            selected["sample_path"],
            "--flare-root",
            cfg["flare_root"],
            "--work-dir",
            cfg["sensor_match_work_dir"],
            "--gpu",
            cfg["gpu_id"],
            "--top-k",
            "5",
            "--timeout-seconds",
            str(cfg["sensor_match_timeout_seconds"]),
            "--flare-num-workers",
            cfg["flare_num_workers"],
            "--flare-batch-size",
            cfg["flare_batch_size"],
            "--keep-work",
        ],
        timeout=max(300, cfg["sensor_match_timeout_seconds"] + 60),
        python_bin=cfg["flare_python_bin"],
    )


def _requirements(checks, cfg):
    reqs = []
    reqs.append(_req("project_compiles", checks["compile"].get("ok"), checks["compile"]))
    reqs.append(_req("web_dashboard_http", checks["dashboard_http"].get("ok"), checks["dashboard_http"]))
    offline_json = checks["offline_ui_client"].get("json") or {}
    reqs.append(_req("offline_ui_client", checks["offline_ui_client"].get("ok") and offline_json.get("offline_ui_import_ok"), offline_json))
    status_json = checks["edge_status"].get("json") or {}
    reqs.append(_req("edge_status_healthy", checks["edge_status"].get("ok") and status_json.get("health", {}).get("status") == "healthy", _slim_edge_status(status_json)))
    probe_json = checks["sensor_probe"].get("json") or {}
    reqs.append(_req("sensor_probe_ready", checks["sensor_probe"].get("ok") and probe_json.get("ready_for_capture"), _slim_sensor_probe(probe_json)))
    preview_json = checks["sensor_preview_monitor"].get("json") or {}
    reqs.append(_req("sensor_preview_stream", checks["sensor_preview_monitor"].get("ok") and preview_json.get("ok"), _slim_preview(preview_json)))
    capture_json = checks["sensor_capture"].get("json") or {}
    capture_open = bool(capture_json.get("device_info", {}).get("serial_number"))
    reqs.append(_req("sensor_capture_device_open", capture_open, _slim_capture(capture_json)))
    reqs.append(_req("model_artifacts_valid", checks["model_artifacts"].get("ok") and (checks["model_artifacts"].get("json") or {}).get("ok"), checks["model_artifacts"].get("json")))
    reqs.append(_req("mock_raw_registration", checks["mock_registration"].get("ok"), _slim_registration(checks["mock_registration"])))
    flare = checks["flare_mock_match"]
    if flare.get("skipped"):
        reqs.append({"name": "flare_mock_match", "status": "skipped", "evidence": flare})
    else:
        match_json = flare.get("json") or {}
        top = (match_json.get("top_k") or [{}])[0]
        enrollment = top.get("enrollment", {})
        ok = bool(flare.get("ok") and enrollment.get("subject_id") == cfg["subject_id"])
        reqs.append(_req("flare_mock_match", ok, _slim_match(match_json)))
    reqs.append(
        _req(
            "real_sensor_capture_registered",
            _real_sensor_registered_ok(checks),
            {
                "live_capture": _slim_capture(capture_json),
                "existing_enrollment": _slim_existing_sensor_enrollment(checks["sensor_existing_enrollment"]),
            },
            missing_label=True,
        )
    )
    sensor_match = checks["sensor_existing_match"]
    if sensor_match.get("skipped"):
        reqs.append({"name": "real_sensor_enrollment_flare_match", "status": "skipped", "evidence": sensor_match})
    else:
        reqs.append(
            _req(
                "real_sensor_enrollment_flare_match",
                _sensor_existing_match_ok(sensor_match, cfg),
                _slim_match(sensor_match.get("json") or {}),
                missing_label=True,
            )
        )
    return reqs


def _req(name, ok, evidence, missing_label=False):
    if ok:
        status = "complete"
    else:
        status = "missing" if missing_label else "failed"
    return {"name": name, "status": status, "evidence": evidence}


def _sensor_real_capture_ok(capture_check):
    payload = capture_check.get("json") or {}
    return bool(
        payload.get("ok")
        and (payload.get("saved_image") or {}).get("path")
        and (payload.get("registered_enrollment") or {}).get("id")
    )


def _real_sensor_registered_ok(checks):
    return bool(
        _sensor_real_capture_ok(checks.get("sensor_capture", {}))
        or (checks.get("sensor_existing_enrollment") or {}).get("ok")
    )


def _sensor_existing_match_ok(match_check, cfg):
    match_json = match_check.get("json") or {}
    top = (match_json.get("top_k") or [{}])[0]
    enrollment = top.get("enrollment", {})
    return bool(
        match_check.get("ok")
        and enrollment.get("subject_id") == cfg["sensor_match_subject_id"]
        and enrollment.get("finger_id") == cfg["sensor_match_finger_id"]
    )


def _cli_json(cfg, args, timeout, include_driver=False, allow_failure_json=False, python_bin=None):
    command = [python_bin or cfg["python_bin"], "-m", "fingerprint_edge.cli"] + list(args)
    env = _base_env(cfg, include_driver=include_driver)
    result = _run(command, timeout=timeout, env=env)
    parsed = _parse_json_output(result["stdout"])
    ok = result["ok"] and parsed is not None
    if allow_failure_json and parsed is not None:
        ok = True
    return {"ok": ok, "command": result, "json": parsed}


def _run(command, timeout, env):
    try:
        process = subprocess.run(
            command,
            cwd=str(ROOT_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            universal_newlines=True,
        )
        return {
            "ok": process.returncode == 0,
            "returncode": process.returncode,
            "command": command,
            "stdout": process.stdout,
            "stderr_tail": (process.stderr or "")[-4000:],
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": None,
            "command": command,
            "stdout": exc.stdout or "",
            "stderr_tail": (exc.stderr or "")[-4000:] if exc.stderr else "",
            "error": "timeout after {}s".format(timeout),
        }
    except Exception as exc:
        return {
            "ok": False,
            "returncode": None,
            "command": command,
            "stdout": "",
            "stderr_tail": "",
            "error": "{}: {}".format(type(exc).__name__, exc),
        }


def _parse_json_output(output):
    output = (output or "").strip()
    if not output:
        return None
    try:
        return json.loads(output)
    except Exception:
        start = output.find("{")
        end = output.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(output[start : end + 1])
            except Exception:
                return None
    return None


def _base_env(cfg, include_driver=False):
    env = os.environ.copy()
    src = str(ROOT_DIR / "src")
    pythonpath_parts = [src]
    if include_driver:
        pythonpath_parts.append(cfg["driver_root"])
    if env.get("PYTHONPATH"):
        pythonpath_parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
    env.setdefault("MDGT_IBSCAN_LIB_DIR", "/opt/IBScanUltimate/lib")
    return env


def _free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


def _hostname():
    return socket.gethostname()


def _inspect_sample_image(path_value):
    if not path_value:
        return {"exists": False}
    path = Path(path_value).expanduser()
    result = {"path": str(path), "exists": path.is_file()}
    if not path.is_file():
        return result
    result["bytes"] = path.stat().st_size
    if path.suffix.lower() != ".pgm":
        return result
    try:
        width, height, maxval, pixels = _read_p5_pgm(path)
        result.update(
            {
                "format": "pgm_p5",
                "width": width,
                "height": height,
                "maxval": maxval,
                "pixel_bytes": len(pixels),
                "pixel_min": min(pixels) if pixels else None,
                "pixel_max": max(pixels) if pixels else None,
                "nonblank": bool(pixels and min(pixels) < max(pixels)),
            }
        )
    except Exception as exc:
        result.update({"pgm_error": "{}: {}".format(type(exc).__name__, exc), "nonblank": False})
    return result


def _read_p5_pgm(path):
    data = path.read_bytes()
    index = 0

    def read_token():
        nonlocal index
        while index < len(data):
            if data[index] in b" \t\r\n":
                index += 1
                continue
            if data[index] == 35:
                while index < len(data) and data[index] not in b"\r\n":
                    index += 1
                continue
            break
        start = index
        while index < len(data) and data[index] not in b" \t\r\n":
            index += 1
        if start == index:
            raise ValueError("missing PGM header token")
        return data[start:index].decode("ascii")

    magic = read_token()
    if magic != "P5":
        raise ValueError("not a P5 PGM")
    width = int(read_token())
    height = int(read_token())
    maxval = int(read_token())
    if maxval > 255:
        raise ValueError("16-bit PGM is not supported")
    if index < len(data) and data[index] in b" \t\r\n":
        index += 1
    pixels = data[index:]
    expected = width * height
    if len(pixels) != expected:
        raise ValueError("expected {} pixels, got {}".format(expected, len(pixels)))
    return width, height, maxval, pixels


def _slim_edge_status(payload):
    return {
        "health": payload.get("health"),
        "device_id": payload.get("device_id"),
        "mode": payload.get("mode"),
    }


def _slim_sensor_probe(payload):
    return {
        "ready_for_capture": payload.get("ready_for_capture"),
        "blockers": payload.get("blockers"),
        "devices": payload.get("devices"),
        "libraries": payload.get("libraries"),
    }


def _slim_preview(payload):
    events = payload.get("sensor_events") or {}
    return {
        "ok": payload.get("ok"),
        "finger_seen": payload.get("finger_seen"),
        "preview_count": events.get("preview_count"),
        "latest_preview": events.get("latest_preview"),
        "preview_image": (payload.get("preview_image") or {}).get("path"),
    }


def _slim_capture(payload):
    events = payload.get("sensor_events") or {}
    return {
        "ok": payload.get("ok"),
        "capture_source": payload.get("capture_source"),
        "error": payload.get("error"),
        "serial": (payload.get("device_info") or {}).get("serial_number"),
        "preview_count": events.get("preview_count"),
        "latest_preview": events.get("latest_preview"),
        "saved_image": (payload.get("saved_image") or {}).get("path"),
        "registered_enrollment": (payload.get("registered_enrollment") or {}).get("id"),
        "debug_preview_image": (payload.get("debug_preview_image") or {}).get("path"),
    }


def _slim_registration(payload):
    registered = ((payload.get("register") or {}).get("json") or {})
    listed = ((payload.get("list") or {}).get("json") or {}).get("enrollments") or []
    return {
        "registered": {
            "id": registered.get("id"),
            "subject_id": registered.get("subject_id"),
            "finger_id": registered.get("finger_id"),
            "sample_path": registered.get("sample_path"),
        },
        "enrollment_count": len(listed),
    }


def _slim_existing_sensor_enrollment(payload):
    selected = payload.get("selected") or {}
    metadata = selected.get("metadata") or {}
    return {
        "ok": payload.get("ok"),
        "id": selected.get("id"),
        "subject_id": selected.get("subject_id"),
        "finger_id": selected.get("finger_id"),
        "capture_mode": selected.get("capture_mode"),
        "sample_path": selected.get("sample_path"),
        "source_path": selected.get("source_path"),
        "sensor": metadata.get("sensor"),
        "device_serial": ((metadata.get("device_info") or {}).get("serial_number")),
        "image": payload.get("image"),
    }


def _slim_match(payload):
    top = (payload.get("top_k") or [{}])[0]
    enrollment = top.get("enrollment", {})
    return {
        "model": payload.get("model"),
        "elapsed_seconds": payload.get("elapsed_seconds"),
        "score": top.get("score"),
        "subject_id": enrollment.get("subject_id"),
        "finger_id": enrollment.get("finger_id"),
        "candidate_count": len(payload.get("all_candidates") or []),
    }


if __name__ == "__main__":
    sys.exit(main())
