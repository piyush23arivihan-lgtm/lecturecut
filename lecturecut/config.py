"""Config loading: defaults, overlaid with an optional YAML file."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "encoder": "h264_nvenc",
    "cq": 21,
    "device": "cuda",
    "silence": {
        "noise_db": -34.0,
        "detect_min": 0.35,
        "threshold": 2.5,
        "leave": 0.45,
        "head_tail_grace": 2.0,
    },
    "speech": {
        "enabled": True,       # VAD guard: no event/pause cut may touch talking
        "threshold": 0.5,
    },
    "events": {
        "enabled": True,
        "window": 2.0,
        "hop": 0.5,
        "pad": 0.25,
        "batch_size": 32,
    },
    "transcribe": {
        "enabled": True,
        "model": "large-v3",
        "compute_type": "float16",
        "language": None,
        "beam_size": 5,
        "vad": True,
        "batch_size": 16,  # GPU: speech chunks decoded together (3-4x faster); 0 = one by one
    },
    "words": {
        "profanity_list": "wordlists/inappropriate_hinglish.txt",
        "review_list": "wordlists/review_words.txt",
        "filler_list": "wordlists/fillers.txt",
        "filler_action": "review",
        "min_word_prob": 0.45,
        "pad": 0.06,
    },
    "retakes": {
        "enabled": True,
        "min_words": 4,        # shortest phrase that counts as a take
        "similarity": 0.7,     # share of the earlier take found again
        "max_gap": 120.0,      # how far ahead to look for the repeat (s)
        "cut_span": 20.0,      # spans up to this are cut; longer -> review
        "cue_cut_span": 60.0,  # with "ruk ja"/"ek baar aur" inside, cut up to this
    },
    "vision": {
        "enabled": True,
        "fps": 1.0,
        "conf": 0.35,
        "min_gap": 3.0,
        "pad": 0.5,
        "presence_floor": 0.25,
        "require_silence": True,
        "board_protect": True,     # silent but board/screen changing -> review, not cut
        "activity_threshold": 0.01,  # share of pixels changed between frames
        "activity_min_frac": 0.3,    # share of the pause's frames that must be busy
    },
    "plan": {
        "snap_radius": 0.35,
        "min_cut": 0.15,
        "min_event_cut": 0.6,  # speech-free piece of an event cut shorter than this is left in
        "speech_pad": 0.12,    # margin kept around VAD speech
        "merge_gap": 0.30,
        "join_quiet_gap": 1.5,  # two cuts with a speech-free keep up to this long become one
        "protect_speech": True,
        "max_removed_pct": 35.0,
        "min_keep": 0.40,
    },
    "render": {
        "enabled": True,
        "fade": 0.012,
        "preview": False,
        "preview_context": 1.5,
    },
    "report": {
        "fps": 25.0,
        "concept_sheet": True,
        "topic_window": 300.0,
        "srt": True,
    },
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path | None) -> dict:
    if path is None:
        return copy.deepcopy(DEFAULTS)
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise RuntimeError("pyyaml needed to read a config file: pip install pyyaml") from exc
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return _deep_merge(DEFAULTS, data)
