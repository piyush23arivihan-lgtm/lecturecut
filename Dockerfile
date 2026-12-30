# lecturecut GPU worker image for Google Cloud Run jobs (NVIDIA L4).
# Built by Cloud Build (cloudbuild.yaml); see web/README.md section 5.
#
# Versions: latest stable everywhere, checked 2026-12-29.
#   Python 3.14   newest version every dependency has wheels for (onnxruntime has no 3.15 build)
#   PyTorch       latest stable from its CUDA 13.2 index; Cloud Run's driver 580 (CUDA 13.0)
#                 runs it through CUDA minor-version compatibility
#   ctranslate2   (Whisper engine) still links CUDA 12 cuBLAS + cuDNN 9: pip packages below
#   FFmpeg 9.1    static build with NVENC compiled in
# The NVIDIA driver itself is mounted by Cloud Run at /usr/local/nvidia.
FROM python:3.14-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,video \
    PATH=/usr/local/nvidia/bin:$PATH

RUN apt-get update \
 && apt-get install -y --no-install-recommends wget ca-certificates xz-utils libsndfile1 libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

ARG FFMPEG_URL=https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz
RUN wget -q "$FFMPEG_URL" -O /tmp/ffmpeg.tar.xz \
 && tar -xJf /tmp/ffmpeg.tar.xz -C /opt && rm /tmp/ffmpeg.tar.xz \
 && ln -sf /opt/ffmpeg-*/bin/ffmpeg /usr/local/bin/ffmpeg \
 && ln -sf /opt/ffmpeg-*/bin/ffprobe /usr/local/bin/ffprobe \
 && ffmpeg -hide_banner -version | head -1

RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cu132

COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt \
 && pip install nvidia-cublas-cu12 nvidia-cudnn-cu12 \
 && python -c "import glob; open('/etc/ld.so.conf.d/nvidia-pip.conf','w').write('\n'.join(sorted(glob.glob('/usr/local/lib/python3.14/site-packages/nvidia/**/lib', recursive=True)))+'\n')" \
 && ldconfig

ENV LECTURECUT_MODELS=/models \
    LECTURECUT_WORK_DIR=/work \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1
WORKDIR /app

# Models first (big, rarely change). Only the files the download needs are copied
# here, so ordinary code edits reuse this layer instead of re-downloading ~4 GB.
COPY lecturecut/__init__.py lecturecut/paths.py lecturecut/util.py lecturecut/events.py lecturecut/cloud.py /app/lecturecut/
RUN python -m lecturecut.cloud bake

COPY lecturecut/ /app/lecturecut/
COPY subjects/ /app/subjects/
COPY wordlists/ /app/wordlists/
COPY config.yaml /app/config.yaml

# Models are baked in above: never contact Hugging Face at run time.
ENV HF_HUB_OFFLINE=1

# Default: process one lecture (or none if the queue is empty), then exit so billing stops.
# One per execution keeps each run inside Cloud Run's 1-hour GA limit for GPU jobs;
# the web app starts one execution per waiting lecture.
CMD ["python", "-m", "lecturecut", "worker", "--config", "/app/config.yaml", "--once", "--max-jobs", "1"]
