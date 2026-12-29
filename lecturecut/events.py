"""Non-speech audio events: sneeze, cough, throat-clear, sniff, drinking, burp.

Uses PANNs (CNN14 trained on AudioSet, 527 classes) over a sliding window.
These classes exist in AudioSet verbatim, which is why this works off the shelf
rather than needing a model trained on your own lectures.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from .util import Detection, merge_intervals

log = logging.getLogger("lecturecut.events")

# AudioSet class name -> (our kind, threshold). Thresholds are deliberately
# different: a sneeze is loud and unambiguous, a sip is quiet and easy to
# confuse with speech, so it needs more confidence before we cut on it.
TARGETS: dict[str, tuple[str, float]] = {
    "Sneeze":            ("sneeze", 0.18),
    "Cough":             ("cough", 0.20),
    "Throat clearing":   ("cough", 0.22),
    "Sniff":             ("sneeze", 0.30),
    "Gargling":          ("drink", 0.30),
    "Burping, eructation": ("drink", 0.25),
    "Hiccup":            ("cough", 0.25),
    "Slurp":             ("drink", 0.25),
    "Drinking, drinkng": ("drink", 0.30),  # AudioSet label has this typo
    "Drink":             ("drink", 0.30),
    "Chewing, mastication": ("drink", 0.35),
}

WINDOW = 2.0   # seconds of audio per classification
HOP = 0.5      # seconds between window starts


def _load_model(device: str):
    try:
        from panns_inference import AudioTagging  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "panns-inference not installed. `pip install panns-inference` "
            "or run with --skip-events."
        ) from exc
    from .paths import PANNS_FILE

    # Explicit path: keeps the checkpoint inside the app folder (portable) and
    # sidesteps panns_inference reading os.environ['HOME'], absent on Windows.
    PANNS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if PANNS_FILE.exists():
        log.info("loading PANNs CNN14 from %s", PANNS_FILE.parent)
    else:
        log.info("downloading PANNs CNN14 (~320 MB, once) to %s", PANNS_FILE.parent)
        _download_panns(PANNS_FILE)
    _modernize_checkpoint(PANNS_FILE)
    return AudioTagging(checkpoint_path=str(PANNS_FILE), device=device)


# Official CNN14 checkpoint (Zenodo record 3987831) and its published checksum.
PANNS_URL = "https://zenodo.org/records/3987831/files/Cnn14_mAP%3D0.431.pth?download=1"
PANNS_MD5 = "541141fa2ee191a88f24a3219fff024e"


def _md5(path: Path) -> str:
    import hashlib
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download_panns(dest: Path) -> None:
    """Download the checkpoint and refuse it unless the checksum matches Zenodo's."""
    import urllib.request
    tmp = dest.with_suffix(".part")
    urllib.request.urlretrieve(PANNS_URL, tmp)
    if _md5(tmp) != PANNS_MD5:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("PANNs checkpoint download is corrupt (checksum mismatch); try again")
    tmp.replace(dest)


def _modernize_checkpoint(path: Path) -> None:
    """The 2019 checkpoint uses PyTorch's legacy (pre-1.6) format, which torch>=2.6
    refuses to load with its safe default (weights_only=True), and panns_inference
    calls torch.load without arguments. Re-save it once in the current format.
    The legacy file is only unpickled after its checksum matches the official one."""
    import torch
    try:
        torch.load(path, map_location="cpu", weights_only=True)
        return  # already in the current format
    except Exception:
        pass
    if _md5(path) != PANNS_MD5:
        path.unlink(missing_ok=True)
        raise RuntimeError("PANNs checkpoint is not the official file (checksum mismatch); "
                           "deleted it, run again to re-download")
    log.info("converting PANNs checkpoint to the current PyTorch format (once)")
    legacy = torch.load(path, map_location="cpu", weights_only=False)  # verified by checksum
    tmp = path.with_suffix(".tmp")
    torch.save({"model": legacy["model"]}, tmp)
    tmp.replace(path)


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    import soundfile as sf  # type: ignore

    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, sr


def detect_events(
    audio: Path,
    *,
    device: str = "cuda",
    window: float = WINDOW,
    hop: float = HOP,
    pad: float = 0.25,
    batch_size: int = 32,
) -> list[Detection]:
    """Slide a window over the audio, score it, keep windows that trip a target
    class, then merge adjacent hits into one detection per event."""
    model = _load_model(device)
    labels = list(model.labels)
    wanted = {name: idx for idx, name in enumerate(labels) if name in TARGETS}
    if not wanted:
        log.warning("no target classes matched this PANNs label set; skipping")
        return []

    wav, sr = _read_wav(audio)
    win_n = int(window * sr)
    hop_n = int(hop * sr)
    if len(wav) < win_n:
        return []

    starts = list(range(0, max(1, len(wav) - win_n + 1), hop_n))
    hits: dict[str, list[tuple[float, float, float]]] = {}

    for b in range(0, len(starts), batch_size):
        chunk_starts = starts[b:b + batch_size]
        batch = np.stack([wav[s:s + win_n] for s in chunk_starts])
        clipwise, _ = model.inference(batch)
        clipwise = np.asarray(clipwise)
        for row, s in zip(clipwise, chunk_starts):
            t0 = s / sr
            for name, idx in wanted.items():
                kind, thr = TARGETS[name]
                score = float(row[idx])
                if score >= thr:
                    hits.setdefault(kind, []).append((t0, t0 + window, score))
        if b % (batch_size * 20) == 0:
            log.debug("events: %d/%d windows", b, len(starts))

    dets: list[Detection] = []
    for kind, rows in hits.items():
        spans = merge_intervals([(a, b) for a, b, _ in rows], gap=hop)
        for a, b in spans:
            inside = [s for st, en, s in rows if st < b and en > a]
            conf = max(inside) if inside else 0.0
            dets.append(Detection(
                start=max(0.0, a - pad), end=b + pad, kind=kind,
                label=kind, confidence=round(conf, 3),
                source="panns", action="cut",
            ))
    log.info("audio events: %s", {k: sum(1 for d in dets if d.kind == k) for k in {d.kind for d in dets}} or "none")
    return dets
