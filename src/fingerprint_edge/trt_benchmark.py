import re
import subprocess
import time
from pathlib import Path

from .model_artifact import read_manifest


DEFAULT_TRTEXEC = "/usr/src/tensorrt/bin/trtexec"


def benchmark_artifact_engines(
    artifact_dir,
    manifest_name="model_manifest.json",
    trtexec=DEFAULT_TRTEXEC,
    duration_seconds=1,
    warm_up_ms=100,
    iterations=3,
    timeout_seconds=120,
    engine_filters=None,
):
    artifact_dir = Path(artifact_dir).expanduser().resolve()
    manifest = read_manifest(artifact_dir, manifest_name)
    engines = _select_engines(manifest, engine_filters)
    results = []
    ok = True
    for artifact in engines:
        result = benchmark_engine(
            engine_path=artifact_dir / artifact["relative_path"],
            relative_path=artifact["relative_path"],
            trtexec=trtexec,
            duration_seconds=duration_seconds,
            warm_up_ms=warm_up_ms,
            iterations=iterations,
            timeout_seconds=timeout_seconds,
        )
        ok = ok and result["ok"]
        results.append(result)
    if not results:
        ok = False

    return {
        "artifact_dir": str(artifact_dir),
        "manifest": str(artifact_dir / manifest_name),
        "trtexec": trtexec,
        "ok": ok,
        "engine_count": len(results),
        "results": results,
    }


def benchmark_engine(
    engine_path,
    relative_path=None,
    trtexec=DEFAULT_TRTEXEC,
    duration_seconds=1,
    warm_up_ms=100,
    iterations=3,
    timeout_seconds=120,
):
    engine_path = Path(engine_path).expanduser().resolve()
    relative_path = relative_path or str(engine_path)
    command = [
        trtexec,
        "--loadEngine={}".format(engine_path),
        "--iterations={}".format(iterations),
        "--warmUp={}".format(warm_up_ms),
        "--duration={}".format(_format_number(duration_seconds)),
    ]
    shape = infer_shape_argument(engine_path.name)
    if shape:
        command.append("--shapes={}".format(shape))

    started = time.time()
    if not engine_path.is_file():
        return {
            "relative_path": relative_path,
            "engine_path": str(engine_path),
            "exists": False,
            "ok": False,
            "returncode": None,
            "elapsed_seconds": 0.0,
            "command": command,
            "shape": shape,
            "summary": {},
            "error": "TensorRT engine file is missing",
            "stdout_tail": [],
            "stderr_tail": [],
        }

    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=timeout_seconds,
        )
        elapsed = time.time() - started
        output = "\n".join([completed.stdout or "", completed.stderr or ""])
        summary = parse_trtexec_output(output)
        ok = completed.returncode == 0
        return {
            "relative_path": relative_path,
            "engine_path": str(engine_path),
            "exists": engine_path.is_file(),
            "ok": ok,
            "returncode": completed.returncode,
            "elapsed_seconds": elapsed,
            "command": command,
            "shape": shape,
            "summary": summary,
            "stdout_tail": tail_lines(completed.stdout),
            "stderr_tail": tail_lines(completed.stderr),
        }
    except subprocess.TimeoutExpired as exc:
        stdout = _as_text(exc.stdout)
        stderr = _as_text(exc.stderr)
        output = "\n".join([stdout, stderr])
        return {
            "relative_path": relative_path,
            "engine_path": str(engine_path),
            "exists": engine_path.is_file(),
            "ok": False,
            "returncode": None,
            "elapsed_seconds": time.time() - started,
            "command": command,
            "shape": shape,
            "summary": parse_trtexec_output(output),
            "error": "trtexec timed out after {} seconds".format(timeout_seconds),
            "stdout_tail": tail_lines(stdout),
            "stderr_tail": tail_lines(stderr),
        }
    except OSError as exc:
        return {
            "relative_path": relative_path,
            "engine_path": str(engine_path),
            "exists": engine_path.is_file(),
            "ok": False,
            "returncode": None,
            "elapsed_seconds": time.time() - started,
            "command": command,
            "shape": shape,
            "summary": {},
            "error": str(exc),
            "stdout_tail": [],
            "stderr_tail": [],
        }


def parse_trtexec_output(output):
    lines = output.splitlines()
    summary = {}
    throughput = _find_throughput(lines)
    if throughput is not None:
        summary["throughput_qps"] = throughput

    metric_labels = {
        "latency": "latency_ms",
        "end-to-end host latency": "host_latency_ms",
        "gpu compute time": "gpu_compute_time_ms",
        "enqueue time": "enqueue_time_ms",
        "h2d latency": "h2d_latency_ms",
        "d2h latency": "d2h_latency_ms",
    }
    for label, key in metric_labels.items():
        values = _find_metric_values(lines, label)
        if values:
            summary[key] = values
    return summary


def infer_shape_argument(engine_name):
    lowered = engine_name.lower()
    if "fdd" in lowered:
        return "image:1x1x256x256"
    if "votingpose" in lowered or "pose" in lowered:
        return "texture_image:1x1x512x512"
    return None


def tail_lines(text, limit=25):
    if text is None:
        return []
    text = _as_text(text)
    lines = text.splitlines()
    return lines[-limit:]


def _select_engines(manifest, engine_filters):
    filters = set(engine_filters or [])
    engines = []
    for artifact in manifest.get("artifacts", []):
        if artifact.get("kind") != "tensorrt_engine":
            continue
        relative_path = artifact.get("relative_path")
        if filters and relative_path not in filters and Path(relative_path).name not in filters:
            continue
        engines.append(artifact)
    return engines


def _find_throughput(lines):
    pattern = re.compile(r"Throughput:\s*([0-9.+\-eE]+)\s*qps")
    for line in lines:
        match = pattern.search(line)
        if match:
            return float(match.group(1))
    return None


def _find_metric_values(lines, label):
    label_pattern = re.compile(re.escape(label) + r"\s*:\s*(.*)", re.IGNORECASE)
    for line in lines:
        clean = _strip_log_prefixes(line)
        match = label_pattern.search(clean)
        if match:
            values = _parse_metric_body(match.group(1))
            if values:
                return values
    return None


def _parse_metric_body(body):
    values = {}
    pattern = re.compile(r"([A-Za-z0-9_()%]+)\s*=\s*([0-9.+\-eE]+)\s*ms")
    for name, value in pattern.findall(body):
        key = _normalize_metric_key(name)
        values[key] = float(value)
    return values


def _normalize_metric_key(name):
    lowered = name.lower()
    if lowered.startswith("percentile") and "99" in lowered:
        return "p99"
    return lowered.replace("%", "").replace("(", "_").replace(")", "").strip("_")


def _strip_log_prefixes(line):
    clean = line.strip()
    while clean.startswith("["):
        end = clean.find("]")
        if end == -1:
            break
        clean = clean[end + 1 :].strip()
    return clean


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def _format_number(value):
    if int(value) == value:
        return str(int(value))
    return str(value)
