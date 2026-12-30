"""Command line entry point."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import load_config
from .merge import discover_parts
from .pipeline import Job, STAGES, process
from .util import hhmmss

log = logging.getLogger("lecturecut")

VIDEO_EXT = (".mp4", ".mkv", ".mov", ".avi", ".m4v", ".ts", ".webm", ".flv", ".mts")


def _setup_logging(verbose: bool, logfile: Path | None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if logfile:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(logfile, encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
    )
    logging.getLogger("ultralytics").setLevel(logging.ERROR)


def _collect_jobs(args) -> list[Job]:
    outdir = Path(args.out).resolve()
    jobs: list[Job] = []

    if args.batch:
        root = Path(args.batch).resolve()
        if not root.is_dir():
            raise SystemExit(f"--batch must be a directory: {root}")
        subdirs = [d for d in sorted(root.iterdir()) if d.is_dir() and not d.name.startswith(".")]
        if subdirs:
            # one lecture per subfolder, parts inside
            for d in subdirs:
                parts = [p for p in discover_parts(d, "*") if p.suffix.lower() in VIDEO_EXT]
                if parts:
                    jobs.append(Job(name=d.name, parts=parts, outdir=outdir / d.name))
        else:
            # flat folder: each video is its own lecture
            for p in discover_parts(root, "*"):
                if p.suffix.lower() in VIDEO_EXT:
                    jobs.append(Job(name=p.stem, parts=[p], outdir=outdir / p.stem))
        if not jobs:
            raise SystemExit(f"no videos found under {root}")
        return jobs

    inputs = [Path(p).resolve() for p in args.inputs]
    for p in inputs:
        if not p.exists():
            raise SystemExit(f"not found: {p}")
    if len(inputs) == 1 and inputs[0].is_dir():
        parts = [p for p in discover_parts(inputs[0], "*") if p.suffix.lower() in VIDEO_EXT]
        if not parts:
            raise SystemExit(f"no videos in {inputs[0]}")
        name = args.name or inputs[0].name
        return [Job(name=name, parts=parts, outdir=outdir / name)]

    name = args.name or inputs[0].stem
    return [Job(name=name, parts=inputs, outdir=outdir / name)]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lecturecut",
        description="Merge raw lecture parts, detect pauses/sneezes/coughs/sips/"
                    "off-screen gaps/inappropriate words, and output both an "
                    "auto-cut video and a review report.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  # one lecture split into parts
  lecturecut part1.mp4 part2.mp4 part3.mp4 -o ./reviewed --name "Ch12 Respiration"

  # a folder of parts for a single lecture
  lecturecut ./raw/ch12/ -o ./reviewed

  # a batch: each subfolder is one lecture
  lecturecut --batch ./raw -o ./reviewed

  # report only, no re-encode (fastest; cut it yourself in Resolve)
  lecturecut --batch ./raw -o ./reviewed --no-render

  # tune, then redo just the planning and reports
  lecturecut ./raw/ch12 -o ./reviewed --force plan report
""",
    )
    p.add_argument("inputs", nargs="*",
                   help="video file(s), or one folder of parts; "
                        "or the word 'dashboard' to open the web interface")
    p.add_argument("--batch", help="directory of lectures (subfolder per lecture, or flat files)")
    p.add_argument("-o", "--out", default="./reviewed", help="output directory (default: ./reviewed)")
    p.add_argument("--name", help="lecture name; defaults to the file/folder name")
    p.add_argument("-c", "--config", help="YAML config overriding defaults")
    p.add_argument("--subject", help="subject profile from subjects/, e.g. biology, physics, chemistry")

    g = p.add_argument_group("stages")
    g.add_argument("--no-render", action="store_true", help="skip the edited video, reports only")
    g.add_argument("--no-events", action="store_true", help="skip sneeze/cough/sip detection")
    g.add_argument("--no-transcribe", action="store_true", help="skip Whisper (disables word detection)")
    g.add_argument("--no-vision", action="store_true", help="skip off-screen detection")
    g.add_argument("--preview", action="store_true", help="also render a reel of just the cut moments")
    g.add_argument("--force", nargs="+", metavar="STAGE", default=[],
                   choices=STAGES, help=f"recompute these stages: {', '.join(STAGES)}")
    g.add_argument("--dry-run", action="store_true", help="plan and report, render nothing")

    t = p.add_argument_group("tuning")
    t.add_argument("--pause", type=float, metavar="SEC", help="cut silences longer than this (default 2.5)")
    t.add_argument("--noise-db", type=float, metavar="DB", help="silence threshold in dB (default -34)")
    t.add_argument("--model", help="whisper model: tiny|base|small|medium|large-v3 (default large-v3)")
    t.add_argument("--language", help="force language, e.g. hi or en (default: autodetect)")
    t.add_argument("--device", help="cuda or cpu (default cuda)")
    t.add_argument("--encoder", help="h264_nvenc, hevc_nvenc or libx264 (default h264_nvenc)")
    t.add_argument("--cut-fillers", action="store_true", help="cut filler words instead of only flagging them")
    t.add_argument("--max-removed", type=float, metavar="PCT",
                   help="abort if the plan removes more than this %% (default 35)")
    t.add_argument("--fps", type=float, help="timeline fps for EDL/markers (default 25)")

    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--log", help="also write logs to this file")
    return p


def apply_overrides(cfg: dict, args) -> dict:
    if args.no_render:
        cfg["render"]["enabled"] = False
    if args.no_events:
        cfg["events"]["enabled"] = False
    if args.no_transcribe:
        cfg["transcribe"]["enabled"] = False
    if args.no_vision:
        cfg["vision"]["enabled"] = False
    if args.preview:
        cfg["render"]["preview"] = True
    if args.pause is not None:
        cfg["silence"]["threshold"] = args.pause
    if args.noise_db is not None:
        cfg["silence"]["noise_db"] = args.noise_db
    if args.model:
        cfg["transcribe"]["model"] = args.model
    if args.language:
        cfg["transcribe"]["language"] = args.language
    if args.device:
        cfg["device"] = args.device
        if args.device == "cpu":
            cfg["transcribe"]["compute_type"] = "int8"
            cfg["encoder"] = "libx264"
    if args.encoder:
        cfg["encoder"] = args.encoder
    if args.cut_fillers:
        cfg["words"]["filler_action"] = "cut"
    if args.max_removed is not None:
        cfg["plan"]["max_removed_pct"] = args.max_removed
    if args.fps is not None:
        cfg["report"]["fps"] = args.fps
    return cfg


def main(argv: list[str] | None = None) -> int:
    # `lecturecut dashboard` opens the local web UI instead of running a batch.
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] in ("dashboard", "ui", "gui"):
        from .server import serve
        rest = argv[1:]
        port = None
        if "--port" in rest:
            try:
                port = int(rest[rest.index("--port") + 1])
            except (ValueError, IndexError):
                port = None
        _setup_logging("-v" in rest, None)
        serve(port=port, open_browser="--no-browser" not in rest,
              lan="--lan" in rest)
        return 0
    # `lecturecut evaluate` scores a plan against a human editor's cuts.
    if argv and argv[0] == "evaluate":
        from .evaluate import main as evaluate_main
        return evaluate_main(argv[1:])
    # `lecturecut worker` processes lectures uploaded through the web app.
    if argv and argv[0] == "worker":
        from . import worker
        rest = argv[1:]
        cfg = None
        if "-c" in rest or "--config" in rest:
            flag = "-c" if "-c" in rest else "--config"
            try:
                cfg = Path(rest[rest.index(flag) + 1])
            except IndexError:
                raise SystemExit(f"{flag} needs a path")
        max_jobs = 0
        if "--max-jobs" in rest:
            try:
                max_jobs = int(rest[rest.index("--max-jobs") + 1])
            except (IndexError, ValueError):
                raise SystemExit("--max-jobs needs a number")
        _setup_logging("-v" in rest, None)
        return worker.main(cfg, once="--once" in rest, max_jobs=max_jobs)

    args = build_parser().parse_args(argv)
    if not args.inputs and not args.batch:
        build_parser().print_help()
        return 2

    _setup_logging(args.verbose, Path(args.log) if args.log else None)
    from . import subjects
    try:
        cfg = subjects.apply(load_config(Path(args.config) if args.config else None), args.subject)
    except ValueError as exc:
        raise SystemExit(str(exc))
    cfg = apply_overrides(cfg, args)

    jobs = _collect_jobs(args)
    log.info("%d lecture(s) queued", len(jobs))

    results, failures = [], []
    for i, job in enumerate(jobs, 1):
        log.info("=== [%d/%d] %s (%d part%s) ===",
                 i, len(jobs), job.name, len(job.parts), "" if len(job.parts) == 1 else "s")
        try:
            results.append(process(job, cfg, force=args.force, dry_run=args.dry_run))
        except KeyboardInterrupt:
            log.warning("interrupted - progress saved, rerun to resume")
            return 130
        except Exception as exc:
            log.error("[%s] FAILED: %s", job.name, exc, exc_info=args.verbose)
            failures.append((job.name, str(exc)))

    out = Path(args.out).resolve()
    if results:
        (out / "batch_summary.json").write_text(
            json.dumps(results, indent=1), encoding="utf-8")
        print("\n" + "=" * 74)
        print(f"{'lecture':<32}{'source':>10}{'edited':>10}{'cut':>8}{'flags':>7}")
        print("-" * 74)
        for r in results:
            print(f"{r['name'][:31]:<32}"
                  f"{hhmmss(r['total_seconds'], millis=False):>10}"
                  f"{hhmmss(r['kept_seconds'], millis=False):>10}"
                  f"{r['removed_pct']:>7.1f}%"
                  f"{sum(v['count'] for v in r['by_kind'].values()):>7}"
                  f"{'  OVER BUDGET - not rendered' if r.get('over_budget') else ''}")
        print("=" * 74)
        print(f"outputs in {out}")
    for name, err in failures:
        print(f"FAILED  {name}: {err}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
