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


CAP_FACTOR = 1.1          # peak allowed over the source's average bitrate
MIN_TARGET = 1_500_000    # never starve a low-bitrate source below this


def _bitrate_target(src: Path) -> int:
    """The source's own video bitrate (bit/s), or 0 if unknown. The edit is the
    same picture minus a few seconds, so it should be about the same size: the
    first trial came out 1.65 GB from a 1.13 GB source with a 1.5x cap."""
    br = _source_video_bitrate(src)
    return max(br, MIN_TARGET) if br > 0 else 0


def _encoder_args(encoder: str, cq: int, target: int = 0) -> tuple[str, list[str]]:
    """Quality-driven (cq/crf), capped near the source bitrate when it is known."""
    cap = int(target * CAP_FACTOR)
    if encoder.endswith("nvenc"):
        rate = ["-b:v", str(target), "-maxrate", str(cap), "-bufsize", str(cap * 2)] if target else ["-b:v", "0"]
        return encoder, ["-preset", "p5", "-rc", "vbr", "-cq", str(cq), *rate]
    if encoder in ("libx264", "libx265"):
        rate = ["-maxrate", str(cap), "-bufsize", str(cap * 2)] if target else []
        return encoder, ["-preset", "veryfast", "-crf", str(cq), *rate]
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

    target = _bitrate_target(src)
    enc, extra = _encoder_args(encoder, cq, target)
    paths: list[Path] = []
    for i, (a, b) in enumerate(plan.keeps):
        dst = segdir / f"seg_{i:05d}.mp4"
        try:
            _encode_segment(src, a, b, dst, encoder=enc, cq=cq, fade=fade, extra=extra)
        except RuntimeError:
            if enc != "libx264":
                log.warning("%s failed on segment %d; switching to libx264", enc, i)
                enc, extra = _encoder_args("libx264", cq, target)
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
