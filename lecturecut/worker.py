"""GPU worker for the web app.

The web app (Vercel) only takes uploads and shows results; the heavy pipeline
runs here, on any machine with a GPU. The worker asks the web app for work, so
it needs no public IP and can sit behind an office firewall:

    analyse: claim -> download parts -> process() (no render) -> browser proxy
             -> upload plan, transcript, preview -> lecture waits for review
    render:  claim -> download source -> cut only the user-approved spans
             -> upload edited video + edited subtitles -> done

Environment:
    LECTURECUT_APP_URL      https://your-app.vercel.app
    LECTURECUT_WORKER_TOKEN same value as WORKER_TOKEN in the web app
    S3_BUCKET, S3_REGION, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY
    S3_ENDPOINT             only for R2 / MinIO (leave unset for AWS)
    LECTURECUT_WORK_DIR     scratch space (default ./worker_jobs)
    LECTURECUT_KEEP_WORK=1  keep job folders after upload (debugging)

Run:  python -m lecturecut worker [-c config.yaml] [--once]
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import socket
import threading
import time
from pathlib import Path

from .config import load_config
from .pipeline import Job, process
from .util import ffprobe_json, require_tool, run

log = logging.getLogger("lecturecut.worker")

POLL_SECONDS = 20
HEARTBEAT_SECONDS = 60
LOG_FLUSH_SECONDS = 5


class LogShipper(logging.Handler):
    """Collects the pipeline's INFO+ log lines and posts them to the web app in
    small batches, so the lecture page can show what the worker is doing."""

    def __init__(self, api: "Api", jid: str) -> None:
        super().__init__(level=logging.INFO)
        self.api, self.jid = api, jid
        self.buf: list[dict] = []
        self._buf_lock = threading.Lock()   # not "lock": Handler.handle() already holds that one

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage().replace(f"[{self.jid}] ", "")
        except Exception:
            return
        with self._buf_lock:
            if len(self.buf) < 200:
                self.buf.append({"level": record.levelname.lower(), "msg": msg[:400],
                                 "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created))})

    def flush_now(self) -> None:
        with self._buf_lock:
            lines, self.buf = self.buf, []
        if lines:
            try:
                self.api.post(f"/api/worker/jobs/{self.jid}", {"type": "log", "lines": lines})
            except Exception:
                pass


class Api:
    def __init__(self, base: str, token: str) -> None:
        import requests
        self.base = base.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {token}"})

    def post(self, path: str, body: dict) -> dict | None:
        r = self.s.post(f"{self.base}{path}", json=body, timeout=60)
        if r.status_code == 204:
            return None
        r.raise_for_status()
        return r.json() if r.content else None


def _s3():
    import boto3
    return boto3.client(
        "s3",
        region_name=os.environ.get("S3_REGION", "auto"),
        endpoint_url=os.environ.get("S3_ENDPOINT") or None,
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
    )


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:60] or "lecture"


def job_config(base: dict, opts: dict) -> dict:
    """Per-lecture options chosen in the web form, on top of the worker's config.
    The subject profile goes first, so a setting the user chose still wins."""
    from . import subjects
    cfg = subjects.apply(json.loads(json.dumps(base)), opts.get("subject") or None)
    if opts.get("pause") is not None:
        cfg["silence"]["threshold"] = float(opts["pause"])
    if opts.get("noiseDb") is not None:
        cfg["silence"]["noise_db"] = float(opts["noiseDb"])
    if opts.get("model"):
        cfg["transcribe"]["model"] = str(opts["model"])
    if opts.get("language"):
        cfg["transcribe"]["language"] = str(opts["language"])
    if opts.get("cutFillers"):
        cfg["words"]["filler_action"] = "cut"
    if opts.get("maxRemoved") is not None:
        cfg["plan"]["max_removed_pct"] = float(opts["maxRemoved"])
    if opts.get("retakes") is False:
        cfg.setdefault("retakes", {})["enabled"] = False
    return cfg


def _browser_ready(src: Path) -> bool:
    """True when the file already plays in every browser: H.264 (8-bit 4:2:0) video
    with AAC or no audio. Then the preview is a quick copy, not a re-encode."""
    try:
        info = ffprobe_json(src)
    except Exception:
        return False
    v = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    return (len(v) == 1 and v[0].get("codec_name") == "h264" and v[0].get("pix_fmt") == "yuv420p"
            and all(x.get("codec_name") == "aac" for x in a))


def make_proxy(src: Path, out: Path, encoder: str) -> Path:
    """Browser preview of the raw lecture: H.264 + AAC with faststart. Raw camera
    files (HEVC .mov, pcm audio, .MTS) mostly do not play in a browser; files that
    already do are only remuxed (seconds instead of a full re-encode)."""
    require_tool("ffmpeg")
    base = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    if _browser_ready(src):
        log.info("source already plays in browsers; preview is a stream copy")
        run([*base, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-movflags", "+faststart", str(out)])
        return out
    venc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "28"] if "nvenc" in encoder \
        else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28"]
    cmd = [*base, "-vf", "scale=-2:720,format=yuv420p", *venc, "-c:a", "aac", "-b:a", "96k", "-ac", "1",
           "-movflags", "+faststart", str(out)]
    try:
        run(cmd)
    except RuntimeError as exc:
        if "nvenc" not in encoder:
            raise
        log.warning("nvenc proxy failed, retrying with libx264: %s", str(exc)[-600:])
        return make_proxy(src, out, "libx264")
    return out


TYPES = {".mp4": "video/mp4", ".json": "application/json", ".html": "text/html", ".csv": "text/csv",
         ".edl": "text/plain", ".srt": "text/plain", ".txt": "text/plain", ".md": "text/markdown"}


def _upload(s3, bucket: str, jid: str, files: dict[str, Path], progress) -> dict[str, str]:
    progress({"stage": "upload", "label": "Uploading results", "status": "running"}, force=True)
    prefix = f"lectures/{jid}/out/"
    outputs: dict[str, str] = {}
    for kind, path in files.items():
        if path.exists():
            key = prefix + path.name
            s3.upload_file(str(path), bucket, key,
                           ExtraArgs={"ContentType": TYPES.get(path.suffix, "application/octet-stream")})
            outputs[kind] = key
    return outputs


def _download_parts(job: dict, s3, bucket: str, src_dir: Path, progress) -> list[Path]:
    parts: list[Path] = []
    for i, key in enumerate(job["parts"]):
        dest = src_dir / f"{i:02d}_{_safe(Path(key).name)}"
        progress({"stage": "download", "label": f"Downloading part {i + 1} of {len(job['parts'])}",
                  "status": "running"}, force=True)
        if not dest.exists():
            s3.download_file(bucket, key, str(dest))
        parts.append(dest)
    return parts


def _analyse(job: dict, s3, bucket: str, cfg: dict, work: Path, name: str, progress) -> dict:
    """Step 1: find what could be cut, transcribe, make the preview. No video is
    rendered here: every cut waits for the user's approval in the web app."""
    src_dir, out_dir = work / "src", work / "out"
    parts = _download_parts(job, s3, bucket, src_dir, progress)
    cfg["render"]["enabled"] = False
    summary = process(Job(name=name, parts=parts, outdir=out_dir), cfg, on_event=progress)

    jwork = out_dir / ".work" / name
    state = json.loads((jwork / "state.json").read_text(encoding="utf-8"))
    merged = Path(state["files"]["merged"])
    progress({"stage": "proxy", "label": "Making the browser preview", "status": "running"}, force=True)
    proxy = make_proxy(merged, work / "proxy.mp4", cfg["encoder"])

    files = {
        "proxy": proxy,
        "plan": out_dir / f"{name}_plan.json",
        "report": out_dir / f"{name}_report.html",
        "flags_csv": out_dir / f"{name}_flags.csv",
        "markers_csv": out_dir / f"{name}_markers.csv",
        "edl": out_dir / f"{name}.edl",
        "srt": out_dir / f"{name}.srt",
        "transcript_txt": out_dir / f"{name}_transcript.txt",
        "transcript": out_dir / f"{name}_transcript.json",
        "words": jwork / "transcript.json",
        "concepts": out_dir / f"{name}_concept_review.md",
        "claims": out_dir / f"{name}_claims.json",
    }
    if len(parts) > 1:
        # The render step must not re-join the parts: keep the joined source.
        files["source"] = merged.rename(merged.with_name(f"{name}_source.mp4"))
    if files["words"].exists():
        files["words"] = files["words"].rename(files["words"].with_name(f"{name}_words.json"))
    summary.pop("outputs", None)
    return {"summary": summary, "outputs": _upload(s3, bucket, job["id"], files, progress)}


def _render(job: dict, s3, bucket: str, cfg: dict, work: Path, name: str, progress) -> dict:
    """Step 2: cut exactly the spans the user approved, nothing else."""
    from . import cut, report, transcribe
    from .plan import plan_from_cuts
    from .util import duration_of

    outputs = job.get("outputs") or {}
    src_dir, out_dir = work / "src", work / "out"
    src_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    if outputs.get("source"):
        progress({"stage": "download", "label": "Downloading the lecture", "status": "running"}, force=True)
        src = src_dir / "source.mp4"
        s3.download_file(bucket, outputs["source"], str(src))
    else:
        src = _download_parts(job, s3, bucket, src_dir, progress)[0]

    cuts = [(float(a), float(b)) for a, b in (job.get("render_cuts") or [])]
    plan = plan_from_cuts(cuts, total=duration_of(src), min_keep=cfg["plan"]["min_keep"])
    edited = out_dir / f"{name}_edited.mp4"
    progress({"stage": "render", "label": f"Making the edited video ({len(plan.cuts)} cuts)", "status": "running"},
             force=True)
    cut.render(src, plan, edited, work, encoder=cfg["encoder"], cq=cfg["cq"], fade=cfg["render"]["fade"])

    files = {"edited": edited}
    report.write_edl(plan, out_dir / f"{name}_final.edl", title=name, fps=cfg["report"]["fps"])
    files["final_edl"] = out_dir / f"{name}_final.edl"
    if outputs.get("words"):
        words = work / "words.json"
        s3.download_file(bucket, outputs["words"], str(words))
        segs = transcribe.to_edited_timeline(transcribe.load(words), plan.cuts)
        transcribe.write_srt(segs, out_dir / f"{name}_edited.srt")
        transcribe.write_txt(segs, out_dir / f"{name}_edited_transcript.txt", title=f"{name} (edited)")
        files["edited_srt"] = out_dir / f"{name}_edited.srt"
        files["edited_txt"] = out_dir / f"{name}_edited_transcript.txt"
    final = {
        "cuts": len(plan.cuts),
        "removed_seconds": round(plan.removed, 2),
        "kept_seconds": round(plan.kept, 2),
        "removed_pct": round(100.0 * plan.removed / plan.total, 2) if plan.total else 0.0,
    }
    return {"final": final, "outputs": _upload(s3, bucket, job["id"], files, progress)}



def run_job(api: Api, s3, bucket: str, job: dict, base_cfg: dict, work_root: Path) -> None:
    jid = job["id"]
    name = _safe(job.get("name") or jid)
    work = work_root / jid
    src_dir = work / "src"
    out_dir = work / "out"
    src_dir.mkdir(parents=True, exist_ok=True)

    last = {"t": 0.0}

    def progress(ev: dict, force: bool = False) -> None:
        now = time.time()
        if not force and now - last["t"] < 3 and ev.get("status") == "running":
            return
        last["t"] = now
        try:
            api.post(f"/api/worker/jobs/{jid}", {"type": "progress", "event": ev})
        except Exception as exc:                       # progress is best effort
            log.debug("progress post failed: %s", exc)

    stop = threading.Event()
    shipper = LogShipper(api, jid)
    logging.getLogger("lecturecut").addHandler(shipper)

    def heartbeat() -> None:
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                api.post(f"/api/worker/jobs/{jid}", {"type": "heartbeat"})
            except Exception:
                pass

    def ship() -> None:
        while not stop.wait(LOG_FLUSH_SECONDS):
            shipper.flush_now()
    threading.Thread(target=heartbeat, daemon=True).start()
    threading.Thread(target=ship, daemon=True).start()

    try:
        cfg = job_config(base_cfg, job.get("options") or {})
        if job.get("job") == "render":
            result = _render(job, s3, bucket, cfg, work, name, progress)
        else:
            result = _analyse(job, s3, bucket, cfg, work, name, progress)
        shipper.flush_now()
        api.post(f"/api/worker/jobs/{jid}", {"type": "done", "job": job.get("job") or "analyse", **result})
        log.info("[%s] done", jid)
    except Exception as exc:
        log.exception("[%s] failed", jid)
        shipper.flush_now()
        try:
            api.post(f"/api/worker/jobs/{jid}", {"type": "failed", "error": str(exc)[:2000]})
        except Exception:
            pass
    finally:
        stop.set()
        shipper.flush_now()
        logging.getLogger("lecturecut").removeHandler(shipper)
        if os.environ.get("LECTURECUT_KEEP_WORK") != "1":
            shutil.rmtree(work, ignore_errors=True)


def main(config: Path | None = None, once: bool = False, max_jobs: int = 0) -> int:
    """Poll for lectures. once: exit when the queue is empty. max_jobs > 0: exit after
    that many lectures (Cloud Run: one lecture per execution, within the 1-hour GA limit)."""
    base = os.environ.get("LECTURECUT_APP_URL")
    token = os.environ.get("LECTURECUT_WORKER_TOKEN")
    bucket = os.environ.get("S3_BUCKET")
    missing = [n for n, v in (("LECTURECUT_APP_URL", base), ("LECTURECUT_WORKER_TOKEN", token),
                              ("S3_BUCKET", bucket), ("S3_ACCESS_KEY_ID", os.environ.get("S3_ACCESS_KEY_ID")),
                              ("S3_SECRET_ACCESS_KEY", os.environ.get("S3_SECRET_ACCESS_KEY"))) if not v]
    if missing:
        raise SystemExit("worker needs these environment variables: " + ", ".join(missing))
    api, s3 = Api(base, token), _s3()
    work_root = Path(os.environ.get("LECTURECUT_WORK_DIR") or "worker_jobs").resolve()
    base_cfg = load_config(config)
    me = socket.gethostname()
    log.info("worker %s polling %s", me, base)
    done = 0
    while True:
        if max_jobs and done >= max_jobs:
            return 0
        try:
            job = api.post("/api/worker/claim", {"worker": me})
        except Exception as exc:
            log.warning("claim failed: %s", exc)
            job = None
        if job:
            log.info("claimed %s (%s)", job["id"], job.get("name"))
            run_job(api, s3, bucket, job, base_cfg, work_root)
            done += 1
            continue
        if once:
            return 0
        time.sleep(POLL_SECONDS)
