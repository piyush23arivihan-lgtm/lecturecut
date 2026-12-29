"""Subject profiles: what changes between Biology, Physics, Chemistry, ...

Each subject is one YAML file in `<app>/subjects/`. The pipeline itself is the
same for every subject; a profile only supplies subject knowledge (Whisper
vocabulary, units and confusable pairs for the concept sheet, the exam name)
and a few config overrides, such as a longer pause threshold where teachers
write on the board in silence.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import _deep_merge
from .paths import ROOT

SUBJECTS_DIR = ROOT / "subjects"
_ID = re.compile(r"^[a-z][a-z0-9_-]{1,40}$")


def available() -> list[str]:
    return sorted(p.stem for p in SUBJECTS_DIR.glob("*.yaml") if _ID.match(p.stem))


def load(subject: str) -> dict:
    sid = (subject or "").strip().lower()
    if not _ID.match(sid) or not (SUBJECTS_DIR / f"{sid}.yaml").exists():
        raise ValueError(f"unknown subject {subject!r}; available: {', '.join(available()) or 'none'}")
    import yaml  # type: ignore
    data = yaml.safe_load((SUBJECTS_DIR / f"{sid}.yaml").read_text(encoding="utf-8")) or {}
    data["id"] = sid
    data.setdefault("name", sid.title())
    data.setdefault("exam", "NEET")
    data["confusable"] = [tuple(p) for p in data.get("confusable") or [] if len(p) == 2]
    data["claim_units"] = [str(u) for u in data.get("claim_units") or []]
    return data


def apply(cfg: dict, subject: str | None) -> dict:
    """cfg with the subject's overrides merged in and the profile attached as
    cfg["subject_profile"]. No subject: cfg unchanged."""
    if not subject:
        return cfg
    prof = load(subject)
    out = _deep_merge(cfg, prof.get("config") or {})
    out["subject_profile"] = {k: v for k, v in prof.items() if k != "config"}
    return out
