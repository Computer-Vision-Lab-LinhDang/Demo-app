#!/usr/bin/env python
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import yaml


class VotingPoseExport(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, x):
        out = self.model(x)
        return out["pose_2d"], out["seg"]


class VotingPoseHeadExport(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, x):
        processed = self.model.input_layer(x)
        layer0 = self.model.layer0(processed)
        layer1 = self.model.layer1(layer0)
        layer2 = self.model.layer2(layer1)
        layer3 = self.model.layer3(layer2)
        layer4 = self.model.layer4(layer3)
        decoder = self.model.decoder((layer4, layer3, layer2, layer1))
        return self.model.pixels_out(decoder)


class FDDExport(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, x):
        out = self.model.get_embedding(x)
        return out["feature"], out["mask"]


def main():
    parser = argparse.ArgumentParser(description="Export FLARE VotingPose/FDD models to ONNX.")
    parser.add_argument("--flare-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--model", choices=("all", "pose", "pose-core", "pose-head", "fdd"), default="all")
    parser.add_argument("--opset", default=17, type=int)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--quantize",
        choices=("none", "dynamic"),
        default="none",
        help="Optional ONNX quantization. Dynamic int8 is CPU-oriented and may not help TensorRT.",
    )
    args = parser.parse_args()

    flare_root = args.flare_root.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(flare_root))

    from models.model_zoo import FDD, GRIDNET4
    from utils.misc import load_model

    device = torch.device(args.device)
    report = {
        "flare_root": str(flare_root),
        "output_dir": str(output_dir),
        "device": str(device),
        "opset": args.opset,
        "quantize": args.quantize,
        "exports": [],
    }

    if args.model == "pose":
        model = GRIDNET4(
            num_pose_2d=(33, 33, 1),
            num_layers=(64, 128, 256, 512),
            img_ppi=500,
            middle_shape=np.array([512, 512]),
            activate="sigmoid",
            bin_type="invprop",
            with_tv=True,
        ).to(device)
        load_model(model, str(flare_root / "model_weights" / "VotingPose.pth"))
        model.eval()
        export_model = VotingPoseExport(model).to(device).eval()
        sample = torch.randn(1, 1, 512, 512, device=device)
        report["exports"].append(
            export_onnx(
                export_model,
                sample,
                output_dir / "flare_votingpose.onnx",
                ("image",),
                ("pose_2d", "seg"),
                args.opset,
                args.check,
                args.quantize,
            )
        )

    if args.model == "pose-core":
        model = GRIDNET4(
            num_pose_2d=(33, 33, 1),
            num_layers=(64, 128, 256, 512),
            img_ppi=500,
            middle_shape=np.array([512, 512]),
            activate="sigmoid",
            bin_type="invprop",
            with_tv=True,
        ).to(device)
        load_model(model, str(flare_root / "model_weights" / "VotingPose.pth"))
        model.preprocess_tv = nn.Identity()
        model.eval()
        export_model = VotingPoseExport(model).to(device).eval()
        sample = torch.randn(1, 1, 512, 512, device=device)
        report["exports"].append(
            export_onnx(
                export_model,
                sample,
                output_dir / "flare_votingpose_core_no_tv.onnx",
                ("texture_image",),
                ("pose_2d", "seg"),
                args.opset,
                args.check,
                args.quantize,
            )
        )

    if args.model in ("all", "pose-head"):
        model = GRIDNET4(
            num_pose_2d=(33, 33, 1),
            num_layers=(64, 128, 256, 512),
            img_ppi=500,
            middle_shape=np.array([512, 512]),
            activate="sigmoid",
            bin_type="invprop",
            with_tv=True,
        ).to(device)
        load_model(model, str(flare_root / "model_weights" / "VotingPose.pth"))
        model.eval()
        export_model = VotingPoseHeadExport(model).to(device).eval()
        sample = torch.randn(1, 1, 512, 512, device=device)
        report["exports"].append(
            export_onnx(
                export_model,
                sample,
                output_dir / "flare_votingpose_head.onnx",
                ("texture_image",),
                ("pixels_out",),
                args.opset,
                args.check,
                args.quantize,
            )
        )

    if args.model in ("all", "fdd"):
        config = yaml.safe_load((flare_root / "model_weights" / "desc_configs.yaml").read_text())
        model = FDD(
            ndim_feat=int(config["MODEL"]["ndim_feat"]),
            input_norm=bool(config["MODEL"]["input_norm"]),
            tar_shape=tuple(config["MODEL"]["tar_shape"]),
        ).to(device)
        load_model(model, str(flare_root / "model_weights" / "desc_model.pth.tar"))
        model.eval()
        export_model = FDDExport(model).to(device).eval()
        h, w = config["MODEL"]["tar_shape"]
        sample = torch.randn(1, 1, int(h), int(w), device=device)
        report["exports"].append(
            export_onnx(
                export_model,
                sample,
                output_dir / "flare_fdd_embedding.onnx",
                ("image",),
                ("feature", "mask"),
                args.opset,
                args.check,
                args.quantize,
            )
        )

    report["artifacts"] = collect_artifacts(output_dir)
    (output_dir / "export_report.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    (output_dir / "model_manifest.json").write_text(json.dumps(build_manifest(report), indent=2, sort_keys=True))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def export_onnx(model, sample, output_path, input_names, output_names, opset, check, quantize):
    with torch.no_grad():
        start = time.time()
        torch_outputs = model(sample)
        if not isinstance(torch_outputs, tuple):
            torch_outputs = (torch_outputs,)
        export_start = time.time()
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
    onnx_status = "not_checked"
    onnx_error = None
    if check:
        try:
            import onnx

            onnx_model = onnx.load(str(output_path))
            onnx.checker.check_model(onnx_model)
            onnx_status = "ok"
        except Exception as exc:
            onnx_status = "error"
            onnx_error = "{}: {}".format(type(exc).__name__, exc)

    quantized = None
    if quantize == "dynamic":
        quantized = quantize_dynamic(output_path)

    return {
        "path": str(output_path),
        "bytes": output_path.stat().st_size,
        "sha256": sha256_file(output_path),
        "torch_output_shapes": [list(item.shape) for item in torch_outputs],
        "forward_seconds": time.time() - start,
        "export_seconds": time.time() - export_start,
        "onnx_check": onnx_status,
        "onnx_error": onnx_error,
        "quantized": quantized,
    }


def quantize_dynamic(output_path):
    quantized_path = output_path.with_name(output_path.stem + ".dynamic_int8.onnx")
    try:
        from onnxruntime.quantization import QuantType, quantize_dynamic

        start = time.time()
        quantize_dynamic(str(output_path), str(quantized_path), weight_type=QuantType.QInt8)
        return {
            "path": str(quantized_path),
            "bytes": quantized_path.stat().st_size,
            "sha256": sha256_file(quantized_path),
            "seconds": time.time() - start,
            "status": "ok",
            "error": None,
        }
    except Exception as exc:
        return {
            "path": str(quantized_path),
            "bytes": None,
            "sha256": None,
            "seconds": None,
            "status": "error",
            "error": "{}: {}".format(type(exc).__name__, exc),
        }


def collect_artifacts(output_dir):
    artifacts = []
    for path in sorted(output_dir.rglob("*")):
        if path.is_file():
            if path.name == "model_manifest.json":
                continue
            artifacts.append(
                {
                    "kind": artifact_kind(path),
                    "path": str(path),
                    "relative_path": str(path.relative_to(output_dir)),
                    "bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                }
            )
    return artifacts


def build_manifest(report):
    return {
        "schema_version": 1,
        "model_family": "FLARE",
        "runtime": "onnx",
        "source": {
            "flare_root": report["flare_root"],
            "opset": report["opset"],
            "device": report["device"],
            "quantize": report["quantize"],
        },
        "exports": report["exports"],
        "artifacts": report["artifacts"],
    }


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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


if __name__ == "__main__":
    raise SystemExit(main())
