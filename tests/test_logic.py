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

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}"))
sys.exit(1 if FAILS else 0)
