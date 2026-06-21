import hashlib
import json
from pathlib import Path


def read_manifest(artifact_dir, manifest_name="model_manifest.json"):
    artifact_dir = Path(artifact_dir).expanduser().resolve()
    manifest_path = artifact_dir / manifest_name
    return json.loads(manifest_path.read_text())


def refresh_manifest(
    artifact_dir,
    model_family="FLARE",
    runtime="onnx+tensorrt",
    schema_version=1,
    manifest_name="model_manifest.json",
):
    artifact_dir = Path(artifact_dir).expanduser().resolve()
    previous = read_json(artifact_dir / manifest_name)
    report = read_json(artifact_dir / "export_report.json")
    manifest = {
        "schema_version": schema_version,
        "model_family": model_family,
        "runtime": runtime,
        "source": previous.get("source") or manifest_source(report, artifact_dir),
        "exports": previous.get("exports") or report.get("exports", []),
        "artifacts": collect_artifacts(artifact_dir, manifest_name),
    }
    manifest_path = artifact_dir / manifest_name
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return {
        "manifest": str(manifest_path),
        "artifact_dir": str(artifact_dir),
        "artifacts": len(manifest["artifacts"]),
    }


def list_artifacts(artifact_dir, manifest_name="model_manifest.json"):
    artifact_dir = Path(artifact_dir).expanduser().resolve()
    manifest = read_manifest(artifact_dir, manifest_name)
    counts = {}
    total_bytes = 0
    for artifact in manifest.get("artifacts", []):
        kind = artifact.get("kind", "artifact")
        counts[kind] = counts.get(kind, 0) + 1
        total_bytes += int(artifact.get("bytes", 0))
    return {
        "artifact_dir": str(artifact_dir),
        "manifest": str(artifact_dir / manifest_name),
        "schema_version": manifest.get("schema_version"),
        "model_family": manifest.get("model_family"),
        "runtime": manifest.get("runtime"),
        "artifact_count": len(manifest.get("artifacts", [])),
        "kind_counts": counts,
        "total_bytes": total_bytes,
        "artifacts": manifest.get("artifacts", []),
    }


def validate_artifact(artifact_dir, manifest_name="model_manifest.json"):
    artifact_dir = Path(artifact_dir).expanduser().resolve()
    manifest_path = artifact_dir / manifest_name
    manifest = json.loads(manifest_path.read_text())
    results = []
    ok = True
    for artifact in manifest.get("artifacts", []):
        relative_path = artifact.get("relative_path")
        path = artifact_dir / relative_path
        result = {
            "relative_path": relative_path,
            "kind": artifact.get("kind"),
            "exists": path.is_file(),
            "bytes_ok": False,
            "sha256_ok": False,
        }
        if path.is_file():
            result["bytes_ok"] = path.stat().st_size == int(artifact.get("bytes", -1))
            result["sha256_ok"] = sha256_file(path) == artifact.get("sha256")
        result["ok"] = result["exists"] and result["bytes_ok"] and result["sha256_ok"]
        ok = ok and result["ok"]
        results.append(result)

    return {
        "manifest": str(manifest_path),
        "artifact_dir": str(artifact_dir),
        "ok": ok,
        "checked": len(results),
        "results": results,
    }


def read_json(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text())


def manifest_source(report, artifact_dir):
    return {
        "artifact_dir": str(artifact_dir),
        "flare_root": report.get("flare_root"),
        "opset": report.get("opset"),
        "device": report.get("device"),
        "quantize": report.get("quantize"),
    }


def collect_artifacts(artifact_dir, manifest_name="model_manifest.json"):
    artifacts = []
    for path in sorted(artifact_dir.rglob("*")):
        if not path.is_file() or path.name == manifest_name:
            continue
        artifacts.append(
            {
                "kind": artifact_kind(path),
                "relative_path": str(path.relative_to(artifact_dir)),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return artifacts


def artifact_kind(path):
    name = path.name
    if name.endswith(".fp16.engine") or name.endswith("_fp16.engine"):
        return "tensorrt_fp16_engine"
    if name.endswith(".int8.engine") or name.endswith("_int8.engine"):
        return "tensorrt_int8_engine"
    if name.endswith(".engine"):
        return "tensorrt_engine"
    if name.endswith(".static_int8.onnx"):
        return "onnx_static_int8"
    if name.endswith(".dynamic_int8.onnx"):
        return "onnx_dynamic_int8"
    if name.endswith(".calib.cache"):
        return "tensorrt_calibration_cache"
    if name.endswith(".onnx"):
        return "onnx"
    if name.endswith(".json"):
        return "metadata"
    return "artifact"


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
