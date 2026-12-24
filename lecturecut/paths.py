"""Keep every downloaded model inside the app folder.

By default each library caches somewhere different in the user profile
(~/.cache/huggingface, ~/panns_data, the ultralytics settings dir). That makes
a working install impossible to copy to another laptop. Pointing them all at
<app>/models means the whole thing is one portable folder.

This must run before torch / faster-whisper / ultralytics are imported, so it
is executed from lecturecut/__init__.py.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = Path(os.environ.get("LECTURECUT_MODELS") or (ROOT / "models"))

WHISPER_DIR = MODELS / "whisper"
PANNS_FILE = MODELS / "panns" / "Cnn14_mAP=0.431.pth"
YOLO_FILE = MODELS / "yolo" / "yolov8n.pt"


BIN = ROOT / "bin"


def _use_bundled_tools() -> None:
    """An offline kit ships ffmpeg/ffprobe in bin/. Put it first on PATH so the
    laptop needs no separate ffmpeg install."""
    if BIN.is_dir():
        current = os.environ.get("PATH", "")
        if str(BIN) not in current:
            os.environ["PATH"] = str(BIN) + os.pathsep + current


def configure() -> None:
    _use_bundled_tools()
    for d in (MODELS, WHISPER_DIR, PANNS_FILE.parent, YOLO_FILE.parent):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            return          # read-only location; fall back to library defaults

    env = {
        "HF_HOME": str(MODELS / "huggingface"),
        "HUGGINGFACE_HUB_CACHE": str(MODELS / "huggingface" / "hub"),
        "TORCH_HOME": str(MODELS / "torch"),
        "YOLO_CONFIG_DIR": str(MODELS / "ultralytics"),
        # panns_inference reads os.environ['HOME'] directly and raises KeyError
        # on Windows, which has USERPROFILE instead. Set it defensively; we also
        # pass an explicit checkpoint path, so this is belt and braces.
        "HOME": os.environ.get("HOME") or os.environ.get("USERPROFILE") or str(MODELS),
    }
    for k, v in env.items():
        os.environ.setdefault(k, v) if k == "HOME" else os.environ.update({k: v})


def describe() -> dict:
    """What is already downloaded - used by the kit builder and the UI."""
    def size(p: Path) -> int:
        if p.is_file():
            return p.stat().st_size
        if p.is_dir():
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        return 0

    return {
        "models_dir": str(MODELS),
        "whisper_mb": round(size(MODELS / "huggingface") / 1e6, 1),
        "panns_mb": round(size(PANNS_FILE) / 1e6, 1),
        "yolo_mb": round(size(YOLO_FILE) / 1e6, 1),
        "total_mb": round(size(MODELS) / 1e6, 1),
    }
