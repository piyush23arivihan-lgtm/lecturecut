"""Shared helpers: ffmpeg shelling, time formatting, interval math."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Iterable, Sequence

log = logging.getLogger("lecturecut")


class ToolMissing(RuntimeError):
    pass


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise ToolMissing(
            f"`{name}` not found on PATH. Install ffmpeg (which ships ffprobe) and retry."
        )
    return path


def run(cmd: Sequence[str], *, capture: bool = True, check: bool = True) -> subprocess.CompletedProcess:
    log.debug("exec: %s", " ".join(str(c) for c in cmd))
    proc = subprocess.run(
        [str(c) for c in cmd],
        capture_output=capture,
        text=True,
        errors="replace",
    )
    if check and proc.returncode != 0:
        tail = (proc.stderr or "")[-2000:]
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(map(str, cmd[:4]))} ...\n{tail}")
    return proc


def ffprobe_json(path: Path) -> dict:
    require_tool("ffprobe")
    proc = run([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    return json.loads(proc.stdout)


def duration_of(path: Path) -> float:
    info = ffprobe_json(path)
    fmt = info.get("format", {})
    if fmt.get("duration"):
        return float(fmt["duration"])
    for st in info.get("streams", []):
        if st.get("duration"):
            return float(st["duration"])
    raise RuntimeError(f"could not determine duration of {path}")


def hhmmss(seconds: float, *, millis: bool = True) -> str:
    if seconds < 0:
        seconds = 0.0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if millis:
        return f"{h:02d}:{m:02d}:{s:06.3f}"
    return f"{h:02d}:{m:02d}:{int(s):02d}"


def timecode(seconds: float, fps: float) -> str:
    """CMX3600-style non-drop timecode."""
    total = int(round(seconds * fps))
    f = total % int(round(fps))
    total //= int(round(fps))
    s, m, h = total % 60, (total // 60) % 60, total // 3600
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


# ---------------------------------------------------------------- intervals

@dataclass
class Detection:
    """One thing worth cutting or at least looking at."""
    start: float
    end: float
    kind: str                 # silence | sneeze | cough | drink | filler | profanity | offscreen
    label: str = ""           # human-readable detail, e.g. the matched word
    confidence: float = 1.0
    source: str = ""          # which detector produced it
    text: str = ""            # surrounding transcript, for the report
    action: str = "cut"       # cut | review

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["duration"] = round(self.duration, 3)
        return d


def merge_intervals(items: Iterable[tuple[float, float]], gap: float = 0.0) -> list[tuple[float, float]]:
    """Union of intervals; merges those separated by <= gap."""
    xs = sorted((a, b) for a, b in items if b > a)
    if not xs:
        return []
    out = [list(xs[0])]
    for a, b in xs[1:]:
        if a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def invert_intervals(cuts: Sequence[tuple[float, float]], total: float) -> list[tuple[float, float]]:
    """Complement of `cuts` within [0, total] -> the segments we keep."""
    keeps: list[tuple[float, float]] = []
    cursor = 0.0
    for a, b in merge_intervals(cuts):
        a = max(0.0, min(a, total))
        b = max(0.0, min(b, total))
        if a > cursor:
            keeps.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < total:
        keeps.append((cursor, total))
    return [(a, b) for a, b in keeps if b - a > 1e-6]
