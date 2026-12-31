"""Logic tests that need no GPU, no models and no real footage."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lecturecut.util import Detection, merge_intervals, invert_intervals, hhmmss, timecode
from lecturecut.plan import build_plan, _snap, _subtract
from lecturecut.transcribe import Segment, Word
from lecturecut.words import normalise, find_words
from lecturecut import report, concepts

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  pass  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILS.append(name)


print("\n[intervals]")
check("merge adjacent", merge_intervals([(0, 1), (1.1, 2)], gap=0.2) == [(0, 2)])
check("merge disjoint", merge_intervals([(0, 1), (5, 6)]) == [(0, 1), (5, 6)])
check("merge nested", merge_intervals([(0, 10), (2, 3)]) == [(0, 10)])
check("merge drops empty", merge_intervals([(1, 1), (2, 3)]) == [(2, 3)])
check("merge unsorted", merge_intervals([(5, 6), (0, 1)]) == [(0, 1), (5, 6)])
check("invert basic", invert_intervals([(2, 4)], 10) == [(0, 2), (4, 10)])
check("invert at zero", invert_intervals([(0, 3)], 10) == [(3, 10)])
check("invert to end", invert_intervals([(7, 10)], 10) == [(0, 7)])
check("invert nothing", invert_intervals([], 10) == [(0, 10)])
check("invert everything", invert_intervals([(0, 10)], 10) == [])
check("invert overlapping", invert_intervals([(1, 5), (3, 7)], 10) == [(0, 1), (7, 10)])
check("subtract middle", _subtract((0, 10), [(4, 6)]) == [(0, 4), (6, 10)])
check("subtract all", _subtract((0, 10), [(0, 10)]) == [])
check("subtract none", _subtract((0, 10), [(20, 30)]) == [(0, 10)])

print("\n[timecode]")
check("hhmmss", hhmmss(3661.5) == "01:01:01.500", hhmmss(3661.5))
check("hhmmss short", hhmmss(65, millis=False) == "00:01:05")
check("hhmmss negative clamps", hhmmss(-5, millis=False) == "00:00:00")
check("timecode 25fps", timecode(1.44, 25) == "00:00:01:11", timecode(1.44, 25))
check("timecode hour", timecode(3600, 25) == "01:00:00:00", timecode(3600, 25))

print("\n[snap]")
sil = [(4.9, 5.4), (20.0, 22.0)]
check("snaps into silence", abs(_snap(5.0, sil, 0.4, prefer="start") - 5.0) < 1e-9)
check("snaps to near edge", abs(_snap(4.75, sil, 0.4, prefer="start") - 4.9) < 1e-9, _snap(4.75, sil, 0.4, prefer="start"))
check("leaves far point", abs(_snap(12.0, sil, 0.4, prefer="start") - 12.0) < 1e-9)

print("\n[normalise - Hinglish folding]")
check("bakwaas==bakwas", normalise("bakwaas") == normalise("bakwas"), normalise("bakwaas"))
check("yaar==yar", normalise("yaar") == normalise("yar"))
check("accha==acha", normalise("accha") == normalise("acha"))
check("strips punctuation", normalise("Matlab,") == "matlab")
check("keeps devanagari", "बकवास" in normalise("बकवास"))
check("ph->f", normalise("phir") == normalise("fir"))

print("\n[word detection]")
segs = [
    Segment(0, 4, "toh beta yeh bakwaas hai", [
        Word(0.0, 0.4, "toh", 0.9), Word(0.5, 0.9, "beta", 0.9),
        Word(1.0, 1.3, "yeh", 0.9), Word(1.4, 2.0, "bakwas", 0.95),
        Word(2.1, 2.4, "hai", 0.9),
    ]),
    Segment(5, 8, "basically mitochondria", [
        Word(5.0, 5.8, "basically", 0.9), Word(6.0, 7.2, "mitochondria", 0.98),
    ]),
    Segment(9, 10, "low conf word", [Word(9.0, 9.5, "bakwas", 0.10)]),
]
prof = [(re.compile(r"^bakwas$"), "bakwaas")]
fill = [(re.compile(r"^basicaly$"), "basically"), (re.compile(r"^toh$"), "toh")]
dets = find_words(segs, profanity=prof, fillers=fill)
prof_d = [d for d in dets if d.kind == "profanity"]
fill_d = [d for d in dets if d.kind == "filler"]
check("finds profanity", len(prof_d) == 1, [d.label for d in prof_d])
check("profanity timed right", abs(prof_d[0].start - 1.34) < 0.02, prof_d[0].start)
check("profanity action=cut", prof_d[0].action == "cut")
check("ignores low-confidence word", all(d.start < 9 for d in prof_d))
check("finds fillers", len(fill_d) == 2, [d.label for d in fill_d])
check("filler action=review", all(d.action == "review" for d in fill_d))
check("carries context", "mitochondria" in [d.text for d in fill_d][-1])

print("\n[retakes]")
from lecturecut.retakes import find_retakes


def seg(t0, text, step=0.4, prob=0.9):
    ws = [Word(t0 + i * step, t0 + i * step + step * 0.8, w, prob) for i, w in enumerate(text.split())]
    return Segment(ws[0].start, ws[-1].end, text, ws)


intro = "main aapki Srishti mam aur hamari team Arivihan lekar aayi hai"
r1 = find_retakes([seg(0, intro), seg(6, "accha ek second"), seg(10, intro + " ek naya batch"),
                   seg(20, "toh shuru karte hain")])
check("retake found", len(r1) == 1, r1)
check("retake cuts first take up to the last", r1 and abs(r1[0].start - 0) < 0.1 and abs(r1[0].end - 10) < 0.1,
      [(d.start, d.end) for d in r1])
check("short retake is cut", r1 and r1[0].action == "cut")

r2 = find_retakes([seg(0, intro), seg(12, intro), seg(24, intro + " aaj")])
check("three takes keep the last", len(r2) == 1 and abs(r2[0].end - 24) < 0.1, [(d.start, d.end) for d in r2])

abandoned = "doosra kaam apne ko kya karna hai"
r3 = find_retakes([seg(0, "doosra kaam apne ko"), seg(3, abandoned + " dhyan se suniye")], min_words=4)
check("abandoned half-sentence counts", len(r3) == 1, r3)

r4 = find_retakes([seg(0, intro), seg(5, "ruk ja ruk ja ek baar aur"), seg(40, intro)])
check("restart cue allows a longer cut", r4 and r4[0].action == "cut" and "cue" in r4[0].label,
      [(d.action, d.label) for d in r4])

r5 = find_retakes([seg(0, intro), seg(30, "beech mein padhai " * 5), seg(70, intro)])
check("long span without cue is review only", r5 and r5[0].action == "review", [(d.action) for d in r5])

r6 = find_retakes([seg(0, "mitochondria cell ka powerhouse hai"), seg(5, "ribosome protein banata hai"),
                   seg(10, "nucleus mein DNA hota hai")])
check("different sentences are not retakes", r6 == [], r6)

r7 = find_retakes([seg(0, "haan ji"), seg(2, "haan ji")])
check("too-short phrases ignored", r7 == [], r7)

pr = build_plan(r1, total=30.0, silences=[], segments=[seg(0, intro)])
check("speech protection does not undo a retake", len(pr.cuts) == 1 and pr.cuts[0][1] > 9, pr.cuts)

print("\n[planner]")
silences = [(10.0, 15.0), (30.0, 30.5), (50.0, 53.0)]
raw = [
    Detection(10.2, 14.8, "silence", "4.6s pause"),
    Detection(50.2, 52.8, "silence", "2.6s pause"),
    Detection(20.0, 21.0, "sneeze", "sneeze", 0.6),
    Detection(5.0, 5.3, "filler", "basically", action="review"),
]
speech = [Segment(19.0, 23.0, "speaking", [Word(19.0, 23.0, "speaking", 0.9)])]
p = build_plan(raw, total=120.0, silences=silences, segments=speech)
check("silence cuts kept", len(p.cuts) == 2, p.cuts)
check("sneeze over speech dropped", not any(abs(a - 20.0) < 0.5 for a, _ in p.cuts), p.cuts)
check("review not cut", all(not (a <= 5.1 <= b) for a, b in p.cuts))
check("keeps cover timeline", abs(p.kept + p.removed - 120.0) < 1e-6, (p.kept, p.removed))
check("summary pct", 5 < p.summary()["removed_pct"] < 8, p.summary()["removed_pct"])
check("detections retained", len(p.detections) == 3, len(p.detections))

p2 = build_plan([Detection(0, 1, "silence")], total=100.0, silences=[], segments=None)
check("no snap without silences", p2.cuts == [(0.0, 1.0)], p2.cuts)

try:
    build_plan([Detection(0, 90, "silence")], total=100.0, silences=[], max_removed_pct=35.0)
    check("budget guard fires", False)
except ValueError as e:
    check("budget guard fires", "remove" in str(e).lower())

tiny = build_plan(
    [Detection(0, 10, "silence"), Detection(10.2, 20, "silence")],
    total=30.0, silences=[], merge_gap=0.05, min_keep=0.5, max_removed_pct=95.0,
)
check("keep-sliver folded in", len(tiny.keeps) == 1, tiny.keeps)

print("\n[reports]")
import tempfile
out = Path(tempfile.gettempdir()) / "lcrep"; out.mkdir(exist_ok=True)
rp = build_plan(raw, total=120.0, silences=silences, segments=speech)
report.write_csv(rp, out / "f.csv")
report.write_markers_csv(rp, out / "m.csv")
report.write_edl(rp, out / "t.edl", title="Test")
report.write_json(rp, out / "p.json")
report.write_html(rp, out / "r.html", title="Test Lecture", video_rel="v.mp4")
check("csv written", (out / "f.csv").stat().st_size > 100)
check("edl has events", (out / "t.edl").read_text().count("AA/V") == len(rp.keeps))
check("html standalone", "<video" in (out / "r.html").read_text())
check("html escapes", "<script>alert" not in (out / "r.html").read_text())
import json as _j
check("json round-trips", len(_j.loads((out / "p.json").read_text())["keeps"]) == len(rp.keeps))

concepts.build_sheet(
    [Segment(0, 5, "46 chromosomes hote hain, isko diploid kehte hain", []),
     Segment(60, 65, "mitosis me ye hamesha hota hai", []),
     Segment(80, 85, "meiosis alag hai", [])],
    out / "c.md", title="Test",
)
md = (out / "c.md").read_text()
check("concept sheet claims", "chromosomes" in md and "- [ ]" in md)
check("concept sheet confusables", "mitosis" in md.lower() and "meiosis" in md.lower())
check("concept sheet topic map", "Topic map" in md)

print("\n[wordlists: phrases, review words, false positives]")
from lecturecut.words import load_wordlist
ROOT = Path(__file__).resolve().parent.parent
prof_real = load_wordlist(ROOT / "wordlists" / "inappropriate_hinglish.txt")
rev_real = load_wordlist(ROOT / "wordlists" / "review_words.txt")
teach = [seg(0, "isko chhod do aur restriction enzyme DNA ko cut karta hai"),
         seg(10, "ek baar aur dekhte hain"), seg(20, "yeh bakwas hai")]
wd = find_words(teach, profanity=prof_real, fillers=[], review_words=rev_real)
cut_words = [d.label for d in wd if d.action == "cut"]
check("'chhod do' is not profanity", not any("chod" in x for x in cut_words), cut_words)
check("teaching 'cut' is never cut", all("cut" not in x for x in cut_words), cut_words)
check("'cut' is flagged for review", any(d.kind == "review_word" and "cut" in d.label for d in wd))
check("phrase 'ek baar aur' matches 3 words",
      any(d.kind == "review_word" and d.label == "ek baar aur" and d.end - d.start > 0.8 for d in wd),
      [(d.label, round(d.end - d.start, 2)) for d in wd])
check("real profanity still cut", any(d.action == "cut" and "bakwas" in d.label for d in wd))

print("\n[subjects]")
from lecturecut import subjects
from lecturecut.config import load_config
have = subjects.available()
check("three subjects ship", {"biology", "physics", "chemistry"} <= set(have), have)
phy = subjects.apply(load_config(None), "physics")
check("physics waits longer before cutting a pause", phy["silence"]["threshold"] >= 4.0)
check("profile attached", phy["subject_profile"]["name"] == "Physics" and phy["subject_profile"]["whisper_prompt"])
check("no subject leaves config alone", "subject_profile" not in subjects.apply(load_config(None), None))
try:
    subjects.load("../etc/passwd"); bad = False
except ValueError:
    bad = True
check("rejects unknown / unsafe subject id", bad)
from lecturecut.worker import job_config
jc = job_config(load_config(None), {"subject": "chemistry", "pause": 3.0})
check("worker: form setting beats subject default", jc["silence"]["threshold"] == 3.0)
check("worker: subject applied", jc["subject_profile"]["id"] == "chemistry")
chem = subjects.load("chemistry")
concepts.build_sheet(
    [Segment(0, 5, "iska molar mass 98 g/mol hota hai", []),
     Segment(10, 15, "yeh decision lena hai, react karta hai", []),
     Segment(30, 35, "anode pe oxidation hota hai", []),
     Segment(50, 55, "cathode pe reduction", [])],
    out / "chem.md", title="Chem", units=chem["claim_units"], confusable=chem["confusable"],
    exam=chem["exam"], subject=chem["name"])
cm = (out / "chem.md").read_text(encoding="utf-8")
check("chemistry unit claim found", "98 g/mol" in cm)
check("confusable needs whole words ('decision' is not 'cis')", "“cis”" not in cm)
check("chemistry confusable found", "“anode”" in cm)

print("\n[board-work protection]")
from lecturecut.vision import board_work_review
pause = Detection(10, 20, "silence", label="10.0s pause")
idle = Detection(40, 50, "silence", label="10.0s pause")
act = [(t, 0.05 if 10 <= t <= 20 else 0.001) for t in range(0, 60)]
n = board_work_review([pause, idle], act)
check("writing on board -> review", pause.action == "review" and "board" in pause.label)
check("idle pause still cut", idle.action == "cut")
check("counts downgrades", n == 1)

print("\n[accuracy evaluation]")
from lecturecut import evaluate as ev
plan_j = {"summary": {"total_seconds": 100.0},
          "cuts": [{"start": 10, "end": 20}, {"start": 50, "end": 55}],
          "detections": [{"kind": "silence", "start": 10, "end": 20, "action": "cut"},
                         {"kind": "cough", "start": 50, "end": 55, "action": "cut"}]}
truth = [(10.2, 19.8), (70, 80)]
r = ev.compare(plan_j, truth, tolerance=0.5)
check("precision by seconds", abs(r["precision"] - 10 / 15) < 0.01, r["precision"])
check("recall by seconds", abs(r["recall"] - 9.6 / 19.6) < 0.01, r["recall"])
check("false cut listed", len(r["false_cuts"]) == 1 and r["false_cuts"][0][0] == 50)
check("miss listed", len(r["misses"]) == 1 and r["misses"][0][0] == 70)
check("per-detector agreement", r["kinds"]["silence"]["precision"] == 1.0 and r["kinds"]["cough"]["precision"] == 0.0)
check("parse times", ev.parse_time("01:02:03.5") == 3723.5 and ev.parse_time("00:00:01:12", 25) == 1.48
      and ev.parse_time("75") == 75.0)
edl = out / "t2.edl"
edl.write_text("TITLE: x\n001  AX       V     C        00:00:00:00 00:00:10:00 01:00:00:00 01:00:10:00\n"
               "002  AX       V     C        00:00:20:00 00:01:40:00 01:00:10:00 01:01:30:00\n")
check("edl keeps -> cuts", ev.read_truth_edl(edl, 100.0) == [(10.0, 20.0)])
md2 = ev.to_markdown(r, "T")
check("report has precision and misses", "Precision" in md2 and "missed by lecturecut" in md2)

print("\n[speech guard (trial fixes)]")
from lecturecut.plan import plan_from_cuts
from lecturecut import transcribe as _tr
# A drink detection 10-16 s with talking 11.5-14 s in the middle: the old planner
# cut both speech-free ends and re-spanned the words between them back in.
g = build_plan([Detection(10.0, 16.0, "drink", "drink", 0.7)], total=60.0, silences=[],
               speech_spans=[(11.5, 14.0)], speech_pad=0.1, join_quiet_gap=0)
check("words between speech-free pieces stay", all(not (a < 13.0 < b) for a, b in g.cuts), g.cuts)
check("each speech-free piece cut on its own", len(g.cuts) == 2, g.cuts)
g2 = build_plan([Detection(10.0, 12.2, "cough", "cough", 0.5)], total=60.0, silences=[],
                speech_spans=[(10.3, 11.95)], speech_pad=0.1)
check("sliver cuts under min_event_cut dropped", g2.cuts == [], g2.cuts)
check("dropped detection is skipped, not cut", len(g2.skipped) == 1)
g3 = build_plan([Detection(10.0, 11.0, "cough", "cough"), Detection(11.8, 13.0, "cough", "cough")],
                total=60.0, silences=[], speech_spans=[(30.0, 40.0)], merge_gap=0.1)
check("quiet gap between cuts joined", g3.cuts == [(10.0, 13.0)], g3.cuts)
g4 = build_plan([Detection(10.0, 11.0, "cough", "cough"), Detection(11.8, 13.0, "cough", "cough")],
                total=60.0, silences=[], speech_spans=[(11.3, 11.6)], speech_pad=0.0, merge_gap=0.1)
check("gap with speech not joined", len(g4.cuts) == 2, g4.cuts)
g5 = build_plan([Detection(0.0, 2.0, "drink", "drink")], total=60.0, silences=[],
                speech_spans=[(0.0, 2.0)])
check("event inside continuous speech never cut", g5.cuts == [], g5.cuts)

print("\n[review candidates]")
cp = build_plan([Detection(10.0, 12.0, "cough", "cough", 0.8),
                 Detection(30.0, 40.0, "retake", "said again", 0.8, action="review", text="phir se")],
                total=60.0, silences=[])
cands = cp.candidates()
check("cut and review both offered", len(cands) == 2, cands)
check("planned cut is suggested", cands[0]["suggested"] and cands[0]["kinds"] == ["cough"], cands[0])
check("review flag not suggested", not cands[1]["suggested"] and cands[1]["text"] == "phir se", cands[1])
check("ids stable and ordered", [c["id"] for c in cands] == ["c001", "c002"])
fp = plan_from_cuts([(10.0, 12.0), (11.5, 13.0), (40.0, 40.2)], total=60.0, min_keep=0.4)
check("approved cuts merged", fp.cuts[0] == (10.0, 13.0), fp.cuts)
check("final plan covers timeline", abs(fp.kept + fp.removed - 60.0) < 1e-6)
check("no approval = nothing cut", plan_from_cuts([], total=60.0).cuts == [])

print("\n[transcript]")
long = seg(0, " ".join(["shabd"] * 40) , step=0.4)          # one 16 s batched segment
ln = _tr.lines([long], max_dur=6.0)
check("long segment split into lines", len(ln) >= 3 and all(b - a <= 6.01 for a, b, _ in ln), ln)
ed = _tr.to_edited_timeline([seg(0, "ek do teen chaar paanch", step=1.0)], [(1.0, 3.0)])
check("words inside a cut dropped", [w.text for w in ed[0].words] == ["ek", "chaar", "paanch"], ed)
check("later words shifted earlier", abs(ed[0].words[1].start - 1.0) < 1e-6, ed[0].words[1])
_tr.write_txt([seg(0, "namaste bachcho.")], out / "t.txt", title="T")
check("txt transcript written", "[00:00:00] namaste bachcho." in (out / "t.txt").read_text(encoding="utf-8"))

print("\n[content check (Devanagari)]")
dv = [seg(0, "ऊर्जा का पिरामिड हमेशा सीधा होता है."), seg(5, "हर बार 10% energy ही transfer होती है."),
      seg(10, "इनको हम टॉप कार्निवोर कहते हैं."), seg(15, "ये तीन इसके अपवाद हो जाते हैं."),
      seg(20, "चलो आगे बढ़ते हैं बच्चा")]
cl = concepts.find_claims(dv)
kinds = [c["kind"] for c in cl]
check("hindi absolute found", "absolute" in kinds, kinds)
check("number with % found", "number" in kinds, kinds)
check("hindi definition found", "definition" in kinds, kinds)
check("hindi exception found", "exception" in kinds, kinds)
check("ordinary line not flagged", len(cl) == 4, cl)
hl = next(c for c in cl if c["kind"] == "absolute")
check("match span points at the word", hl["text"][hl["match"][0]:hl["match"][1]] == "हमेशा", hl)
check("broken characters dropped", concepts._clean("T2 \ufffd") == "T2")

print("\n[worker log shipping]")
import logging as _logging, types as _types
_real_pipeline = sys.modules.get("lecturecut.pipeline")
sys.modules["lecturecut.pipeline"] = _types.SimpleNamespace(Job=object, process=None)
from lecturecut.worker import LogShipper
if _real_pipeline is not None:
    sys.modules["lecturecut.pipeline"] = _real_pipeline
else:
    del sys.modules["lecturecut.pipeline"]


class _FakeApi:
    def __init__(self):
        self.sent = []

    def post(self, path, body):
        self.sent.append((path, body))


_api = _FakeApi()
_ship = LogShipper(_api, "job1")
_lg = _logging.getLogger("lecturecut.testship")
_lg.setLevel(_logging.DEBUG)
_lg.addHandler(_ship)
_lg.info("[job1] plan: %d cuts", 14)          # would deadlock if the handler reused Handler.lock
_lg.debug("not shipped")
_ship.flush_now()
_ship.flush_now()
_lg.removeHandler(_ship)
check("log lines shipped in one batch", len(_api.sent) == 1, _api.sent)
check("debug lines left out, job id stripped", _api.sent and [x["msg"] for x in _api.sent[0][1]["lines"]] == ["plan: 14 cuts"], _api.sent)

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}"))
sys.exit(1 if FAILS else 0)
