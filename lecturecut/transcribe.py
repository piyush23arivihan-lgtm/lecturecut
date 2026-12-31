"""Word-level transcription with faster-whisper.

Word timestamps are the point: they let us cut exactly one filler word out
without touching the syllable either side of it.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, asdict
from pathlib import Path

log = logging.getLogger("lecturecut.transcribe")

# Default vocabulary hint when no subject profile is given (subjects/*.yaml
# carry their own). Nudges Whisper toward code-switched Hinglish with NEET-Biology vocabulary,
# which markedly improves term spelling (e.g. "glycolysis", "nephron").
HINGLISH_PROMPT = (
    "Yeh ek NEET Biology lecture hai. Topics: cell, mitochondria, photosynthesis, "
    "glycolysis, Krebs cycle, DNA replication, transcription, translation, mitosis, "
    "meiosis, nephron, neuron, hormone, enzyme, genetics, ecology, taxonomy. "
    "Toh chaliye, aaj hum padhenge."
)


@dataclass
class Word:
    start: float
    end: float
    text: str
    prob: float = 1.0


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word]


def load_audio(audio: Path, sr: int = 16000):
    """The audio as a float32 mono array at `sr`, ready for Whisper.

    Handing faster-whisper an array instead of a path keeps PyAV out of it:
    faster-whisper 1.2 calls av.open(..., metadata_errors=...), which PyAV 15+
    no longer accepts, so a path fails with a TypeError on current installs.
    The pipeline's wav is already 16 kHz mono PCM; anything else goes through
    ffmpeg first."""
    import numpy as np
    import soundfile as sf

    try:
        info = sf.info(str(audio))
        if info.samplerate == sr and info.channels == 1:
            data, _ = sf.read(str(audio), dtype="float32")
            return np.ascontiguousarray(data, dtype=np.float32)
    except RuntimeError:
        pass                                   # not something libsndfile reads
    import subprocess
    from .util import require_tool
    require_tool("ffmpeg")
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(audio),
         "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"could not decode {audio}: {proc.stderr.decode(errors='replace')[-500:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def transcribe(
    audio: Path,
    *,
    model_size: str = "large-v3",
    device: str = "cuda",
    compute_type: str = "float16",
    language: str | None = None,
    beam_size: int = 5,
    vad: bool = True,
    initial_prompt: str | None = HINGLISH_PROMPT,
    batch_size: int = 0,
) -> list[Segment]:
    try:
        from faster_whisper import BatchedInferencePipeline, WhisperModel  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "faster-whisper not installed. `pip install faster-whisper` "
            "or run with --skip-transcribe."
        ) from exc

    from .paths import WHISPER_DIR

    WHISPER_DIR.mkdir(parents=True, exist_ok=True)
    log.info("loading whisper %s on %s", model_size, device)
    on_gpu = True
    try:
        model = WhisperModel(model_size, device=device, compute_type=compute_type,
                             download_root=str(WHISPER_DIR))
    except Exception as exc:
        log.warning("%s/%s unavailable (%s); falling back to CPU int8", device, compute_type, exc)
        on_gpu = False
        model = WhisperModel(model_size, device="cpu", compute_type="int8",
                             download_root=str(WHISPER_DIR))

    opts = dict(
        language=language,              # None -> autodetect, right for code-switching
        task="transcribe",
        beam_size=beam_size,
        word_timestamps=True,
        vad_filter=vad,
        vad_parameters={"min_silence_duration_ms": 500} if vad else None,
        initial_prompt=initial_prompt,
        condition_on_previous_text=False,  # stops runaway repetition on long files
    )
    if batch_size > 0 and on_gpu and device != "cpu":
        # Batched: VAD splits speech into chunks that are decoded together on the GPU.
        # Needs VAD; each chunk is decoded independently (no previous-text conditioning).
        log.info("batched transcription, batch_size=%d", batch_size)
        opts["vad_filter"] = True
        seg_iter, info = BatchedInferencePipeline(model=model).transcribe(
            load_audio(audio), batch_size=batch_size, **opts)
    else:
        seg_iter, info = model.transcribe(load_audio(audio), **opts)
    log.info("detected language: %s (p=%.2f)", info.language, info.language_probability)

    out: list[Segment] = []
    for s in seg_iter:
        words = [
            Word(start=w.start, end=w.end, text=w.word.strip(), prob=getattr(w, "probability", 1.0) or 1.0)
            for w in (s.words or [])
            if w.start is not None and w.end is not None
        ]
        out.append(Segment(start=s.start, end=s.end, text=s.text.strip(), words=words))
    log.info("transcribed %d segments, %d words", len(out), sum(len(s.words) for s in out))
    return out


def save(segments: list[Segment], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {"start": s.start, "end": s.end, "text": s.text,
         "words": [asdict(w) for w in s.words]}
        for s in segments
    ]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def load(path: Path) -> list[Segment]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        Segment(start=s["start"], end=s["end"], text=s["text"],
                words=[Word(**w) for w in s["words"]])
        for s in raw
    ]


def lines(segments: list[Segment], *, max_dur: float = 6.0, max_chars: int = 90,
          pause: float = 0.6) -> list[tuple[float, float, str]]:
    """Readable subtitle lines from word timings: broken at sentence ends, pauses
    and length. Batched decoding returns 20-40 s segments, unreadable as one
    subtitle. Segments without words are used as they are."""
    out: list[tuple[float, float, str]] = []
    for s in segments:
        ws = [w for w in s.words if w.end > w.start and w.text.replace("\ufffd", "").strip()]
        if not ws:
            if s.text.strip():
                out.append((s.start, s.end, s.text.strip()))
            continue
        cur: list[Word] = []

        def flush() -> None:
            if cur:
                out.append((cur[0].start, cur[-1].end,
                            " ".join(w.text.replace("\ufffd", "").strip() for w in cur)))
                cur.clear()

        for w in ws:
            if cur and (w.start - cur[-1].end >= pause or w.end - cur[0].start > max_dur
                        or sum(len(x.text) + 1 for x in cur) + len(w.text) > max_chars):
                flush()
            cur.append(w)
            if w.text.strip().endswith((".", "?", "!", "\u0964")) and w.end - cur[0].start >= 1.5:
                flush()
        flush()
    return out


def write_srt(segments: list[Segment], path: Path) -> None:
    from .util import hhmmss

    out = []
    for i, (a, b, text) in enumerate(lines(segments), 1):
        out += [str(i), f"{hhmmss(a).replace('.', ',')} --> {hhmmss(b).replace('.', ',')}", text, ""]
    path.write_text("\n".join(out), encoding="utf-8")


def write_txt(segments: list[Segment], path: Path, *, title: str = "") -> None:
    """Plain transcript, one timed line each, for reading or pasting into a doc."""
    from .util import hhmmss

    body = [f"[{hhmmss(a, millis=False)}] {text}" for a, b, text in lines(segments)]
    head = [title, ""] if title else []
    path.write_text("\n".join(head + body) + "\n", encoding="utf-8")


def write_lines_json(segments: list[Segment], path: Path) -> None:
    """Compact [[start, end, text], ...] for the web app's transcript view."""
    rows = [[round(a, 2), round(b, 2), text] for a, b, text in lines(segments)]
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def to_edited_timeline(segments: list[Segment], cuts: list[tuple[float, float]]) -> list[Segment]:
    """The transcript as heard in the edited video: words inside a cut are gone,
    later words move earlier by the time removed before them."""
    cuts = sorted(cuts)

    def removed_before(t: float) -> float:
        return sum(min(b, t) - a for a, b in cuts if a < t)

    def inside(t: float) -> bool:
        return any(a <= t < b for a, b in cuts)

    out: list[Segment] = []
    for s in segments:
        ws = [Word(start=w.start - removed_before(w.start), end=w.end - removed_before(w.end),
                   text=w.text, prob=w.prob)
              for w in s.words if not inside((w.start + w.end) / 2)]
        if ws:
            out.append(Segment(start=ws[0].start, end=ws[-1].end,
                               text=" ".join(w.text.strip() for w in ws), words=ws))
        elif not s.words and not inside((s.start + s.end) / 2):
            out.append(Segment(start=s.start - removed_before(s.start), end=s.end - removed_before(s.end),
                               text=s.text, words=[]))
    return out
