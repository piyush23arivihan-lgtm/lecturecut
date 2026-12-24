"""Merge raw lecture parts into one file.

Fast path: if every part shares codec/resolution/fps/sample-rate, use the concat
demuxer with `-c copy`. An 8 GB merge then takes seconds and is lossless.
Slow path: parameters differ, so normalise to a common target with NVENC.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence

from .util import ffprobe_json, require_tool, run, duration_of

log = logging.getLogger("lecturecut.merge")


def _signature(path: Path) -> tuple:
    info = ffprobe_json(path)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    a = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
    if v is None:
        raise RuntimeError(f"{path.name} has no video stream")
    return (
        v.get("codec_name"),
        v.get("width"),
        v.get("height"),
        v.get("pix_fmt"),
        v.get("r_frame_rate"),
        a.get("codec_name") if a else None,
        a.get("sample_rate") if a else None,
        a.get("channels") if a else None,
    )


def parts_are_compatible(parts: Sequence[Path]) -> bool:
    sigs = {_signature(p) for p in parts}
    if len(sigs) == 1:
        return True
    log.info("parts differ in encoding parameters; will re-encode on merge")
    return False


def _concat_list(parts: Sequence[Path], workdir: Path) -> Path:
    listing = workdir / "concat.txt"
    lines = []
    for p in parts:
        # concat demuxer needs single-quotes escaped as '\''
        safe = str(p.resolve()).replace("'", "'\\''")
        lines.append(f"file '{safe}'")
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return listing


def merge(
    parts: Sequence[Path],
    out_path: Path,
    workdir: Path,
    *,
    encoder: str = "h264_nvenc",
    cq: int = 21,
    force_reencode: bool = False,
) -> Path:
    """Concatenate `parts` in the order given. Returns `out_path`."""
    require_tool("ffmpeg")
    parts = [Path(p) for p in parts]
    missing = [p for p in parts if not p.exists()]
    if missing:
        raise FileNotFoundError(f"missing part(s): {', '.join(p.name for p in missing)}")

    if len(parts) == 1 and not force_reencode:
        log.info("single part, no merge needed")
        return parts[0]

    workdir.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    listing = _concat_list(parts, workdir)

    copy_ok = not force_reencode and parts_are_compatible(parts)
    base = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(listing)]

    if copy_ok:
        cmd = base + ["-c", "copy", "-movflags", "+faststart", str(out_path)]
        log.info("merging %d parts with stream copy", len(parts))
        try:
            run(cmd)
            return out_path
        except RuntimeError as exc:
            log.warning("stream-copy merge failed (%s); falling back to re-encode", exc)

    cmd = base + [
        "-c:v", encoder, "-preset", "p5", "-rc", "vbr", "-cq", str(cq),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(out_path),
    ]
    log.info("merging %d parts with re-encode (%s)", len(parts), encoder)
    try:
        run(cmd)
    except RuntimeError:
        log.warning("%s unavailable; retrying with libx264", encoder)
        cmd = base + [
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(cq + 2),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(out_path),
        ]
        run(cmd)
    return out_path


def discover_parts(folder: Path, pattern: str = "*.mp4") -> list[Path]:
    """Natural-sort video parts in a folder: part1, part2, ... part10 (not part1, part10, part2)."""
    import re

    def key(p: Path):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]

    return sorted(folder.glob(pattern), key=key)


def extract_audio(video: Path, out_wav: Path, *, sr: int = 16000) -> Path:
    """16 kHz mono PCM: what Whisper and PANNs both want."""
    require_tool("ffmpeg")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
        "-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(out_wav),
    ])
    return out_wav
