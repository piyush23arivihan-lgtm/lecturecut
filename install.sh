#!/usr/bin/env bash
# One-shot setup for Linux / WSL with an NVIDIA GPU.
set -euo pipefail

command -v ffmpeg >/dev/null || { echo "Install ffmpeg first (apt install ffmpeg)"; exit 1; }

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip wheel

# CUDA 12.1 build of torch - change cu121 if your driver needs another.
pip install torch --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt

echo
echo "Done. Activate with:  source .venv/bin/activate"
echo "Then:                 python -m lecturecut --help"
