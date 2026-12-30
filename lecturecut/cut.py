"""Render the cut plan to a video.

Each keep-segment is encoded separately then concatenated. That is slower than
one giant filter_complex but far more reliable over hundreds of cuts, and it
lets every segment carry a short audio fade so joins do not click.
"""
from __future__ import annotations

import logging
from pathlib import Path

from .plan import CutPlan
from .util import ffprobe_json, require_tool, run

log = logging.getLogger("lecturecut.cut")


def _encode_segment(
    src: Path, start: float, end: float, dst: Path,
    *, encoder: str, cq: int, fade: float, extra: list[str],
) -> None:
    dur = end - start
    af = []
    if fade > 0 and dur > 2 * fade:
        af.append(f"afade=t=in:st=0:d={fade},afade=t=out:st={dur - fade:.3f}:d={fade}")
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
        "-c:v", encoder, *extra,
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-avoid_negative_ts", "make_zero", "-video_track_timescale", "90000",
    ]
    if af:
        cmd += ["-af", ",".join(af)]
    cmd += [str(dst)]
    run(cmd)


def _source_video_bitrate(src: Path) -> int:
    """Video bitrate of the source in bit/s (0 if unknown)."""
    try:
        info = ffprobe_json(src)
    except Exception:
        return 0
    for st in info.get("streams", []):
        if st.get("codec_type") == "video" and str(st.get("bit_rate", "")).isdigit():
            return int(st["bit_rate"])
    total = str(info.get("format", {}).get("bit_rate", ""))
    return int(total) if total.isdigit() else 0


def _cap_args(src: Path) -> list[str]:
    """Constant quality, but never more than 1.5x the source bitrate: re-encoding a
    phone/camera file at high quality otherwise makes it 3-4x bigger with no gain
    (and fills the worker's scratch disk)."""
    br = _source_video_bitrate(src)
    if br <= 0:
        return []
    cap = max(int(br * 1.5), 2_000_000)
    return ["-maxrate", str(cap), "-bufsize", str(cap * 2)]


def _encoder_args(encoder: str, cq: int, cap: list[str] | None = None) -> tuple[str, list[str]]:
    cap = cap or []
    if encoder.endswith("nvenc"):
        return encoder, ["-preset", "p5", "-rc", "vbr", "-cq", str(cq), "-b:v", "0", *cap]
    if encoder in ("libx264", "libx265"):
        return encoder, ["-preset", "veryfast", "-crf", str(cq), *cap]
    return encoder, []


def render(
    src: Path,
    plan: CutPlan,
    out_path: Path,
    workdir: Path,
    *,
    encoder: str = "h264_nvenc",
    cq: int = 21,
    fade: float = 0.012,
) -> Path:
    require_tool("ffmpeg")
    if not plan.cuts:
        log.info("nothing to cut; copying source through")
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
             "-c", "copy", "-movflags", "+faststart", str(out_path)])
        return out_path

    segdir = workdir / "segments"
    segdir.mkdir(parents=True, exist_ok=True)
    for old in segdir.glob("seg_*.mp4"):
        old.unlink()

    cap = _cap_args(src)
    enc, extra = _encoder_args(encoder, cq, cap)
    paths: list[Path] = []
    for i, (a, b) in enumerate(plan.keeps):
        dst = segdir / f"seg_{i:05d}.mp4"
        try:
            _encode_segment(src, a, b, dst, encoder=enc, cq=cq, fade=fade, extra=extra)
        except RuntimeError:
            if enc != "libx264":
                log.warning("%s failed on segment %d; switching to libx264", enc, i)
                enc, extra = _encoder_args("libx264", cq, cap)
                _encode_segment(src, a, b, dst, encoder=enc, cq=cq, fade=fade, extra=extra)
            else:
                raise
        paths.append(dst)
        if i % 25 == 0:
            log.info("encoded %d/%d segments", i + 1, len(plan.keeps))

    listing = workdir / "keep.txt"
    listing.write_text(
        "\n".join(f"file '{str(p.resolve())}'" for p in paths) + "\n", encoding="utf-8"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "concat", "-safe", "0", "-i", str(listing),
         "-c", "copy", "-movflags", "+faststart", str(out_path)])
    # The segments are a second full copy of the video: free that disk now
    # (a 1-hour lecture's segments run to several GB).
    for p in paths:
        p.unlink(missing_ok=True)
    listing.unlink(missing_ok=True)
    log.info("wrote %s", out_path.name)
    return out_path


def render_preview(src: Path, plan: CutPlan, out_path: Path, *, context: float = 1.5) -> Path:
    """A short reel of only the cut moments, with a little context either side.
    Fast way to sanity-check the detector before trusting a batch."""
    require_tool("ffmpeg")
    if not plan.cuts:
        return out_path
    from .util import merge_intervals

    spans = merge_intervals(
        [(max(0.0, a - context), min(plan.total, b + context)) for a, b in plan.cuts], gap=0.5
    )
    parts = []
    for i, (a, b) in enumerate(spans):
        parts.append(
            f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}];"
            f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{i}]"
        )
    joins = "".join(f"[v{i}][a{i}]" for i in range(len(spans)))
    graph = ";".join(parts) + f";{joins}concat=n={len(spans)}:v=1:a=1[v][a]"
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
        "-c:a", "aac", "-b:a", "128k", str(out_path),
    ])
    return out_path
