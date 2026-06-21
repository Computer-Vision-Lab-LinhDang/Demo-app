#!/usr/bin/env python3
import argparse
import json
import time
from pathlib import Path

import numpy as np


IMAGE_SUFFIXES = {".bmp", ".jpg", ".jpeg", ".png", ".pgm", ".tif", ".tiff", ".wsq"}


def main():
    parser = argparse.ArgumentParser(description="Static QDQ INT8 quantization for exported FLARE ONNX models.")
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--calibration-dir", required=True, type=Path)
    parser.add_argument("--model", choices=("all", "fdd", "pose-head"), default="all")
    parser.add_argument("--samples", default=128, type=int)
    parser.add_argument("--activation-type", choices=("qint8", "quint8"), default="qint8")
    parser.add_argument("--weight-type", choices=("qint8", "quint8"), default="qint8")
    args = parser.parse_args()

    artifact_dir = args.artifact_dir.expanduser().resolve()
    calibration_dir = args.calibration_dir.expanduser().resolve()
    image_paths = list_images(calibration_dir, args.samples)
    if not image_paths:
        raise SystemExit("No calibration images found in {}".format(calibration_dir))

    jobs = []
    if args.model in ("all", "fdd"):
        jobs.append(
            {
                "name": "flare_fdd_embedding",
                "input_name": "image",
                "height": 256,
                "width": 256,
                "mode": "fdd",
            }
        )
    if args.model in ("all", "pose-head"):
        jobs.append(
            {
                "name": "flare_votingpose_head",
                "input_name": "texture_image",
                "height": 512,
                "width": 512,
                "mode": "pose",
            }
        )

    report = {
        "artifact_dir": str(artifact_dir),
        "calibration_dir": str(calibration_dir),
        "calibration_images": [str(path) for path in image_paths],
        "samples": len(image_paths),
        "jobs": [],
    }
    for job in jobs:
        report["jobs"].append(quantize_job(artifact_dir, image_paths, job, args.activation_type, args.weight_type))

    report_path = artifact_dir / "static_int8_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def quantize_job(artifact_dir, image_paths, job, activation_type, weight_type):
    from onnxruntime.quantization import CalibrationMethod, QuantFormat, QuantType, quantize_static

    input_path = artifact_dir / "{}.onnx".format(job["name"])
    output_path = artifact_dir / "{}.static_int8.onnx".format(job["name"])
    if not input_path.is_file():
        return {
            "name": job["name"],
            "status": "missing_input",
            "input": str(input_path),
            "output": str(output_path),
        }

    started = time.time()
    reader = make_calibration_reader(
        image_paths=image_paths,
        input_name=job["input_name"],
        height=job["height"],
        width=job["width"],
        mode=job["mode"],
    )
    quantize_static(
        model_input=str(input_path),
        model_output=str(output_path),
        calibration_data_reader=reader,
        quant_format=QuantFormat.QDQ,
        activation_type=parse_quant_type(activation_type),
        weight_type=parse_quant_type(weight_type),
        calibrate_method=CalibrationMethod.MinMax,
        per_channel=True,
    )
    return {
        "name": job["name"],
        "status": "ok",
        "input": str(input_path),
        "output": str(output_path),
        "bytes": output_path.stat().st_size,
        "seconds": time.time() - started,
        "activation_type": activation_type,
        "weight_type": weight_type,
        "quant_format": "QDQ",
    }


def make_calibration_reader(image_paths, input_name, height, width, mode):
    from onnxruntime.quantization import CalibrationDataReader

    class ImageCalibrationReader(CalibrationDataReader):
        def __init__(self):
            self.image_paths = list(image_paths)
            self.input_name = input_name
            self.height = int(height)
            self.width = int(width)
            self.mode = mode
            self.index = 0

        def get_next(self):
            if self.index >= len(self.image_paths):
                return None
            path = self.image_paths[self.index]
            self.index += 1
            return {self.input_name: preprocess_image(path, self.height, self.width, self.mode)}

    return ImageCalibrationReader()


def parse_quant_type(value):
    from onnxruntime.quantization import QuantType

    if value == "qint8":
        return QuantType.QInt8
    if value == "quint8":
        return QuantType.QUInt8
    raise ValueError("unsupported quant type: {}".format(value))


def list_images(root, limit):
    root = root.expanduser().resolve()
    paths = [
        path
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return paths[: int(limit)]


def preprocess_image(path, height, width, mode):
    image = read_grayscale(path)
    image = resize_nearest(image, height, width).astype(np.float32)
    if mode == "fdd":
        image = (image - 127.5) / 127.5
    return image.reshape(1, 1, height, width).astype(np.float32)


def read_grayscale(path):
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Pillow is required for calibration image loading") from exc
    return np.asarray(Image.open(str(path)).convert("L"), dtype=np.uint8)


def resize_nearest(image, height, width):
    try:
        from PIL import Image

        pil = Image.fromarray(image, mode="L")
        pil = pil.resize((int(width), int(height)), Image.BILINEAR)
        return np.asarray(pil, dtype=np.uint8)
    except ImportError:
        y_idx = np.linspace(0, image.shape[0] - 1, int(height)).astype(np.int64)
        x_idx = np.linspace(0, image.shape[1] - 1, int(width)).astype(np.int64)
        return image[y_idx][:, x_idx]


if __name__ == "__main__":
    raise SystemExit(main())
