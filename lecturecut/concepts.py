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

# Claims where a slip is both likely and costly in NEET prep. Lectures are
# mostly spoken Hinglish written out in Devanagari, so every pattern has a
# Roman and a Devanagari half. Devanagari vowel signs are not "word" characters
# to Python's \b, hence the explicit look-arounds.
_W = r"[\w\u0900-\u097F]"
_L, _R = rf"(?<!{_W})", rf"(?!{_W})"
HI_NUMBER_UNITS = ("प्रतिशत|परसेंट|जूल|कैलोरी|किलो\\w*|ग्राम|मिलीलीटर|लीटर|मीटर|सेंटीमीटर|गुणसूत्र|"
                   "जोड़े|जोड़ी|अणु|कार्बन|एटीपी|लाख|हज़ार|हजार|करोड़")


def _either(roman: str, devanagari: str) -> re.Pattern:
    return re.compile(rf"{_L}(?:{roman}){_R}|{_L}(?:{devanagari}){_R}", re.I)


CLAIM_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("number", re.compile(
        r"(?<![\w.])\d+(\.\d+)?\s?(%|percent|pairs?|carbon|atp|molecules?|chromosomes?|kcal|mm|cm|ml|litre|liters?)(?![A-Za-z])"
        rf"|(?<![\w.])\d+(\.\d+)?\s?(%|{HI_NUMBER_UNITS})", re.I)),
    ("count", _either(r"\d{1,4}\s+(hote|hoti|hota|hain|are|is|ke|chromosomes|pairs)",
                      r"\d{1,4}\s+(होते|होती|होता|हैं|प्रकार|चरण|भाग)")),
    ("definition", _either(r"is called|ko kehte hain|kehlata hai|kehlati hai|known as|defined as|matlab hota hai",
                           r"को कहते हैं|कहते हैं|कहा जाता है|कहलाता|कहलाती|कहलाते|परिभाषा|मतलब होता है")),
    ("absolute", _either(r"always|never|only|hamesha|kabhi nahi|sirf|keval|all of them|none of them",
                         r"हमेशा|कभी नहीं|कभी भी नहीं|केवल|सिर्फ|सभी के सभी|कोई भी नहीं")),
    ("exception", _either(r"except|exception|apvaad|chhod kar|iske alawa",
                          r"अपवाद|के अलावा|को छोड़कर|को छोड़ कर|exception")),
    ("formula", _either(r"formula|equation|samikaran|ratio|anupat",
                        r"सूत्र|फॉर्मूला|फार्मूला|समीकरण|अनुपात|रेशियो")),
    ("exam-claim", _either(r"neet me|exam me|previous year|pyq|puchha gaya|important hai|yaad rakhna",
                           r"नीट में|परीक्षा में|एग्जाम में|पूछा गया|पूछा जाता|इंपॉर्टेंट|इम्पोर्टेन्ट|याद रखना|याद रखिए|ध्यान रखना")),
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
    number = re.compile(rf"(?<![\w.])\d+(\.\d+)?\s?(%|percent|{alt})(?![A-Za-z])"
                        rf"|(?<![\w.])\d+(\.\d+)?\s?(%|{HI_NUMBER_UNITS})", re.I)
    return [("number", number)] + [(k, p) for k, p in CLAIM_PATTERNS if k != "number"]


MAX_CLAIMS = 200


def _clean(text: str) -> str:
    """Drop the replacement character a decoder leaves for a broken byte."""
    return re.sub(r"\s+", " ", text.replace("\ufffd", "")).strip()


def find_claims(segments: list[Segment], *, units: list[str] | None = None,
                confusable: list[tuple[str, str]] | None = None) -> list[dict]:
    """Statements worth an expert's look, one short sentence each (not a whole
    30-second segment), with the words that matched so the app can highlight them."""
    from .transcribe import lines as _lines

    patterns = _patterns(units)
    rows: list[dict] = []
    for a, b, text in _lines(segments, max_dur=12.0, max_chars=220):
        text = _clean(text)
        for kind, pat in patterns:
            m = pat.search(text)
            if m:
                rows.append({"t": round(a, 2), "end": round(b, 2), "kind": kind, "text": text,
                             "match": [m.start(), m.end()]})
                break
        if len(rows) >= MAX_CLAIMS:
            break

    for a_term, b_term in (list(confusable) if confusable else CONFUSABLE):
        ra = re.compile(rf"(?<![a-z0-9]){re.escape(a_term.lower())}(?![a-z0-9])")
        rb = re.compile(rf"(?<![a-z0-9]){re.escape(b_term.lower())}(?![a-z0-9])")
        hits = [s for s in segments if ra.search(s.text.lower()) or rb.search(s.text.lower())]
        for i, s in enumerate(hits):
            near = [o for o in hits[i + 1:] if o.start - s.end < 60]
            if near and bool(ra.search(s.text.lower())) != bool(ra.search(near[0].text.lower())):
                rows.append({"t": round(s.start, 2), "end": round(near[0].end, 2), "kind": "mix-up",
                             "text": f"“{a_term}” and “{b_term}” both used within a minute: confirm each is the right one.",
                             "match": None})
                break
    rows.sort(key=lambda r: r["t"])
    return rows


def write_claims_json(claims: list[dict], path: Path) -> None:
    import json
    path.write_text(json.dumps(claims, ensure_ascii=False), encoding="utf-8")


def build_sheet(segments: list[Segment], path: Path, *, title: str, topic_window: float = 300.0,
                units: list[str] | None = None,
                confusable: list[tuple[str, str]] | None = None,
                exam: str = "NEET", subject: str | None = None,
                claims: list[dict] | None = None) -> Path:
    claims = claims if claims is not None else find_claims(segments, units=units, confusable=confusable)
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

    statements = [c for c in claims if c["kind"] != "mix-up"]
    mixups = [c for c in claims if c["kind"] == "mix-up"]
    lines += ["", "## Statements to verify", ""]
    for c in statements:
        lines.append(f"- [ ] **{hhmmss(c['t'], millis=False)}** · `{c['kind']}` — {c['text']}")
    if not statements:
        lines.append("_No numeric or definitional claims matched._")

    lines += ["", "## Easily-confused term pairs in close proximity", ""]
    for c in mixups:
        lines.append(f"- [ ] **{hhmmss(c['t'], millis=False)}** — {c['text']}")
    if not mixups:
        lines.append("_No confusable pairs clustered together._")
    rows, pairs = len(statements), len(mixups)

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
