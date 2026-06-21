#!/usr/bin/env python
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Refresh a model artifact manifest from files on disk.")
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--model-family", default="FLARE")
    parser.add_argument("--runtime", default="onnx+tensorrt")
    parser.add_argument("--schema-version", default=1, type=int)
    args = parser.parse_args()

    artifact_dir = args.artifact_dir.expanduser().resolve()
    previous = read_json(artifact_dir / "model_manifest.json")
    report = read_json(artifact_dir / "export_report.json")

    manifest = {
        "schema_version": args.schema_version,
        "model_family": args.model_family,
        "runtime": args.runtime,
        "source": previous.get("source") or manifest_source(report, artifact_dir),
        "exports": previous.get("exports") or report.get("exports", []),
        "artifacts": collect_artifacts(artifact_dir),
    }
    output_path = artifact_dir / "model_manifest.json"
    output_path.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    print(json.dumps({"manifest": str(output_path), "artifacts": len(manifest["artifacts"])}, indent=2))
    return 0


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


def collect_artifacts(artifact_dir):
    artifacts = []
    for path in sorted(artifact_dir.rglob("*")):
        if not path.is_file() or path.name == "model_manifest.json":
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
    if name.endswith(".fp16.engine") or name.endswith(".engine"):
        return "tensorrt_engine"
    if name.endswith(".dynamic_int8.onnx"):
        return "onnx_dynamic_int8"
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


if __name__ == "__main__":
    raise SystemExit(main())
