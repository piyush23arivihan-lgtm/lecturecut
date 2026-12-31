"""Where the teacher is talking, from a voice-activity detector (Silero VAD).

The planner must never cut across speech. Whisper's word timings alone are not
enough for that: words it drops or is unsure of leave holes, and an event
detector that fires on a voiced sound then cuts straight through a sentence.
Silero runs on the CPU in a minute or two per lecture hour and ships inside
faster-whisper, so this adds no model download.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("lecturecut.speech")

SR = 16000


def _read_16k(path: Path) -> np.ndarray:
    import soundfile as sf  # type: ignore

    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != SR:
        # linear resample is plenty for a speech/no-speech decision
        n = int(round(len(data) * SR / sr))
        data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)
    return data


def find_speech(
    audio: Path,
    *,
    threshold: float = 0.5,
    min_silence_ms: int = 150,
    min_speech_ms: int = 300,
) -> list[tuple[float, float]]:
    """Speech spans in seconds, unpadded (the planner adds its own margin).
    Blips under `min_speech_ms` are dropped: on their own they are mostly a
    cough or a cup touching the table, and a short word is still guarded by
    its Whisper timing."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("faster-whisper not installed; speech guard unavailable") from exc

    wav = _read_16k(audio)
    ts = get_speech_timestamps(wav, VadOptions(
        threshold=threshold, min_silence_duration_ms=min_silence_ms,
        min_speech_duration_ms=min_speech_ms, speech_pad_ms=0,
    ))
    spans = [(t["start"] / SR, t["end"] / SR) for t in ts]
    log.info("speech: %d spans, %.1f min", len(spans), sum(b - a for a, b in spans) / 60)
    return spans
