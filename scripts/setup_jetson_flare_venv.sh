#!/usr/bin/env bash
set -euo pipefail

VENV="${VENV:-$HOME/fingerprint-edge-flare-venv}"
TORCH_WHEEL="${TORCH_WHEEL:-$HOME/torch-1.10.0-cp36-cp36m-linux_aarch64.whl}"
TORCH_URL="${TORCH_URL:-https://nvidia.box.com/shared/static/fjtbno0vpo676a25cgvuqc1wty0fkkg6.whl}"

if [[ ! -x "${VENV}/bin/python" ]]; then
  python3 -m venv --system-site-packages "${VENV}"
fi

"${VENV}/bin/python" -m pip install --upgrade "pip<22" "setuptools<60" wheel
"${VENV}/bin/python" -m pip install \
  "Cython<3" \
  "dataclasses==0.8" \
  "easydict==1.10" \
  future \
  "tqdm==4.64.1" \
  "typing_extensions==4.1.1"

if [[ ! -f "${TORCH_WHEEL}" ]]; then
  wget -O "${TORCH_WHEEL}" "${TORCH_URL}"
fi

"${VENV}/bin/python" -m pip install --no-deps "${TORCH_WHEEL}"

"${VENV}/bin/python" - <<'PY'
import torch

print("torch", torch.__version__)
print("cuda", torch.cuda.is_available())
print("cuda_version", torch.version.cuda)
print("cudnn", torch.backends.cudnn.version())
PY
