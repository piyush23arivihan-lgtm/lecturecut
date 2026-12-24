"""Long-pause / dead-air detection via ffmpeg's silencedetect filter.

Silence intervals do double duty: they are cut candidates on their own, and
they are the snap points the planner uses so no cut lands mid-word.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from .util import Detection, require_tool, run, duration_of

log = logging.getLogger("lecturecut.silence")

_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def find_silences(
    audio: Path,
    *,
    noise_db: float = -34.0,
    min_dur: float = 0.35,
) -> list[tuple[float, float]]:
    """All silences >= min_dur. Keep min_dur small here: short silences are the
    snap points, long ones become cuts. Filtering happens later."""
    require_tool("ffmpeg")
    proc = run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(audio),
         "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"],
        check=False,
    )
    text = (proc.stderr or "") + (proc.stdout or "")
    total = duration_of(audio)

    starts: list[float] = [float(m.group(1)) for m in _START.finditer(text)]
    ends: list[float] = [float(m.group(1)) for m in _END.finditer(text)]

    out: list[tuple[float, float]] = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else total  # trailing silence to EOF
        s = max(0.0, s)
        e = min(total, e)
        if e > s:
            out.append((s, e))
    log.info("found %d silence regions", len(out))
    return out


def long_pause_detections(
    silences: list[tuple[float, float]],
    *,
    threshold: float = 2.5,
    leave: float = 0.45,
    total: float | None = None,
    head_tail_grace: float = 0.0,
) -> list[Detection]:
    """Turn silences longer than `threshold` into cuts that leave `leave`
    seconds of breathing room, so speech does not butt straight together."""
    dets: list[Detection] = []
    for s, e in silences:
        if e - s < threshold:
            continue
        if total is not None and head_tail_grace:
            if s < head_tail_grace or e > total - head_tail_grace:
                continue
        # keep `leave/2` at each end of the pause, cut the middle
        pad = leave / 2.0
        cs, ce = s + pad, e - pad
        if ce - cs < 0.2:
            continue
        dets.append(Detection(
            start=cs, end=ce, kind="silence",
            label=f"{e - s:.1f}s pause",
            confidence=1.0, source="silencedetect",
            action="cut",
        ))
    log.info("%d long pauses over %.1fs", len(dets), threshold)
    return dets
