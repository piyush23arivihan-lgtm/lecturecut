"""Match transcript words against filler / inappropriate wordlists.

Hinglish makes this fiddly: Whisper may emit the same word in Devanagari or in
Roman script, with inconsistent spelling. So every pattern is matched against
both the raw word and a normalised Roman form, and wordlists may carry regex.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from .util import Detection, merge_intervals
from .transcribe import Segment, Word

log = logging.getLogger("lecturecut.words")

# Collapse the common Roman-Hinglish spelling variance so one pattern catches
# "bakwaas"/"bakwas", "yaar"/"yar", "accha"/"acha".
_ROMAN_FOLD = [
    (re.compile(r"(?i)[^a-zऀ-ॿ]+"), ""),
    (re.compile(r"(?i)aa+"), "a"),
    (re.compile(r"(?i)ee+"), "i"),
    (re.compile(r"(?i)oo+"), "u"),
    (re.compile(r"(?i)([bcdfghjklmnpqrstvwxyz])\1+"), r"\1"),
    (re.compile(r"(?i)ph"), "f"),
    (re.compile(r"(?i)v"), "w"),
    (re.compile(r"(?i)z"), "j"),
]


def normalise(word: str) -> str:
    w = unicodedata.normalize("NFC", word).strip().lower()
    for pat, rep in _ROMAN_FOLD:
        w = pat.sub(rep, w)
    return w


def load_wordlist(path: Path) -> list[tuple[re.Pattern | tuple[str, ...], str]]:
    """One entry per line. `#` comments. A line wrapped in / / is a regex
    matched against each single word. Anything else is a literal matched on the
    folded form; a literal with spaces is a phrase, matched against that many
    consecutive words (so "ek baar aur" really finds the three words)."""
    out: list[tuple[re.Pattern | tuple[str, ...], str]] = []
    if not path.exists():
        log.warning("wordlist %s not found, skipping", path)
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if len(line) > 2 and line.startswith("/") and line.endswith("/"):
            out.append((re.compile(line[1:-1], re.IGNORECASE), line))
        elif " " in line:
            toks = tuple(t for t in (normalise(x) for x in line.split()) if t)
            if toks:
                out.append((toks, line))
        else:
            folded = normalise(line)
            if folded:
                out.append((re.compile(rf"^{re.escape(folded)}$"), line))
    log.info("loaded %d patterns from %s", len(out), path.name)
    return out


def _context(segments: list[Segment], t: float, span: float = 6.0) -> str:
    bits = [s.text for s in segments if s.end > t - span and s.start < t + span]
    return " ".join(bits)[:240]


def find_words(
    segments: list[Segment],
    *,
    profanity: list,
    fillers: list,
    review_words: list | None = None,
    pad: float = 0.06,
    filler_action: str = "review",
    min_word_prob: float = 0.45,
    merge_gap: float = 0.25,
) -> list[Detection]:
    """Profanity defaults to `cut`; fillers default to `review` because cutting
    every "matlab" and "basically" shreds the pacing of a teaching lecture.
    `review_words` are always flagged, never cut: recording chatter ("cut",
    "ek baar aur") and words that are also ordinary teaching vocabulary
    ("restriction enzyme DNA ko cut karta hai")."""
    all_words: list[Word] = [w for s in segments for w in s.words]
    folded_all = [normalise(w.text) for w in all_words]
    dets: list[Detection] = []

    for kind, patterns, action in (
        ("profanity", profanity, "cut"),
        ("filler", fillers, filler_action),
        ("review_word", review_words or [], "review"),
    ):
        if not patterns:
            continue
        rows: list[tuple[float, float, str, float]] = []
        for i, w in enumerate(all_words):
            if w.prob < min_word_prob:
                continue
            folded = folded_all[i]
            if not folded:
                continue
            for pat, src in patterns:
                if isinstance(pat, tuple):
                    n = len(pat)
                    window = all_words[i:i + n]
                    if (len(window) == n and tuple(folded_all[i:i + n]) == pat
                            and all(x.prob >= min_word_prob for x in window)):
                        rows.append((w.start, window[-1].end, src, min(x.prob for x in window)))
                        break
                elif pat.search(folded) or pat.search(w.text.lower()):
                    rows.append((w.start, w.end, src, w.prob))
                    break
        # adjacent hits (e.g. a repeated filler) collapse into one detection
        spans = merge_intervals([(a, b) for a, b, _, _ in rows], gap=merge_gap)
        for a, b in spans:
            inside = [(src, p) for st, en, src, p in rows if st < b and en > a]
            label = ", ".join(sorted({s for s, _ in inside}))[:80]
            conf = max((p for _, p in inside), default=1.0)
            dets.append(Detection(
                start=max(0.0, a - pad), end=b + pad, kind=kind,
                label=label, confidence=round(conf, 3), source="whisper-words",
                text=_context(segments, (a + b) / 2), action=action,
            ))
        log.info("%s: %d hits -> %d detections", kind, len(rows), len(spans))
    return dets
