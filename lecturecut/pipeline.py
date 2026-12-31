"""Stage-based pipeline with on-disk state, so an interrupted batch resumes
instead of re-transcribing eight hours of video."""
from __future__ import annotations

import hashlib
import json
import os
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from . import concepts, cut, events, merge, plan as planner, report, retakes, silence, speech, transcribe, vision, words
from .util import Detection, duration_of

log = logging.getLogger("lecturecut.pipeline")

def plan_cuts_for_hash(p) -> list[tuple[float, float]]:
    return p.cuts


STAGES = ["merge", "audio", "silence", "speech", "events", "transcribe", "words", "vision", "plan", "render", "report"]


@dataclass
class Job:
    name: str
    parts: list[Path]
    outdir: Path

    @property
    def work(self) -> Path:
        return self.outdir / ".work" / self.name

    @property
    def state_path(self) -> Path:
        return self.work / "state.json"

    def load_state(self) -> dict:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                log.warning("state file corrupt, starting over")
        return {"done": [], "files": {}}

    def save_state(self, st: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(st, indent=1), encoding="utf-8")


def _dets_path(job: Job, stage: str) -> Path:
    return job.work / f"det_{stage}.json"


def _save_dets(path: Path, dets: list[Detection]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([d.to_dict() for d in dets], ensure_ascii=False), encoding="utf-8")


def _load_dets(path: Path) -> list[Detection]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for r in raw:
        r.pop("duration", None)
        out.append(Detection(**r))
    return out


def _cascade(force: set[str]) -> set[str]:
    """Forcing a stage must invalidate everything downstream of it, or you get
    an edited video that no longer matches its own plan."""
    if not force:
        return force
    first = min(STAGES.index(s) for s in force if s in STAGES)
    return set(STAGES[first:]) | force


# Human-readable stage names and rough share of total time, so a UI can show
# meaningful progress instead of a spinner.
STAGE_INFO: dict[str, tuple[str, float]] = {
    "merge":      ("Joining the parts together", 0.05),
    "audio":      ("Pulling out the audio", 0.03),
    "silence":    ("Finding long pauses", 0.04),
    "speech":     ("Marking where you are talking", 0.03),
    "events":     ("Listening for sneezes, coughs, sipping", 0.18),
    "transcribe": ("Writing out everything that was said", 0.40),
    "words":      ("Checking for inappropriate words", 0.02),
    "vision":     ("Checking when you left the frame", 0.10),
    "plan":       ("Deciding what to cut", 0.01),
    "render":     ("Making the edited video", 0.15),
    "report":     ("Writing the report", 0.02),
}


def process(job: Job, cfg: dict, *, force: list[str] | None = None,
            dry_run: bool = False, on_event=None) -> dict:
    force = _cascade(set(force or []))

    def emit(stage: str, status: str, **extra) -> None:
        if on_event:
            label, _ = STAGE_INFO.get(stage, (stage, 0.0))
            try:
                on_event({"job": job.name, "stage": stage, "label": label,
                          "status": status, **extra})
            except Exception:       # a UI must never break the pipeline
                log.debug("on_event raised", exc_info=True)

    st = job.load_state()
    done = set(st["done"]) - force
    job.work.mkdir(parents=True, exist_ok=True)
    job.outdir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def mark(stage: str) -> None:
        if stage not in st["done"]:
            st["done"].append(stage)
        job.save_state(st)
        emit(stage, "done")

    def skip(stage: str) -> bool:
        if stage in done:
            log.info("[%s] %s: cached", job.name, stage)
            emit(stage, "cached")
            return True
        emit(stage, "running")
        return False

    # ---- merge -------------------------------------------------------
    merged = job.work / f"{job.name}_merged.mp4"
    if not (skip("merge") and merged.exists()):
        if len(job.parts) == 1:
            merged = job.parts[0]
        else:
            merge.merge(job.parts, merged, job.work,
                        encoder=cfg["encoder"], cq=cfg["cq"])
        st["files"]["merged"] = str(merged)
        mark("merge")
    else:
        merged = Path(st["files"].get("merged", merged))
    total = duration_of(merged)
    log.info("[%s] source duration %.1fs", job.name, total)

    # ---- audio -------------------------------------------------------
    wav = job.work / f"{job.name}.wav"
    if not (skip("audio") and wav.exists()):
        merge.extract_audio(merged, wav)
        mark("audio")

    # ---- silence -----------------------------------------------------
    sil_path = job.work / "silences.json"
    if not (skip("silence") and sil_path.exists()):
        sc = cfg["silence"]
        sils = silence.find_silences(wav, noise_db=sc["noise_db"], min_dur=sc["detect_min"])
        sil_path.write_text(json.dumps(sils), encoding="utf-8")
        mark("silence")
    sils = [tuple(x) for x in json.loads(sil_path.read_text(encoding="utf-8"))]

    sc = cfg["silence"]
    detections: list[Detection] = silence.long_pause_detections(
        sils, threshold=sc["threshold"], leave=sc["leave"],
        total=total, head_tail_grace=sc["head_tail_grace"],
    )

    # ---- speech guard (VAD) ------------------------------------------
    sp_path = job.work / "speech.json"
    speech_spans: list[tuple[float, float]] = []
    spc = cfg.get("speech", {})
    if spc.get("enabled", True):
        if not (skip("speech") and sp_path.exists()):
            try:
                spans = speech.find_speech(wav, threshold=spc.get("threshold", 0.5))
            except RuntimeError as exc:
                log.warning("[%s] speech guard skipped: %s", job.name, exc)
                spans = []
            sp_path.write_text(json.dumps([[round(a, 3), round(b, 3)] for a, b in spans]), encoding="utf-8")
            mark("speech")
        speech_spans = [tuple(x) for x in json.loads(sp_path.read_text(encoding="utf-8"))]

    # ---- audio events -------------------------------------------------
    ev_path = _dets_path(job, "events")
    if cfg["events"]["enabled"]:
        if not (skip("events") and ev_path.exists()):
            ec = cfg["events"]
            try:
                ev = events.detect_events(
                    wav, device=cfg["device"], window=ec["window"], hop=ec["hop"],
                    pad=ec["pad"], batch_size=ec["batch_size"],
                )
            except RuntimeError as exc:
                log.warning("[%s] events skipped: %s", job.name, exc)
                ev = []
            _save_dets(ev_path, ev)
            mark("events")
        detections += _load_dets(ev_path)

    # ---- transcribe ---------------------------------------------------
    tr_path = job.work / "transcript.json"
    segments: list[transcribe.Segment] = []
    if cfg["transcribe"]["enabled"]:
        if not (skip("transcribe") and tr_path.exists()):
            tc = cfg["transcribe"]
            try:
                prompt = (cfg.get("subject_profile") or {}).get("whisper_prompt") or transcribe.HINGLISH_PROMPT
                segs = transcribe.transcribe(
                    wav, model_size=tc["model"], device=cfg["device"],
                    compute_type=tc["compute_type"], language=tc["language"],
                    beam_size=tc["beam_size"], vad=tc["vad"], initial_prompt=prompt,
                    batch_size=int(tc.get("batch_size") or 0),
                )
                transcribe.save(segs, tr_path)
            except RuntimeError as exc:
                log.warning("[%s] transcription skipped: %s", job.name, exc)
                tr_path.write_text("[]", encoding="utf-8")
            mark("transcribe")
        segments = transcribe.load(tr_path)

    # ---- words --------------------------------------------------------
    wd_path = _dets_path(job, "words")
    if segments:
        if not (skip("words") and wd_path.exists()):
            wc = cfg["words"]
            root = Path(__file__).resolve().parent.parent
            prof = words.load_wordlist(Path(wc["profanity_list"]) if Path(wc["profanity_list"]).is_absolute()
                                       else root / wc["profanity_list"])
            fill = words.load_wordlist(Path(wc["filler_list"]) if Path(wc["filler_list"]).is_absolute()
                                       else root / wc["filler_list"])
            rl = wc.get("review_list")
            rev = words.load_wordlist(Path(rl) if Path(rl).is_absolute() else root / rl) if rl else []
            wdets = words.find_words(
                segments, profanity=prof, fillers=fill, review_words=rev, pad=wc["pad"],
                filler_action=wc["filler_action"], min_word_prob=wc["min_word_prob"],
            )
            _save_dets(wd_path, wdets)
            mark("words")
        detections += _load_dets(wd_path)

    # ---- retakes (cheap, recomputed every run so config changes apply) ----
    rt = cfg.get("retakes", {})
    if segments and rt.get("enabled", True):
        detections += retakes.find_retakes(
            segments, min_words=rt["min_words"], similarity=rt["similarity"],
            max_gap=rt["max_gap"], cut_span=rt["cut_span"], cue_cut_span=rt["cue_cut_span"],
        )

    # ---- vision -------------------------------------------------------
    vi_path = _dets_path(job, "vision")
    act_path = job.work / "activity.json"
    if cfg["vision"]["enabled"]:
        vc = cfg["vision"]
        if not (skip("vision") and vi_path.exists() and act_path.exists()):
            activity: list[tuple[float, float]] = []
            try:
                vdets = vision.detect_offscreen(
                    merged, fps=vc["fps"], device=cfg["device"], conf=vc["conf"],
                    min_gap=vc["min_gap"], pad=vc["pad"],
                    presence_floor=vc["presence_floor"],
                    silences=sils, require_silence=vc["require_silence"],
                    activity=activity,
                )
            except RuntimeError as exc:
                log.warning("[%s] vision skipped: %s", job.name, exc)
                vdets = []
            _save_dets(vi_path, vdets)
            act_path.write_text(json.dumps([[round(t, 2), round(x, 4)] for t, x in activity]), encoding="utf-8")
            mark("vision")
        detections += _load_dets(vi_path)
        if vc.get("board_protect", True):
            activity = [tuple(x) for x in json.loads(act_path.read_text(encoding="utf-8"))]
            vision.board_work_review(detections, activity, threshold=vc.get("activity_threshold", 0.01),
                                     min_frac=vc.get("activity_min_frac", 0.3))

    # ---- plan ----------------------------------------------------------
    pc = cfg["plan"]
    kw = dict(
        total=total, silences=sils, segments=segments, speech_spans=speech_spans,
        snap_radius=pc["snap_radius"], min_cut=pc["min_cut"], merge_gap=pc["merge_gap"],
        min_event_cut=pc.get("min_event_cut", 0.6), speech_pad=pc.get("speech_pad", 0.12),
        join_quiet_gap=pc.get("join_quiet_gap", 1.5),
        protect_speech=pc["protect_speech"], min_keep=pc["min_keep"],
    )
    over_budget = False
    try:
        cut_plan = planner.build_plan(detections, max_removed_pct=pc["max_removed_pct"], **kw)
    except ValueError as exc:
        # Still produce the report: an over-budget plan is exactly the case
        # where you need to see what was flagged in order to fix a threshold.
        over_budget = True
        cut_plan = planner.build_plan(detections, max_removed_pct=float("inf"), **kw)
        log.error("[%s] %s", job.name, exc)
        log.error("[%s] reports written anyway; NO video rendered. Open the HTML "
                  "report, find the over-eager category, adjust, then rerun.", job.name)
    mark("plan")

    # The rendered file is only valid for the exact cut list that produced it.
    # Config tweaks change the plan without touching stage state, so compare a
    # fingerprint rather than trusting the "render" cache flag.
    fingerprint = hashlib.sha1(
        json.dumps([[round(a, 3), round(b, 3)] for a, b in plan_cuts_for_hash(cut_plan)]).encode()
    ).hexdigest()[:16]
    if st.get("plan_hash") != fingerprint:
        if "render" in st["done"]:
            log.info("[%s] plan changed; edited video will be re-rendered", job.name)
            st["done"].remove("render")
        done.discard("render")
        st["plan_hash"] = fingerprint
        job.save_state(st)

    # ---- reports --------------------------------------------------------
    rc = cfg["report"]
    base = job.outdir / job.name
    edited = base.with_name(f"{job.name}_edited.mp4")
    report.write_csv(cut_plan, base.with_name(f"{job.name}_flags.csv"))
    report.write_markers_csv(cut_plan, base.with_name(f"{job.name}_markers.csv"), fps=rc["fps"])
    report.write_edl(cut_plan, base.with_name(f"{job.name}.edl"), title=job.name, fps=rc["fps"])
    report.write_json(cut_plan, base.with_name(f"{job.name}_plan.json"),
                      extra={"source": str(merged), "parts": [str(p) for p in job.parts]})
    # Detections are timed against the SOURCE, so the player must load the
    # merged source - pointing it at the edited file would make every
    # timestamp land in the wrong place.
    try:
        # ".." is fine for a file:// player, so single-part lectures (whose
        # source sits outside the output folder) still get a working player.
        video_rel = os.path.relpath(merged, base.parent).replace(os.sep, "/")
    except ValueError:          # different drive on Windows
        video_rel = None
    report.write_html(
        cut_plan, base.with_name(f"{job.name}_report.html"), title=job.name,
        video_rel=video_rel,
    )
    if segments and rc["srt"]:
        transcribe.write_srt(segments, base.with_name(f"{job.name}.srt"))
    if segments:
        transcribe.write_txt(segments, base.with_name(f"{job.name}_transcript.txt"), title=job.name)
        transcribe.write_lines_json(segments, base.with_name(f"{job.name}_transcript.json"))
    if segments and rc["concept_sheet"]:
        prof = cfg.get("subject_profile") or {}
        claims = concepts.find_claims(segments, units=prof.get("claim_units"), confusable=prof.get("confusable"))
        concepts.write_claims_json(claims, base.with_name(f"{job.name}_claims.json"))
        concepts.build_sheet(segments, base.with_name(f"{job.name}_concept_review.md"),
                             title=job.name, topic_window=rc["topic_window"],
                             units=prof.get("claim_units"), confusable=prof.get("confusable"),
                             exam=prof.get("exam", "NEET"), subject=prof.get("name"), claims=claims)
    mark("report")

    # ---- render ----------------------------------------------------------
    if cfg["render"]["enabled"] and not dry_run and not over_budget:
        if not (skip("render") and edited.exists()):
            cut.render(merged, cut_plan, edited, job.work,
                       encoder=cfg["encoder"], cq=cfg["cq"], fade=cfg["render"]["fade"])
            mark("render")
        if cfg["render"]["preview"]:
            cut.render_preview(merged, cut_plan,
                               base.with_name(f"{job.name}_cuts_preview.mp4"),
                               context=cfg["render"]["preview_context"])

    summary = cut_plan.summary()
    summary["name"] = job.name
    summary["subject"] = (cfg.get("subject_profile") or {}).get("id")
    summary["over_budget"] = over_budget
    summary["outputs"] = {
        "report": f"{job.name}_report.html",
        "preview": f"{job.name}_cuts_preview.mp4" if cfg["render"].get("preview") else None,
        "edited": f"{job.name}_edited.mp4" if (cfg["render"]["enabled"] and not over_budget) else None,
        "concepts": f"{job.name}_concept_review.md" if (segments and rc["concept_sheet"]) else None,
        "flags_csv": f"{job.name}_flags.csv",
        "edl": f"{job.name}.edl",
    }
    summary["elapsed_s"] = round(time.time() - t0, 1)
    summary["outdir"] = str(job.outdir)
    log.info("[%s] done in %.0fs - removed %.1f%% over %d cuts",
             job.name, summary["elapsed_s"], summary["removed_pct"], summary["num_cuts"])
    return summary
