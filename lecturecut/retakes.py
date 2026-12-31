"""Retake detection: the teacher says a line, stops, and says it again.

This is what human editors actually remove most. Comparing raw and edited
lectures, the cuts were mostly not silence but speech: an intro recorded three
times with only the last take kept, "ruk ja, ruk ja" followed by a restart, a
sentence begun and then started over.

The rule: a phrase of at least `min_words` words that is said again, nearly
the same, within `max_gap` seconds is an earlier take. Everything from the
start of the earlier take to the start of the later one goes, so the lecture
keeps the last take, which is the one the teacher meant.

How sure we are depends on the span:
  * short span (<= cut_span)                         -> cut
  * a restart cue inside it ("ruk ja", "ek baar aur") -> cut up to cue_cut_span
  * anything longer                                  -> review only, because a
    teacher repeating a definition on purpose looks the same as a retake.
"""
from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher

from .transcribe import Segment, Word
from .util import Detection, hhmmss
from .words import normalise

log = logging.getLogger("lecturecut.retakes")

# Said while recording, almost never while teaching. Matched on folded text
# (see words.normalise), Roman and Devanagari both.
RESTART_CUES = [
    r"\bruk ?ja", r"\bruko\b", r"\bek ?bar ?(aur|or|fir|phir)", r"\bfir ?se\b", r"\bphir ?se\b",
    r"\bdobara\b", r"\bsorry\b", r"\bretake\b", r"\bcut\b", r"\bgalat ?(bol|ho)",
    r"\bagain\b", r"\bonce ?more\b", r"\bstart ?again\b",
    r"रुक ?जा", r"रुको", r"एक ?बार ?(और|फिर)", r"फिर ?से", r"दोबारा", r"सॉरी", r"गलत ?(बोल|हो)",
]
_CUE_RE = [re.compile(p, re.IGNORECASE) for p in RESTART_CUES]


def _tokens(words: list[Word]) -> list[str]:
    return [t for t in (normalise(w.text) for w in words) if t]


def _has_cue(words: list[Word]) -> bool:
    raw = " ".join(w.text.lower() for w in words)
    folded = " ".join(normalise(w.text) for w in words)
    return any(r.search(raw) or r.search(folded) for r in _CUE_RE)


def _units(segments: list[Segment], max_words: int = 24, pause: float = 0.6) -> list[list[Word]]:
    """Phrases: Whisper segments split at sentence ends, at pauses of `pause`
    seconds and after `max_words` words. Batched decoding returns 20-40 s
    segments, so a retake only lines up with its repeat once both start a
    phrase of their own."""
    out: list[list[Word]] = []
    for s in segments:
        piece: list[Word] = []
        for w in (w for w in s.words if w.end > w.start):
            if piece and (w.start - piece[-1].end >= pause or len(piece) >= max_words):
                out.append(piece)
                piece = []
            piece.append(w)
            if w.text.strip().endswith((".", "?", "!", "\u0964")):
                out.append(piece)
                piece = []
        if piece:
            out.append(piece)
    return out


def _covered(a: list[str], b: list[str]) -> float:
    """Share of `a` found, in order, near the start of `b`."""
    if not a or not b:
        return 0.0
    sm = SequenceMatcher(None, a, b, autojunk=False)
    blocks = [m for m in sm.get_matching_blocks() if m.size]
    if not blocks or blocks[0].b > 3:          # the repeat must begin where b begins
        return 0.0
    return sum(m.size for m in blocks) / len(a)


def find_retakes(
    segments: list[Segment],
    *,
    min_words: int = 4,
    similarity: float = 0.7,
    max_gap: float = 120.0,
    cut_span: float = 20.0,
    cue_cut_span: float = 60.0,
    min_prob: float = 0.3,
    pad: float = 0.05,
) -> list[Detection]:
    units = _units(segments)
    toks = [_tokens([w for w in u if w.prob >= min_prob]) for u in units]
    all_words = [w for u in units for w in u]
    dets: list[Detection] = []
    i = 0
    while i < len(units):
        ti = toks[i]
        if len(ti) < min_words:
            i += 1
            continue
        start_i = units[i][0].start
        best = None
        for j in range(i + 1, len(units)):
            start_j = units[j][0].start
            if start_j - start_i > max_gap:
                break
            # the later take may run on into the next unit
            tj = toks[j] + (toks[j + 1] if j + 1 < len(units) else [])
            if len(toks[j]) == 0:
                continue
            score = _covered(ti, tj)
            if score >= similarity:
                best = (j, score)              # keep looking: the LAST take wins
        if best is None:
            i += 1
            continue
        j, score = best
        a = max(0.0, start_i - pad)
        b = max(a, units[j][0].start - pad)
        span_words = [w for w in all_words if w.start >= a and w.end <= b + pad]
        cue = _has_cue(span_words)
        span = b - a
        action = "cut" if span <= cut_span or (cue and span <= cue_cut_span) else "review"
        said = " ".join(w.text for w in units[i])[:120]
        dets.append(Detection(
            start=a, end=b, kind="retake",
            label=f"said again at {hhmmss(units[j][0].start, millis=False)}"
                  + (" · restart cue" if cue else ""),
            confidence=round(score, 3), source="transcript-repeat",
            text=said, action=action,
        ))
        i = j                                  # continue from the take we kept
    log.info("retakes: %d found (%d cut, %d review)", len(dets),
             sum(d.action == "cut" for d in dets), sum(d.action == "review" for d in dets))
    return dets
