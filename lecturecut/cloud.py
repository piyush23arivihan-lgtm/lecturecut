"""Helpers for the GPU container image (Google Cloud Run job, or Modal).

    python -m lecturecut.cloud bake    # image build: download every model into $LECTURECUT_MODELS
    python -m lecturecut.cloud check   # on the GPU: is the GPU there, NVENC, Whisper/PANNs on CUDA?
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def bake_models() -> None:
    """Fetch Whisper large-v3, PANNs CNN14 and YOLOv8n so a container never downloads."""
    from faster_whisper import WhisperModel

    from .events import _load_model
    from .paths import WHISPER_DIR, YOLO_FILE

    WhisperModel("large-v3", device="cpu", compute_type="int8", download_root=str(WHISPER_DIR))
    _load_model("cpu")  # downloads, verifies the checksum, converts to the current format
    if not YOLO_FILE.exists():
        from ultralytics import YOLO
        YOLO("yolov8n.pt")
        YOLO_FILE.parent.mkdir(parents=True, exist_ok=True)
        Path("yolov8n.pt").replace(YOLO_FILE)


def _sh(cmd: str) -> str:
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return (p.stdout + p.stderr).strip()


def gpu_report() -> str:
    """Answers: GPU visible? NVENC usable? Whisper and PANNs really running on CUDA?"""
    lines = ["GPU: " + _sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")]
    import torch
    lines.append(f"torch {torch.__version__} CUDA: {torch.cuda.is_available()}")
    lines.append("ffmpeg: " + _sh("ffmpeg -hide_banner -version | head -1"))
    lines.append("ffmpeg nvenc encoders: " + (_sh("ffmpeg -hide_banner -encoders | grep nvenc") or "none"))
    test = _sh("ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc=size=1920x1080:rate=25 -t 3 "
               "-c:v h264_nvenc -f null - && echo NVENC_OK")
    lines.append("NVENC encode test: " + ("WORKS" if "NVENC_OK" in test
                                          else "FAILED -> renders will use libx264 (CPU)\n" + test[-400:]))
    import ctranslate2
    lines.append(f"Whisper engine (ctranslate2 {ctranslate2.__version__}) CUDA devices: "
                 f"{ctranslate2.get_cuda_device_count()}")
    try:  # really load cuBLAS/cuDNN, not just count GPUs
        import numpy as np
        from faster_whisper import WhisperModel

        from .paths import WHISPER_DIR
        m = WhisperModel("large-v3", device="cuda", compute_type="float16", download_root=str(WHISPER_DIR))
        list(m.transcribe(np.zeros(16000, dtype=np.float32))[0])
        lines.append("Whisper large-v3 on GPU: WORKS")
    except Exception as exc:
        lines.append(f"Whisper large-v3 on GPU: FAILED - {exc}")
    try:
        from .events import _load_model
        _load_model("cuda")
        lines.append("PANNs on GPU: WORKS")
    except Exception as exc:
        lines.append(f"PANNs on GPU: FAILED - {exc}")
    lines.append("scratch disk: " + _sh("df -h \"${LECTURECUT_WORK_DIR:-/tmp}\" | tail -1"))
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if argv[:1] == ["bake"]:
        bake_models()
        return 0
    if argv[:1] == ["check"]:
        print(gpu_report(), flush=True)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
