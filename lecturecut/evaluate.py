"""Accuracy check: compare lecturecut's cuts with a human editor's.

Ground truth is what the editor actually removed from the same raw lecture,
given either as
  * a CSV of cut ranges: `start,end[,note]`, in seconds or HH:MM:SS(.mmm),
    measured on the raw (merged) lecture, or
  * a CMX3600 EDL exported from the editor's finished timeline. Its source
    in/out points are the parts the editor KEPT; everything else is a cut.
    Only valid when the timeline was cut from one source file, the same one
    lecturecut processed. `--edl-offset` subtracts the source's start
    timecode (cameras often start at 10:23:11:00, not 00:00:00:00).

Usage:
    python -m lecturecut evaluate <name>_plan.json <truth.csv|truth.edl>
           [--tolerance 0.5] [--fps 25] [--edl-offset 00:00:00:00] [-o report.md]

Numbers in the report, all by seconds of video:
  precision  of what lecturecut cut, the share the editor also cut
  recall     of what the editor cut, the share lecturecut also cut
A boundary within `tolerance` seconds of the editor's counts as a match.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from .util import hhmmss, invert_intervals, merge_intervals

Span = tuple[float, float]


def parse_time(s: str, fps: float = 25.0) -> float:
    s = s.strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    m = re.fullmatch(r"(\d+):(\d\d):(\d\d)[:;](\d\d)", s)          # timecode HH:MM:SS:FF
    if m:
        h, mi, se, fr = map(int, m.groups())
        return h * 3600 + mi * 60 + se + fr / fps
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d\d(?:\.\d+)?)", s)      # [HH:]MM:SS(.mmm)
    if m:
        h, mi, se = m.groups()
        return int(h or 0) * 3600 + int(mi) * 60 + float(se)
    raise ValueError(f"not a time: {s!r}")


def read_truth_csv(path: Path, fps: float = 25.0) -> list[Span]:
    out: list[Span] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 2 or not row[0].strip() or row[0].strip().startswith("#"):
                continue
            try:
                a, b = parse_time(row[0], fps), parse_time(row[1], fps)
            except ValueError:
                continue                                           # header line
            if b > a:
                out.append((a, b))
    return merge_intervals(out)


_EDL_EVENT = re.compile(
    r"^\s*\d{3,6}\s+\S+\s+(\S+)\s+\S+(?:\s+\d+)?\s+"
    r"(\d\d:\d\d:\d\d[:;]\d\d)\s+(\d\d:\d\d:\d\d[:;]\d\d)\s+"
    r"(\d\d:\d\d:\d\d[:;]\d\d)\s+(\d\d:\d\d:\d\d[:;]\d\d)")


def read_truth_edl(path: Path, total: float, fps: float = 25.0, offset: float = 0.0) -> list[Span]:
    keeps: list[Span] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _EDL_EVENT.match(line)
        if not m or "V" not in m.group(1).upper() and "B" not in m.group(1).upper():
            continue
        a = parse_time(m.group(2), fps) - offset
        b = parse_time(m.group(3), fps) - offset
        if b > a:
            keeps.append((max(0.0, a), min(total, b)))
    if not keeps:
        raise ValueError(f"no video events found in {path}")
    return invert_intervals(merge_intervals(keeps), total)


def _length(spans: list[Span]) -> float:
    return sum(b - a for a, b in spans)


def _overlap(spans: list[Span], other: list[Span]) -> float:
    total = 0.0
    other = sorted(other)
    for a, b in sorted(spans):
        for oa, ob in other:
            if ob <= a:
                continue
            if oa >= b:
                break
            total += min(b, ob) - max(a, oa)
    return total


def _dilate(spans: list[Span], t: float) -> list[Span]:
    return merge_intervals([(max(0.0, a - t), b + t) for a, b in spans])


def compare(plan: dict, truth: list[Span], tolerance: float = 0.5) -> dict:
    ours = merge_intervals([(c["start"], c["end"]) for c in plan["cuts"]])
    truth = merge_intervals(truth)
    ours_d, truth_d = _dilate(ours, tolerance), _dilate(truth, tolerance)
    o_len, t_len = _length(ours), _length(truth)
    precision = _overlap(ours, truth_d) / o_len if o_len else 1.0
    recall = _overlap(truth, ours_d) / t_len if t_len else 1.0

    kinds: dict[str, dict] = {}
    for d in plan.get("detections", []):
        k = kinds.setdefault(d["kind"], {"cut_n": 0, "cut_s": 0.0, "agreed_s": 0.0, "review_n": 0})
        span = [(d["start"], d["end"])]
        if d.get("action") == "cut":
            k["cut_n"] += 1
            k["cut_s"] += d["end"] - d["start"]
            k["agreed_s"] += _overlap(span, truth_d)
        else:
            k["review_n"] += 1
    for k in kinds.values():
        k["precision"] = k["agreed_s"] / k["cut_s"] if k["cut_s"] else None

    # what went wrong, longest first, so a reviewer looks at the costly ones
    false_cuts = [(a, b) for a, b in ours if _overlap([(a, b)], truth_d) < 0.5 * (b - a)]
    misses = [(a, b) for a, b in truth if _overlap([(a, b)], ours_d) < 0.5 * (b - a)]

    def why(a: float, b: float) -> str:
        hit = [d for d in plan.get("detections", []) if d["start"] < b and d["end"] > a]
        return ", ".join(sorted({f'{d["kind"]} ({d.get("action")})' for d in hit})) or "nothing detected here"

    return {
        "total_s": plan["summary"]["total_seconds"],
        "ours_s": o_len, "truth_s": t_len,
        "precision": precision, "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "kinds": kinds,
        "false_cuts": [(a, b, why(a, b)) for a, b in sorted(false_cuts, key=lambda s: s[0] - s[1])],
        "misses": [(a, b, why(a, b)) for a, b in sorted(misses, key=lambda s: s[0] - s[1])],
        "tolerance": tolerance,
    }


def to_markdown(r: dict, title: str) -> str:
    pct = lambda x: "–" if x is None else f"{100 * x:.0f}%"
    L = [
        f"# Accuracy — {title}", "",
        f"Lecture {hhmmss(r['total_s'], millis=False)} · lecturecut cut {r['ours_s']:.0f} s · "
        f"editor cut {r['truth_s']:.0f} s · tolerance ±{r['tolerance']} s", "",
        "| Measure | Value | Meaning |", "|---|---|---|",
        f"| Precision | **{pct(r['precision'])}** | of what lecturecut cut, the editor also cut this much |",
        f"| Recall | **{pct(r['recall'])}** | of what the editor cut, lecturecut also cut this much |",
        f"| F1 | {pct(r['f1'])} | both together |", "",
        "## By detector", "",
        "| Detector | Cuts | Seconds cut | Editor agreed | Flagged for review |", "|---|---|---|---|---|",
    ]
    for kind, k in sorted(r["kinds"].items()):
        L.append(f"| {kind} | {k['cut_n']} | {k['cut_s']:.0f} | {pct(k['precision'])} | {k['review_n']} |")
    L += ["", "## Cut by lecturecut, kept by the editor (longest first)", ""]
    L += [f"- [ ] **{hhmmss(a, millis=False)}** – {b - a:.1f} s · {why}" for a, b, why in r["false_cuts"][:40]] \
        or ["_None._"]
    L += ["", "## Cut by the editor, missed by lecturecut (longest first)", ""]
    L += [f"- [ ] **{hhmmss(a, millis=False)}** – {b - a:.1f} s · {why}" for a, b, why in r["misses"][:40]] \
        or ["_None._"]
    L += ["", "Tick each line after watching it: it tells you which detector or threshold to change.", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lecturecut evaluate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", help="<name>_plan.json written by lecturecut")
    ap.add_argument("truth", help="editor's cuts: .csv of ranges, or .edl of the finished timeline")
    ap.add_argument("--tolerance", type=float, default=0.5)
    ap.add_argument("--fps", type=float, default=25.0)
    ap.add_argument("--edl-offset", default="0", help="source start timecode to subtract, e.g. 01:00:00:00")
    ap.add_argument("-o", "--out", help="write the report here (default: next to the plan)")
    a = ap.parse_args(argv)

    plan_path, truth_path = Path(a.plan), Path(a.truth)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if truth_path.suffix.lower() == ".edl":
        truth = read_truth_edl(truth_path, plan["summary"]["total_seconds"], a.fps,
                               parse_time(a.edl_offset, a.fps))
    else:
        truth = read_truth_csv(truth_path, a.fps)
    r = compare(plan, truth, a.tolerance)
    title = plan_path.stem.removesuffix("_plan")
    out = Path(a.out) if a.out else plan_path.with_name(f"{title}_accuracy.md")
    out.write_text(to_markdown(r, title), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(f"precision {100 * r['precision']:.0f}%  recall {100 * r['recall']:.0f}%  -> {out}")
    return 0
