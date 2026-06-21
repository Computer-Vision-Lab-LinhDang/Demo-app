# Model Export And Quantization

## FLARE Export Status

Exported artifact directory:

```text
/home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0
```

Artifacts:

```text
flare_votingpose_head.onnx
flare_votingpose_head.dynamic_int8.onnx
flare_fdd_embedding.onnx
flare_fdd_embedding.dynamic_int8.onnx
export_report.json
model_manifest.json
```

The exported FLARE components are:

```text
VotingPose head
  input:  texture_image [N, 1, 512, 512]
  output: pixels_out    [N, 134, 128, 128]

FDD embedding
  input:  image   [N, 1, 256, 256]
  output: feature [N, 3072]
  output: mask    [N, 256]
```

The full VotingPose post-processing path still uses Python because dense Hough
voting contains tensor operations that should be kept as explicit runtime
post-processing for now.

## Commands

```bash
cd /home/linhdang/workspace2/fingerprint-edge-platform

python scripts/export_flare_onnx.py \
  --flare-root /home/linhdang/workspace2/infer_FLARE \
  --output-dir /home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0 \
  --model all \
  --device cpu \
  --opset 17 \
  --check \
  --quantize dynamic
```

Validation:

```bash
python - <<'PY'
from pathlib import Path
import onnx

for path in sorted(Path("/home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0").glob("*.onnx")):
    model = onnx.load(str(path))
    onnx.checker.check_model(model)
    print(path.name, "ok", len(model.graph.node), "nodes")
PY
```

## Quantization Notes

`*.dynamic_int8.onnx` uses ONNX Runtime dynamic weight quantization. It is useful
for size reduction and CPU-oriented tests, but it is not the preferred TensorRT
INT8 deployment path.

For Jetson/TensorRT:

```text
FP16 engine:
  build from the float ONNX files with trtexec --fp16

INT8 engine:
  build from static QDQ INT8 ONNX or a TensorRT calibration cache;
  do not treat dynamic-int8 ONNX as the final TensorRT INT8 artifact.
```

Production packaging should publish:

```text
raw ONNX
quantized ONNX when useful
TensorRT engine per Jetson SKU
calibration manifest/cache for INT8
model_manifest.json
latency and accuracy report
```

## Jetson TensorRT Build

The exported float ONNX files were copied to:

```text
/home/binhan1/fingerprint-edge-artifacts/flare-onnx-v0
```

Jetson TensorRT:

```text
TensorRT 8.2.1
CUDA 10.2
device NVIDIA Tegra X1
```

FP16 build command:

```bash
cd ~/fingerprint-edge-platform
ARTIFACT_DIR=~/fingerprint-edge-artifacts/flare-onnx-v0 \
PRECISION=fp16 \
./scripts/build_flare_trt_engines.sh
```

Static INT8 quantization requires representative fingerprint images and an
environment with ONNX Runtime quantization installed. Run this on the server or
dev machine, then copy the generated `*.static_int8.onnx` files to Jetson. Use
registered raw samples or a held-out calibration folder that matches the sensor
domain:

```bash
cd ~/fingerprint-edge-platform

python3 scripts/quantize_flare_onnx_static.py \
  --artifact-dir /path/to/fingerprint-edge-artifacts/flare-onnx-v0 \
  --calibration-dir /path/to/calibration/raw_samples \
  --model all \
  --samples 128
```

Then copy the static INT8 ONNX files into
`~/fingerprint-edge-artifacts/flare-onnx-v0` on Jetson and build TensorRT
engines there:

```bash
ARTIFACT_DIR=~/fingerprint-edge-artifacts/flare-onnx-v0 \
PRECISION=int8 \
./scripts/build_flare_trt_engines.sh
```

The build script refuses INT8 when neither `*.static_int8.onnx` nor a matching
`calibration/*.calib.cache` exists. This prevents accidentally publishing an
INT8 engine without valid calibration.

Verified engines:

```text
flare_fdd_embedding.fp16.engine
  bytes: 221690164
  sha256: e91a3e56b319a25fb9b619d21096da4feb3370f30803e68c4241154e1ad4cd57
  build time: 401.63s
  TensorRT latency: mean 108.23ms, p99 114.21ms

flare_votingpose_head.fp16.engine
  bytes: 71998649
  sha256: f1c40ac71555ba0a081ff0f886372137d5382b2286cb37dc10dd84999b2d54db
  build time: 571.56s
  TensorRT latency: mean 95.07ms, p99 96.25ms
```

These are kernel-level random-input `trtexec` timings. End-to-end fingerprint
latency still includes image preprocessing, pose post-processing, enhancement,
PAD, database/index lookup, and data movement.

Refresh and validate the artifact manifest after engine build:

```bash
PYTHONPATH=src python -m fingerprint_edge.cli artifact-refresh \
  --artifact-dir /home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0

PYTHONPATH=src python -m fingerprint_edge.cli artifact-list \
  --artifact-dir /home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0

PYTHONPATH=src python -m fingerprint_edge.cli artifact-validate \
  --artifact-dir /home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0
```

Benchmark deployed TensorRT engines:

```bash
PYTHONPATH=src python -m fingerprint_edge.cli artifact-benchmark \
  --artifact-dir /home/linhdang/workspace2/fingerprint-edge-artifacts/flare-onnx-v0 \
  --trtexec /usr/src/tensorrt/bin/trtexec \
  --duration-seconds 1 \
  --warm-up-ms 100 \
  --iterations 3
```

Latest Jetson benchmark via `artifact-benchmark` on 2026-06-14:

```text
flare_fdd_embedding.fp16.engine
  latency_mean=107.504ms
  latency_p99=113.561ms
  gpu_compute_mean=107.475ms
  throughput=9.30112 qps

flare_votingpose_head.fp16.engine
  latency_mean=95.3159ms
  latency_p99=95.7537ms
  gpu_compute_mean=94.3737ms
  throughput=10.4641 qps
```

The current manifest tracks FP16 artifacts and will also include static INT8
artifacts after quantization:

```text
2 TensorRT FP16 engines
2 TensorRT INT8 engines when built
2 float ONNX models
2 dynamic-int8 ONNX models
2 static QDQ INT8 ONNX models when calibrated
1 export report
1 static INT8 report when calibrated
```
