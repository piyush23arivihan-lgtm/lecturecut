"""Presenter-presence detection: find stretches where nobody is on screen.

Frames are piped straight out of ffmpeg as raw BGR at low fps and low
resolution, so nothing hits disk. YOLOv8n scores them for class 0 (person).

Two guards matter here:
  * Slide-only / screen-recorded lectures have no presenter in frame at all.
    If a person is visible in very few frames overall, presence detection is
    disabled for that file rather than flagging the whole lecture.
  * A presenter who steps aside while still talking is teaching, not absent.
    By default an off-screen span is only cut where it also overlaps silence.
"""
from __future__ import annotations

import logging
import math
import subprocess
from pathlib import Path

import numpy as np

from .util import Detection, ffprobe_json, merge_intervals, require_tool

log = logging.getLogger("lecturecut.vision")


def _target_size(video: Path, width: int = 640) -> tuple[int, int]:
    info = ffprobe_json(video)
    v = next(s for s in info["streams"] if s.get("codec_type") == "video")
    w, h = int(v["width"]), int(v["height"])
    if w <= width:
        return (w - w % 2, h - h % 2)
    nh = int(round(h * width / w))
    return (width - width % 2, nh - nh % 2)


def _iter_frames(video: Path, fps: float, size: tuple[int, int], chunk: int = 16):
    """Yield (timestamps, frames[N,H,W,3] uint8) batches."""
    require_tool("ffmpeg")
    w, h = size
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
        "-vf", f"fps={fps},scale={w}:{h}",
        "-f", "image2pipe", "-pix_fmt", "bgr24", "-vcodec", "rawvideo", "-",
    ]
    frame_bytes = w * h * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    idx = 0
    try:
        while True:
            buf = proc.stdout.read(frame_bytes * chunk)
            if not buf:
                break
            n = len(buf) // frame_bytes
            if n == 0:
                break
            arr = np.frombuffer(buf[: n * frame_bytes], dtype=np.uint8).reshape(n, h, w, 3)
            ts = [(idx + i) / fps for i in range(n)]
            idx += n
            yield ts, arr
    finally:
        if proc.stdout:
            proc.stdout.close()
        proc.wait()


def detect_offscreen(
    video: Path,
    *,
    fps: float = 1.0,
    device: str = "cuda",
    conf: float = 0.35,
    min_gap: float = 3.0,
    pad: float = 0.5,
    presence_floor: float = 0.25,
    silences: list[tuple[float, float]] | None = None,
    require_silence: bool = True,
    activity: list[tuple[float, float]] | None = None,
) -> list[Detection]:
    """Off-screen spans. If `activity` is a list, it is filled with
    (time, share of pixels that changed since the previous frame) for every
    sampled frame, from the same decode pass - see board_work_review()."""
    try:
        from ultralytics import YOLO  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "ultralytics not installed. `pip install ultralytics` or run with --skip-vision."
        ) from exc

    from .paths import YOLO_FILE

    YOLO_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Ultralytics downloads to the given path when the file is absent, so this
    # keeps the weights inside the app folder instead of the user profile.
    model = YOLO(str(YOLO_FILE) if YOLO_FILE.exists() else "yolov8n.pt")
    if not YOLO_FILE.exists():
        try:
            import shutil
            got = Path("yolov8n.pt")
            if got.exists():
                shutil.move(str(got), YOLO_FILE)
        except OSError:
            pass
    size = _target_size(video)
    present: list[tuple[float, bool]] = []

    prev = None
    for ts, frames in _iter_frames(video, fps, size):
        if activity is not None:
            for t, f in zip(ts, frames):
                g = f[..., 1].astype(np.int16)        # green channel: cheap luma
                if prev is not None:
                    activity.append((t, float(np.mean(np.abs(g - prev) > 25))))
                prev = g
        results = model.predict(
            list(frames), conf=conf, classes=[0], device=device,
            verbose=False, imgsz=max(size),
        )
        for t, r in zip(ts, results):
            present.append((t, len(r.boxes) > 0))

    if not present:
        return []

    seen = sum(1 for _, p in present if p) / len(present)
    log.info("presenter visible in %.0f%% of %d sampled frames", seen * 100, len(present))
    if seen < presence_floor:
        log.warning(
            "presenter rarely on screen (%.0f%%) - looks like a slide-only recording; "
            "skipping presence detection", seen * 100,
        )
        return []

    # contiguous runs of absent frames
    step = 1.0 / fps
    absent = [(t, t + step) for t, p in present if not p]
    spans = [s for s in merge_intervals(absent, gap=step * 1.5) if s[1] - s[0] >= min_gap]

    if require_silence and silences:
        quiet = merge_intervals(silences, gap=0.5)
        kept: list[tuple[float, float]] = []
        for a, b in spans:
            overlap = sum(max(0.0, min(b, qb) - max(a, qa)) for qa, qb in quiet)
            if overlap >= 0.5 * (b - a):   # mostly silent while absent
                kept.append((a, b))
            else:
                log.debug("off-screen %.1f-%.1fs but still speaking; keeping", a, b)
        spans = kept

    dets = [
        Detection(
            start=max(0.0, a - pad), end=b + pad, kind="offscreen",
            label=f"{b - a:.1f}s no presenter", confidence=0.8,
            source="yolov8n", action="cut",
        )
        for a, b in spans
    ]
    log.info("%d off-screen spans", len(dets))
    return dets


def board_work_review(
    detections: list[Detection],
    activity: list[tuple[float, float]],
    *,
    threshold: float = 0.01,
    min_frac: float = 0.3,
) -> int:
    """Silent is not the same as idle. In Physics and Chemistry a teacher often
    writes a derivation or a reaction on the board without speaking. A pause
    cut whose frames keep changing (at least `min_frac` of sampled frames with
    more than `threshold` of the picture changed) is downgraded from cut to
    review, so a person decides. Returns how many were downgraded."""
    if not activity:
        return 0
    times = [t for t, _ in activity]
    import bisect
    n = 0
    for d in detections:
        if d.action != "cut" or d.kind not in ("silence", "offscreen"):
            continue
        lo, hi = bisect.bisect_left(times, d.start), bisect.bisect_right(times, d.end)
        scores = [activity[i][1] for i in range(lo, hi)]
        if not scores:
            continue
        busy = sum(1 for x in scores if x > threshold) / len(scores)
        if busy >= min_frac:
            d.action = "review"
            d.label = (d.label + " · board/screen changing").strip(" ·")
            n += 1
    log.info("board-work protection: %d pause/off-screen cuts turned into review", n)
    return n
