"""Turn raw detections into a cut plan.

The hard part is not finding problems, it is cutting them without mangling
speech. Three rules do most of the work:

  1. Snap. A cut boundary is nudged to the nearest silence inside a small
     search radius, so the join lands in a gap rather than mid-syllable.
  2. Protect. Any part of a cut that overlaps a confident spoken word is
     trimmed away, unless the detection *is* that word (profanity/filler).
  3. Budget. If the plan removes more than a sane fraction of the lecture,
     something has gone wrong with a threshold, so it refuses and says so.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .util import Detection, invert_intervals, merge_intervals
from .transcribe import Segment

log = logging.getLogger("lecturecut.plan")


@dataclass
class CutPlan:
    total: float
    cuts: list[tuple[float, float]]
    keeps: list[tuple[float, float]]
    detections: list[Detection]
    skipped: list[Detection] = field(default_factory=list)

    @property
    def removed(self) -> float:
        return sum(b - a for a, b in self.cuts)

    @property
    def kept(self) -> float:
        return sum(b - a for a, b in self.keeps)

    def summary(self) -> dict:
        by_kind: dict[str, dict] = {}
        for d in self.detections:
            row = by_kind.setdefault(d.kind, {"count": 0, "seconds": 0.0, "action": d.action})
            row["count"] += 1
            row["seconds"] = round(row["seconds"] + d.duration, 2)
        return {
            "total_seconds": round(self.total, 2),
            "removed_seconds": round(self.removed, 2),
            "kept_seconds": round(self.kept, 2),
            "removed_pct": round(100.0 * self.removed / self.total, 2) if self.total else 0.0,
            "num_cuts": len(self.cuts),
            "by_kind": by_kind,
        }


def _snap(t: float, silences: list[tuple[float, float]], radius: float, *, prefer: str) -> float:
    """Move t into the nearest silence within `radius`.
    prefer='start' pulls toward a silence's beginning (good for a cut-in),
    prefer='end' pushes toward its end (good for a cut-out)."""
    best, best_d = t, radius
    for a, b in silences:
        if a - radius > t:
            break
        if b + radius < t:
            continue
        if a <= t <= b:
            return t                       # already inside silence
        cand = b if (prefer == "end" and b < t) or (t > b) else a
        d = abs(cand - t)
        if d < best_d:
            best, best_d = cand, d
    return best


def _confident_speech(segments: list[Segment], min_prob: float = 0.5) -> list[tuple[float, float]]:
    spans = [
        (w.start, w.end)
        for s in segments for w in s.words
        if w.prob >= min_prob and w.end > w.start
    ]
    return merge_intervals(spans, gap=0.08)


def _subtract(span: tuple[float, float], blocks: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """span minus blocks."""
    out = [span]
    for ba, bb in blocks:
        nxt: list[tuple[float, float]] = []
        for a, b in out:
            if bb <= a or ba >= b:
                nxt.append((a, b))
                continue
            if ba > a:
                nxt.append((a, ba))
            if bb < b:
                nxt.append((bb, b))
        out = nxt
        if not out:
            break
    return [(a, b) for a, b in out if b - a > 1e-6]


def build_plan(
    detections: list[Detection],
    *,
    total: float,
    silences: list[tuple[float, float]],
    segments: list[Segment] | None = None,
    snap_radius: float = 0.35,
    min_cut: float = 0.15,
    merge_gap: float = 0.30,
    protect_speech: bool = True,
    max_removed_pct: float = 35.0,
    min_keep: float = 0.40,
) -> CutPlan:
    silences = merge_intervals(silences)
    speech = _confident_speech(segments) if (protect_speech and segments) else []

    raw: list[tuple[float, float]] = []
    skipped: list[Detection] = []
    accepted: list[Detection] = []

    for d in detections:
        if d.action != "cut":
            accepted.append(d)          # still reported, just not cut
            continue
        a, b = max(0.0, d.start), min(total, d.end)
        if b - a < min_cut:
            skipped.append(d)
            continue

        # word-level detections are already tight; snapping would eat neighbours.
        # Retakes are speech by definition, so speech protection must not undo them.
        if d.kind not in ("profanity", "filler", "retake"):
            a = _snap(a, silences, snap_radius, prefer="start")
            b = _snap(b, silences, snap_radius, prefer="end")
            if speech:
                pieces = _subtract((a, b), speech)
                if not pieces:
                    skipped.append(d)
                    continue
                a, b = min(p[0] for p in pieces), max(p[1] for p in pieces)

        if b - a < min_cut:
            skipped.append(d)
            continue
        raw.append((a, b))
        accepted.append(d)

    cuts = merge_intervals(raw, gap=merge_gap)
    keeps = invert_intervals(cuts, total)

    # Drop keep-slivers too short to be watchable, folding them into the cut.
    tidy_keeps = [(a, b) for a, b in keeps if b - a >= min_keep]
    if len(tidy_keeps) != len(keeps):
        log.info("dropped %d keep-slivers under %.2fs", len(keeps) - len(tidy_keeps), min_keep)
        keeps = tidy_keeps
        cuts = invert_intervals(keeps, total)

    plan = CutPlan(total=total, cuts=cuts, keeps=keeps, detections=accepted, skipped=skipped)

    pct = plan.summary()["removed_pct"]
    if pct > max_removed_pct:
        raise ValueError(
            f"cut plan would remove {pct:.1f}% of the lecture (limit {max_removed_pct}%). "
            "A threshold is probably too aggressive - check the report, loosen "
            "silence.threshold or raise the event thresholds, then rerun."
        )
    log.info("plan: %d cuts, %.1f%% removed", len(cuts), pct)
    return plan
