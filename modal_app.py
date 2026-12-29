"""lecturecut GPU worker on Modal.

What runs where:
  * process_queue  NVIDIA L4 container. Runs the normal worker
                   (`python -m lecturecut worker --once`): claims lectures from
                   the web app, downloads parts from R2, runs the pipeline,
                   uploads results, exits when the queue is empty.
  * trigger        tiny web endpoint. The web app calls it when an upload
                   finishes; it starts process_queue.
  * sweep          every 30 minutes, CPU only. Starts process_queue if the web
                   app still has queued lectures (a missed trigger, a crash).
  * check_gpu      run by hand once: is the GPU there, does NVENC work?

Setup (once):
    pip install modal
    modal setup                                   # browser login
    # Modal dashboard -> Secrets -> new secret named "lecturecut" with:
    #   LECTURECUT_APP_URL, LECTURECUT_WORKER_TOKEN,
    #   S3_BUCKET, S3_REGION, S3_ENDPOINT, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY
    modal run modal_app.py::check_gpu             # NVENC yes/no
    modal deploy modal_app.py                     # prints the trigger URL
    # Vercel env: MODAL_TRIGGER_URL = that URL, then redeploy the web app.

Models are downloaded while the image is built and baked into it, so a
container never downloads them again and processing makes no outside API
calls.
"""
from __future__ import annotations

from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
APP_DIR = "/root/app"
MAX_PARALLEL = 5            # lectures processed at the same time (cost cap)
SWEEP_MINUTES = 30          # rarer sweeps let the Neon database sleep

app = modal.App("lecturecut")
secret = modal.Secret.from_name("lecturecut")
_ignore = ["**/__pycache__", "**/*.pyc"]


def _bake_models() -> None:
    """Runs once during the image build: fetch every model into /models."""
    import os
    os.environ["LECTURECUT_MODELS"] = "/models"
    import lecturecut  # noqa: F401  (sets the model cache paths)
    from faster_whisper import WhisperModel
    from lecturecut.paths import WHISPER_DIR
    WhisperModel("large-v3", device="cpu", compute_type="int8", download_root=str(WHISPER_DIR))
    from lecturecut.events import _load_model
    _load_model("cpu")
    from ultralytics import YOLO
    from lecturecut.paths import YOLO_FILE
    if not YOLO_FILE.exists():
        YOLO("yolov8n.pt")
        Path("yolov8n.pt").replace(YOLO_FILE)


gpu_image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04", add_python="3.11")
    .env({"DEBIAN_FRONTEND": "noninteractive", "NVIDIA_DRIVER_CAPABILITIES": "compute,utility,video"})
    .apt_install("ffmpeg", "wget", "libsndfile1", "libgl1", "libglib2.0-0")
    .pip_install("torch", index_url="https://download.pytorch.org/whl/cu124")
    .pip_install_from_requirements(str(HERE / "requirements.txt"))
    .env({"LECTURECUT_MODELS": "/models", "LECTURECUT_WORK_DIR": "/tmp/lecturecut_jobs",
          "PYTHONPATH": APP_DIR})
    .add_local_dir(str(HERE / "lecturecut"), f"{APP_DIR}/lecturecut", copy=True, ignore=_ignore)
    .add_local_dir(str(HERE / "subjects"), f"{APP_DIR}/subjects", copy=True)
    .add_local_dir(str(HERE / "wordlists"), f"{APP_DIR}/wordlists", copy=True)
    .add_local_file(str(HERE / "config.yaml"), f"{APP_DIR}/config.yaml", copy=True)
    .run_function(_bake_models)
)

light_image = modal.Image.debian_slim(python_version="3.11").pip_install("fastapi[standard]", "requests")


@app.function(
    image=gpu_image, gpu="L4", cpu=4, memory=16384,
    timeout=2 * 60 * 60, max_containers=MAX_PARALLEL,
    secrets=[secret],
)
def process_queue() -> None:
    """Process lectures until the queue is empty, then exit (billing stops)."""
    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    logging.getLogger("ultralytics").setLevel(logging.ERROR)
    from lecturecut import worker
    worker.main(Path(APP_DIR) / "config.yaml", once=True)


@app.function(image=light_image, secrets=[secret])
@modal.fastapi_endpoint(method="POST")
def trigger(body: dict):
    """Called by the web app after an upload, with {"token": WORKER_TOKEN}."""
    import hmac
    import os
    from fastapi import HTTPException
    got = str(body.get("token", "")).encode()
    if not hmac.compare_digest(got, os.environ["LECTURECUT_WORKER_TOKEN"].encode()):
        raise HTTPException(status_code=401, detail="unauthorised")
    process_queue.spawn()
    return {"ok": True}


@app.function(image=light_image, secrets=[secret], schedule=modal.Period(minutes=SWEEP_MINUTES))
def sweep() -> None:
    import os
    import requests
    r = requests.get(f"{os.environ['LECTURECUT_APP_URL'].rstrip('/')}/api/worker/queue",
                     headers={"Authorization": f"Bearer {os.environ['LECTURECUT_WORKER_TOKEN']}"},
                     timeout=30)
    r.raise_for_status()
    waiting = int(r.json().get("waiting", 0))
    for _ in range(min(waiting, MAX_PARALLEL)):
        process_queue.spawn()
    print(f"waiting={waiting} started={min(waiting, MAX_PARALLEL)}")


@app.function(image=gpu_image, gpu="L4", timeout=600)
def check_gpu() -> str:
    """modal run modal_app.py::check_gpu  -  answers: GPU visible? NVENC usable?"""
    import subprocess

    def sh(cmd: str) -> str:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        return (p.stdout + p.stderr).strip()

    lines = ["GPU: " + sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader")]
    import torch
    lines.append(f"torch CUDA: {torch.cuda.is_available()}")
    lines.append("ffmpeg nvenc encoders: " + (sh("ffmpeg -hide_banner -encoders | grep nvenc") or "none"))
    test = sh("ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc=size=1920x1080:rate=25 -t 3 "
              "-c:v h264_nvenc -f null - && echo NVENC_OK")
    lines.append("NVENC encode test: " + ("WORKS" if "NVENC_OK" in test else "FAILED -> renders will use libx264 (CPU)\n" + test[-400:]))
    import ctranslate2
    lines.append(f"Whisper (ctranslate2) CUDA devices: {ctranslate2.get_cuda_device_count()}")
    report = "\n".join(lines)
    print(report)
    return report
