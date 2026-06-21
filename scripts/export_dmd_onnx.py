#!/usr/bin/env python
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import torch
import torch.nn as nn
import yaml


class DmdEmbeddingExport(nn.Module):
    def __init__(self, model, normalize=True, include_mask=True):
        super().__init__()
        self.model = model
        self.normalize = normalize
        self.include_mask = include_mask

    def forward(self, image):
        feature_t, feature_m, mask = self.forward_maps(image)
        feature = torch.cat((feature_t, feature_m), dim=1).flatten(1)
        if self.normalize:
            feature = torch.nn.functional.normalize(feature, dim=1)
        if self.include_mask:
            return feature, mask.flatten(1)
        return feature

    def forward_maps(self, image):
        model = self.model
        x = image
        if model.input_norm:
            x = model.img_norm(x)
        x0 = model.layer0(x)
        x1 = model.layer1(x0)
        x2 = model.layer2(x1)
        x3 = model.layer3(x2)
        x4 = model.layer4(x3)
        t_x3 = model.texture3(x2)
        t_x4 = model.texture4(t_x3)
        feature_t = model.embedding_t(t_x4)
        feature_m = model.embedding(x4)
        if self.include_mask:
            mask = model.foreground(t_x4)
        else:
            mask = torch.empty(0, device=image.device)
        return feature_t, feature_m, mask


def main():
    parser = argparse.ArgumentParser(description="Export DMD/DMD++ fingerprint descriptor to ONNX.")
    parser.add_argument("--dmd-root", required=True, type=Path)
    parser.add_argument("--config", type=Path, help="DMD yaml config. Defaults to DMD.yaml under dmd-root.")
    parser.add_argument("--checkpoint", type=Path, help="Model checkpoint. Defaults to eval_path/best_model.pth.tar.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--model-name", default="dmd_embedding")
    parser.add_argument("--opset", default=17, type=int)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-normalize", action="store_true")
    parser.add_argument("--feature-only", action="store_true", help="Export only the normalized descriptor vector.")
    parser.add_argument("--quantize", choices=("none", "dynamic"), default="none")
    args = parser.parse_args()

    dmd_root = args.dmd_root.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    config_path = (args.config or dmd_root / "DMD.yaml").expanduser().resolve()
    config = yaml.safe_load(config_path.read_text())
    checkpoint_path = args.checkpoint
    if checkpoint_path is None:
        checkpoint_path = dmd_root / str(config.get("eval_path", "logs/DMD")) / "best_model.pth.tar"
    checkpoint_path = checkpoint_path.expanduser().resolve()

    sys.path.insert(0, str(dmd_root))
    from models.model_zoo import DMD

    device = torch.device(args.device)
    tar_shape = tuple(int(v) for v in config.get("tar_shape", (128, 128)))
    model = DMD(
        ndim_feat=int(config.get("ndim_feat", 6)),
        pos_embed=bool(config.get("pos_embed", True)),
        input_norm=to_bool(config.get("input_norm", False)),
        tar_shape=tar_shape,
    ).to(device)
    load_model_state(model, checkpoint_path)
    model.eval()

    export_model = DmdEmbeddingExport(
        model,
        normalize=not args.no_normalize,
        include_mask=not args.feature_only,
    ).to(device).eval()
    sample = torch.randn(1, 1, tar_shape[0], tar_shape[1], device=device)
    onnx_path = output_dir / "{}.onnx".format(args.model_name)
    report = {
        "model_family": "DMD",
        "dmd_root": str(dmd_root),
        "config": str(config_path),
        "checkpoint": str(checkpoint_path),
        "output_dir": str(output_dir),
        "device": str(device),
        "opset": args.opset,
        "input_shape": [1, 1, tar_shape[0], tar_shape[1]],
        "normalize_embedding": not args.no_normalize,
        "feature_only": args.feature_only,
        "quantize": args.quantize,
        "exports": [],
    }
    report["exports"].append(
        export_onnx(
            export_model,
            sample,
            onnx_path,
            input_names=("image",),
            output_names=("feature",) if args.feature_only else ("feature", "mask"),
            opset=args.opset,
            check=args.check,
            quantize=args.quantize,
        )
    )
    report["artifacts"] = collect_artifacts(output_dir)
    (output_dir / "export_report.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    (output_dir / "model_manifest.json").write_text(json.dumps(build_manifest(report), indent=2, sort_keys=True))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def load_model_state(model, checkpoint_path):
    checkpoint = torch.load(str(checkpoint_path), map_location="cpu")
    state = checkpoint.get("model", checkpoint) if isinstance(checkpoint, dict) else checkpoint
    cleaned = {}
    for key, value in state.items():
        if key.startswith("module."):
            key = key[len("module.") :]
        if "_branch" in key:
            key = key.replace("_branch", "")
        cleaned[key] = value
    model.load_state_dict(cleaned, strict=True)


def export_onnx(model, sample, output_path, input_names, output_names, opset, check, quantize):
    with torch.no_grad():
        started = time.time()
        torch_outputs = model(sample)
        if not isinstance(torch_outputs, tuple):
            torch_outputs = (torch_outputs,)
        export_started = time.time()
        torch.onnx.export(
            model,
            sample,
            str(output_path),
            export_params=True,
            opset_version=opset,
            do_constant_folding=True,
            input_names=list(input_names),
            output_names=list(output_names),
            dynamic_axes={
                input_names[0]: {0: "batch"},
                **{name: {0: "batch"} for name in output_names},
            },
        )

    status = "not_checked"
    max_abs_diff = None
    if check:
        import onnx
        import onnxruntime as ort

        onnx_model = onnx.load(str(output_path))
        onnx.checker.check_model(onnx_model)
        session = ort.InferenceSession(str(output_path), providers=["CPUExecutionProvider"])
        ort_outputs = session.run(None, {input_names[0]: sample.detach().cpu().numpy()})
        max_abs_diff = max(
            float(torch.max(torch.abs(torch_outputs[i].detach().cpu() - torch.from_numpy(ort_outputs[i]))))
            for i in range(len(ort_outputs))
        )
        status = "ok"

    quantized_path = None
    if quantize == "dynamic":
        from onnxruntime.quantization import QuantType, quantize_dynamic

        quantized_path = output_path.with_suffix(".dynamic_int8.onnx")
        quantize_dynamic(str(output_path), str(quantized_path), weight_type=QuantType.QInt8)

    return {
        "name": output_path.stem,
        "onnx": str(output_path),
        "bytes": output_path.stat().st_size,
        "sha256": sha256_file(output_path),
        "torch_forward_seconds": export_started - started,
        "export_seconds": time.time() - export_started,
        "check": status,
        "max_abs_diff": max_abs_diff,
        "dynamic_int8_onnx": str(quantized_path) if quantized_path else None,
    }


def build_manifest(report):
    return {
        "schema_version": 1,
        "model_family": "DMD",
        "runtime": "onnx+tensorrt",
        "source": {
            "dmd_root": report["dmd_root"],
            "config": report["config"],
            "checkpoint": report["checkpoint"],
            "opset": report["opset"],
            "input_shape": report["input_shape"],
            "normalize_embedding": report["normalize_embedding"],
            "feature_only": report["feature_only"],
        },
        "exports": report["exports"],
        "artifacts": report["artifacts"],
    }


def collect_artifacts(output_dir):
    artifacts = []
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file() or path.name == "model_manifest.json":
            continue
        artifacts.append(
            {
                "kind": artifact_kind(path),
                "relative_path": str(path.relative_to(output_dir)),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return artifacts


def artifact_kind(path):
    name = path.name
    if name.endswith(".engine"):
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


def to_bool(value):
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("1", "true", "yes", "on")


if __name__ == "__main__":
    raise SystemExit(main())
