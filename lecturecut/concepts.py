"""Conceptual-review sheet for the SME.

This does NOT verify the subject. Fact-checking a lecture needs a domain expert or
a model call with the syllabus in context, and silently "correcting" content is
the last thing you want in exam prep. What it does is cut your review time: it
pulls out the statements most worth checking - numbers, definitions, absolutes -
with timestamps, so you jump straight to them instead of scrubbing two hours.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from .transcribe import Segment
from .util import hhmmss

log = logging.getLogger("lecturecut.concepts")

# Claims where a slip is both likely and costly in NEET prep.
CLAIM_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("number", re.compile(r"\b\d+(\.\d+)?\s?(%|percent|pairs?|carbon|atp|molecules?|chromosomes?|kcal|mm|cm|ml|litre|liters?)\b", re.I)),
    ("count", re.compile(r"\b(\d{1,4})\s+(hote|hoti|hota|hain|are|is|ke|chromosomes|pairs)\b", re.I)),
    ("definition", re.compile(r"\b(is called|ko kehte hain|kehlata hai|kehlati hai|known as|defined as|matlab hota hai)\b", re.I)),
    ("absolute", re.compile(r"\b(always|never|only|hamesha|kabhi nahi|sirf|keval|all of them|none of them)\b", re.I)),
    ("exception", re.compile(r"\b(except|exception|apvaad|chhod kar|iske alawa)\b", re.I)),
    ("formula", re.compile(r"\b(formula|equation|samikaran|ratio|anupat)\b", re.I)),
    ("exam-claim", re.compile(r"\b(neet me|exam me|previous year|pyq|puchha gaya|important hai|yaad rakhna)\b", re.I)),
]

# Pairs students (and tired presenters) mix up. Flagged when both appear close
# together, since that is where a slip of the tongue does real damage.
CONFUSABLE: list[tuple[str, str]] = [
    ("mitosis", "meiosis"), ("glycolysis", "gluconeogenesis"),
    ("transcription", "translation"), ("mitochondria", "chloroplast"),
    ("afferent", "efferent"), ("aorta", "vena cava"),
    ("systole", "diastole"), ("xylem", "phloem"),
    ("dominant", "recessive"), ("genotype", "phenotype"),
    ("prokaryote", "eukaryote"), ("anabolism", "catabolism"),
    ("endocytosis", "exocytosis"), ("inspiration", "expiration"),
    ("oxidation", "reduction"), ("nucleotide", "nucleoside"),
    ("antigen", "antibody"), ("insulin", "glucagon"),
    ("gymnosperm", "angiosperm"), ("monocot", "dicot"),
]


def _topics(segments: list[Segment], window: float = 300.0) -> list[tuple[float, float, str]]:
    """Coarse time-blocks with their most distinctive content words - enough to
    navigate a two-hour lecture without a real topic model."""
    if not segments:
        return []
    stop = set("""the a an and or but is are was were be been to of in on at it this that these those
        for with as by from we you i he she they not no yes so if then than there here what which who
        hai hain ho hota hoti hote ka ki ke ko se me mein par aur ya jo wo woh ye yeh toh bhi hi na
        kya kaise kyun ek do teen is us in un apne hum tum aap kar karo karte karta karti liye wala
        wali matlab yaani accha theek dekho dekhiye samjhe chaliye""".split())
    end = max(s.end for s in segments)
    out: list[tuple[float, float, str]] = []
    t = 0.0
    while t < end:
        hi = min(t + window, end)
        text = " ".join(s.text for s in segments if s.end > t and s.start < hi)
        words = [w for w in re.findall(r"[A-Za-zऀ-ॿ]{4,}", text.lower()) if w not in stop]
        freq: dict[str, int] = {}
        for w in words:
            freq[w] = freq.get(w, 0) + 1
        top = [w for w, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:7]]
        out.append((t, hi, ", ".join(top)))
        t = hi
    return out


def _patterns(units: list[str] | None) -> list[tuple[str, re.Pattern]]:
    """CLAIM_PATTERNS, with the "number + unit" pattern rebuilt from the
    subject's own units when a profile supplies them."""
    if not units:
        return CLAIM_PATTERNS
    alt = "|".join(sorted(units, key=len, reverse=True))
    number = re.compile(rf"(?<![\w.])\d+(\.\d+)?\s?(%|percent|{alt})(?![A-Za-z])", re.I)
    return [("number", number)] + [(k, p) for k, p in CLAIM_PATTERNS if k != "number"]


def build_sheet(segments: list[Segment], path: Path, *, title: str, topic_window: float = 300.0,
                units: list[str] | None = None,
                confusable: list[tuple[str, str]] | None = None,
                exam: str = "NEET", subject: str | None = None) -> Path:
    patterns = _patterns(units)
    pairs_list = list(confusable) if confusable else CONFUSABLE
    lines = [
        f"# Conceptual review — {title}" + (f" ({subject})" if subject else ""), "",
        "> Generated to speed up review, **not** to replace it. Nothing here has been",
        "> fact-checked; these are the statements most worth your eyes. Tick as you go.",
        "",
        "## Topic map", "",
        "| From | To | Dominant terms |", "|---|---|---|",
    ]
    for a, b, terms in _topics(segments, topic_window):
        lines.append(f"| {hhmmss(a, millis=False)} | {hhmmss(b, millis=False)} | {terms} |")

    lines += ["", "## Statements to verify", ""]
    seen: set[tuple[str, int]] = set()
    rows = 0
    for s in segments:
        for kind, pat in patterns:
            if pat.search(s.text):
                key = (kind, int(s.start))
                if key in seen:
                    continue
                seen.add(key)
                lines.append(f"- [ ] **{hhmmss(s.start, millis=False)}** · `{kind}` — {s.text.strip()}")
                rows += 1
                break
    if not rows:
        lines.append("_No numeric or definitional claims matched._")

    lines += ["", "## Easily-confused term pairs in close proximity", ""]
    pairs = 0
    for a_term, b_term in pairs_list:
        ra = re.compile(rf"(?<![a-z0-9]){re.escape(a_term.lower())}(?![a-z0-9])")
        rb = re.compile(rf"(?<![a-z0-9]){re.escape(b_term.lower())}(?![a-z0-9])")
        hits = [s for s in segments if ra.search(s.text.lower()) or rb.search(s.text.lower())]
        for i, s in enumerate(hits):
            near = [o for o in hits[i + 1:] if o.start - s.end < 60]
            if near and bool(ra.search(s.text.lower())) != bool(ra.search(near[0].text.lower())):
                lines.append(
                    f"- [ ] **{hhmmss(s.start, millis=False)}** — *{a_term}* / *{b_term}* "
                    f"both used within a minute; confirm each is the right one."
                )
                pairs += 1
                break
    if not pairs:
        lines.append("_No confusable pairs clustered together._")

    lines += [
        "", "## Reviewer sign-off", "",
        f"- [ ] Concepts accurate for the {exam} syllabus",
        "- [ ] No factual slips in numbers, ratios or definitions",
        "- [ ] Terminology consistent with NCERT",
        "- [ ] Diagrams/board work match what is being said",
        "- [ ] Auto-cuts reviewed in the HTML report and approved",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    log.info("wrote %s (%d claims, %d confusable pairs)", path.name, rows, pairs)
    return path
