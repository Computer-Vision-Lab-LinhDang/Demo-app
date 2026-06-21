#!/usr/bin/env python
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Validate a model artifact manifest.")
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--manifest", default="model_manifest.json")
    args = parser.parse_args()

    artifact_dir = args.artifact_dir.expanduser().resolve()
    manifest_path = artifact_dir / args.manifest
    manifest = json.loads(manifest_path.read_text())
    results = []
    ok = True
    for artifact in manifest.get("artifacts", []):
        relative_path = artifact.get("relative_path")
        path = artifact_dir / relative_path
        result = {
            "relative_path": relative_path,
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

    payload = {
        "manifest": str(manifest_path),
        "ok": ok,
        "checked": len(results),
        "results": results,
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if ok else 1


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
