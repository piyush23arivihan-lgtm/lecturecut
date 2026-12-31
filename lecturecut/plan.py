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

    def candidates(self) -> list[dict]:
        """What the user approves or rejects in the web app. Each planned cut
        is one suggested candidate (with the detections behind it); each
        review-only flag (retake, filler, off-screen...) is a candidate that is
        not suggested. Nothing is cut until the user approves it."""
        dets = sorted(self.detections, key=lambda d: d.start)
        rows: list[dict] = []
        for a, b in self.cuts:
            why = [d for d in dets if d.action == "cut" and d.start < b and d.end > a]
            rows.append({
                "start": round(a, 3), "end": round(b, 3), "suggested": True,
                "kinds": sorted({d.kind for d in why}) or ["other"],
                "label": ", ".join(dict.fromkeys(d.label for d in why if d.label))[:200],
                "confidence": round(max((d.confidence for d in why), default=0.0), 3),
                "text": next((d.text for d in why if d.text), "")[:300],
            })
        for d in dets:
            if d.action == "review":
                rows.append({
                    "start": round(d.start, 3), "end": round(d.end, 3), "suggested": False,
                    "kinds": [d.kind], "label": d.label[:200],
                    "confidence": round(d.confidence, 3), "text": d.text[:300],
                })
        rows.sort(key=lambda r: (r["start"], r["end"]))
        for i, r in enumerate(rows, 1):
            r["id"] = f"c{i:03d}"
        return rows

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


WORD_KINDS = ("profanity", "filler", "retake")


def _join_quiet_gaps(
    cuts: list[tuple[float, float]], speech: list[tuple[float, float]], *, max_gap: float,
) -> list[tuple[float, float]]:
    """Two cuts with a short, speech-free keep between them become one cut.
    Three jumps inside four seconds of a coughing fit look worse than one."""
    if not cuts or max_gap <= 0 or not speech:
        return cuts
    out = [cuts[0]]
    for a, b in cuts[1:]:
        pa, pb = out[-1]
        gap = a - pb
        if gap <= max_gap and not any(x < a and y > pb for x, y in speech):
            out[-1] = (pa, b)
        else:
            out.append((a, b))
    return out


def build_plan(
    detections: list[Detection],
    *,
    total: float,
    silences: list[tuple[float, float]],
    segments: list[Segment] | None = None,
    speech_spans: list[tuple[float, float]] | None = None,
    snap_radius: float = 0.35,
    min_cut: float = 0.15,
    min_event_cut: float = 0.6,
    speech_pad: float = 0.12,
    merge_gap: float = 0.30,
    join_quiet_gap: float = 1.5,
    protect_speech: bool = True,
    max_removed_pct: float = 35.0,
    min_keep: float = 0.40,
) -> CutPlan:
    """`speech_spans` (from the VAD) and confident Whisper words together mark
    talking that no sound-event, pause or off-screen cut may touch. What is left
    of such a cut after removing speech is kept piece by piece, and a piece
    shorter than `min_event_cut` is dropped: a 0.2 s cut saves nothing and shows
    as a jump in the picture."""
    silences = merge_intervals(silences)
    speech: list[tuple[float, float]] = []
    if protect_speech:
        spans = _confident_speech(segments) if segments else []
        spans += [(max(0.0, a - speech_pad), b + speech_pad) for a, b in (speech_spans or [])]
        speech = merge_intervals(spans)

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
        if d.kind in WORD_KINDS:
            if b - a < min_cut:
                skipped.append(d)
                continue
            raw.append((a, b))
            accepted.append(d)
            continue

        a = _snap(a, silences, snap_radius, prefer="start")
        b = _snap(b, silences, snap_radius, prefer="end")
        # Each speech-free piece stands alone: re-spanning them would put the
        # words in between straight back into the cut.
        pieces = _subtract((a, b), speech) if speech else [(a, b)]
        pieces = [p for p in pieces if p[1] - p[0] >= max(min_cut, min_event_cut)]
        if not pieces:
            skipped.append(d)
            continue
        raw.extend(pieces)
        accepted.append(d)

    cuts = merge_intervals(raw, gap=merge_gap)
    cuts = _join_quiet_gaps(cuts, speech, max_gap=join_quiet_gap)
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


def plan_from_cuts(cuts: list[tuple[float, float]], *, total: float, min_keep: float = 0.40) -> CutPlan:
    """The final plan from the cuts a user approved: no detection, snapping or
    speech logic, only the user's spans, tidied so no unwatchable sliver is left."""
    spans = [(max(0.0, a), min(total, b)) for a, b in cuts if b > a]
    merged = merge_intervals(spans)
    keeps = [(a, b) for a, b in invert_intervals(merged, total) if b - a >= min_keep]
    return CutPlan(total=total, cuts=invert_intervals(keeps, total), keeps=keeps, detections=[])
