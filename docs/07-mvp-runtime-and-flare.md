# MVP Runtime And FLARE Matching

This is a thin implementation layer for validating the first end-to-end flow on
local GPU and Jetson.

## What This MVP Does

```text
register
  -> copy or link raw gallery image into edge state
  -> insert enrollment metadata into SQLite

match
  -> read local gallery enrollments
  -> create temporary FLARE dataset:
       image/query/probe.png
       image/gallery/<subject>__<finger>__<sample>.png
  -> run extract_VotingPose.py
  -> run extract_FDD.py
  -> parse FDD_feat_VotingPose/score_FDD.csv
  -> return ranked candidates
```

The register step does not precompute a permanent embedding. This keeps the raw
sample as source of truth and allows embeddings to be regenerated when a new
model version is selected.

## Local Commands

```bash
cd /home/linhdang/workspace2/fingerprint-edge-platform

PYTHONPATH=src python -m fingerprint_edge.cli find-pair \
  --nist-root /home/linhdang/workspace2/NIST-300-ds \
  --manifest /home/linhdang/workspace2/ufr/manifests/nist302_local/paired_local_test.csv

PYTHONPATH=src python -m fingerprint_edge.cli demo-pair \
  --state-dir /tmp/fingerprint-edge-state \
  --flare-root /home/linhdang/workspace2/infer_FLARE \
  --nist-root /home/linhdang/workspace2/NIST-300-ds \
  --manifest /home/linhdang/workspace2/ufr/manifests/nist302_local/paired_local_test.csv \
  --work-dir /tmp/fingerprint-flare-work \
  --gpu 0 \
  --reset-state
```

## Jetson Smoke Commands

After copying this repository and the two sample images to Jetson:

```bash
cd ~/fingerprint-edge-platform

PYTHON_BIN=/usr/bin/python3.8 \
STATE_DIR=~/fingerprint-edge-state \
GALLERY_IMAGE=~/fingerprint-edge-fixtures/00002313_P_500_plain_10.png \
PROBE_IMAGE=~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png \
./scripts/jetson_smoke.sh
```

If FLARE is also present on the Jetson, add:

```bash
PYTHON_BIN=~/fingerprint-edge-flare-venv/bin/python \
FLARE_ROOT=~/infer_FLARE \
GPU_ID=0 \
FLARE_NUM_WORKERS=0 \
./scripts/jetson_smoke.sh
```

The tested Jetson Nano environment used a Python 3.6 venv with NVIDIA's
JetPack 4.x PyTorch 1.10.0 wheel. Recreate it with:

```bash
./scripts/setup_jetson_flare_venv.sh
```

Sensor/runtime probe:

```bash
PYTHON_BIN=/usr/bin/python3.8 ./scripts/jetson_sensor_probe.sh
```

## Production Direction

The current FLARE integration is intentionally batch-oriented because the
available FLARE scripts are batch scripts. Production runtime should move to a
long-running model worker that loads the pose and descriptor models once,
extracts embeddings on demand, and stores model-versioned embedding artifacts.

For the single-probe/single-gallery Jetson smoke flow, the platform runs FLARE
through temporary script shims that override the original hard-coded DataLoader
worker count. `FLARE_NUM_WORKERS=0` was fastest for the current 2-image batch on
Jetson Nano; increase it later for larger gallery batches if measurement
supports that.

Equivalent direct CLI:

```bash
PYTHONPATH=src ~/fingerprint-edge-flare-venv/bin/python -m fingerprint_edge.cli match \
  --state-dir ~/fingerprint-edge-state \
  --probe-image ~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png \
  --flare-root ~/infer_FLARE \
  --python ~/fingerprint-edge-flare-venv/bin/python \
  --gpu 0 \
  --flare-num-workers 0 \
  --flare-batch-size 32
```

The service boundary should stay the same:

```text
edge-api / offline-ui
  -> recognition-runtime
  -> model-adapter: flare-fdd-votingpose
  -> local raw store + model-versioned embedding store
```
