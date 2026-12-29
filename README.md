# lecturecut

> **Don't read this file to get started. Open `START_HERE.txt` instead.**
> Double-click `SETUP.bat`, then `DASHBOARD.bat`. A browser interface opens —
> no terminal, no commands. Everything below is for tuning it later.

## Installing on more laptops

`SETUP.bat` runs **once per laptop**, not per use. After it, that laptop only
needs `DASHBOARD.bat`.

To avoid repeating the ~3 GB download for every reviewer, build an offline kit
on a laptop where it already works (and where you have processed at least one
lecture, so the models exist):

```
MAKE_KIT.bat            # or: python tools/make_kit.py
```

That produces `lecturecut_kit/` containing the program, every Python wheel,
ffmpeg, and the AI models. Copy it anywhere and run `SETUP.bat` inside it —
no internet, no downloads, 2–5 minutes.

`python tools/make_kit.py --cpu` builds a much smaller kit for laptops with no
NVIDIA GPU.

Models live in `<app>/models/` rather than scattered through the user profile,
which is what makes the folder portable in the first place.

## Sharing it with your team (LAN)

`DASHBOARD_LAN.bat` (or `python -m lecturecut dashboard --lan`) serves the
dashboard to the rest of your network, so one strong machine does the work and
everyone else drives it from a browser. Nothing is uploaded anywhere — the
video stays on that machine.

On start it prints a link containing an access code:

```
http://192.168.1.42:8420/?key=FZJV-QUMY
```

Send that whole link to the team. Without the code every route — pages, API and
files — returns 401. The code is stored in `.access_key`; delete that file to
issue a new one. Connections from the host machine itself never need it.

Remote users get a server-side folder browser instead of the native picker
(which would open a dialog on the host's screen), and host-only actions like
"Open folder" are hidden for them.

Windows will ask about the firewall the first time — allow it, or nobody can
connect.

## The dashboard

`DASHBOARD.bat` (Windows) or `./dashboard.sh` (Linux/macOS) starts a small local
web server and opens it in your browser. It runs entirely on your own machine —
the video never leaves it. Pick a folder, press Start, watch progress, then
review the results inline.

Command-line equivalent: `python -m lecturecut dashboard`

The CLI below still works and is better for scripting or scheduled runs.

A first-pass editor and reviewer for raw lecture footage. Point it at the raw
parts of a lecture and it merges them, finds the things you currently scrub for
by hand, and gives you back **both** an auto-cut video **and** a review report.

Built for NEET review in Biology, Chemistry and Physics: Hinglish-aware,
batch-oriented, resumable. More subjects are one YAML file each (see below).

## What it detects

| Category | How | Default |
|---|---|---|
| Long pauses / dead air | ffmpeg `silencedetect` | **cut** |
| Sneeze, sniff | PANNs CNN14 (AudioSet) | **cut** |
| Cough, throat-clearing | PANNs CNN14 | **cut** |
| Drinking, sipping, gargling | PANNs CNN14 | **cut** |
| Inappropriate / abusive words | Whisper word timestamps + wordlist | **cut** |
| Filler words (*matlab*, *basically*…) | Whisper word timestamps + wordlist | flag only |
| Presenter walked out of frame | YOLOv8n person detection | **cut** |
| Conceptual accuracy | — | **your job**, see below |

## What it will not do

**It does not fact-check biology, and it must not.** Silently "correcting"
exam-prep content is how wrong information reaches students at scale. What it
does instead is produce a `_concept_review.md` sheet: a topic map, every
numeric and definitional claim with a timestamp, and flags where easily-confused
pairs (*mitosis/meiosis*, *xylem/phloem*) appear close together. That turns a
two-hour scrub into a checklist. The judgement stays yours.

---

## Install

Needs **ffmpeg** on PATH and **Python 3.12–3.14** (3.15 lacks onnxruntime wheels). An NVIDIA GPU is strongly
recommended — on GPU a 2-hour lecture takes roughly 8–15 minutes end to end; on
CPU, hours.

**Windows** — double-click `SETUP.bat`. It installs Python and ffmpeg if
missing, then everything else.

**Linux / WSL**
```bash
sudo apt install ffmpeg
./install.sh
```

Both create a `.venv`, install the CUDA build of PyTorch, and pull the
rest. First run downloads the models (~1.5 GB for Whisper large-v3, ~320 MB for
PANNs, ~6 MB for YOLOv8n) and caches them.

---

## Use

```bash
# one lecture split across parts
python -m lecturecut part1.mp4 part2.mp4 part3.mp4 -o ./reviewed --name "Ch12 Respiration"

# a folder holding the parts of one lecture
python -m lecturecut ./raw/ch12 -o ./reviewed

# a batch: one subfolder per lecture
python -m lecturecut --batch ./raw -o ./reviewed
```

### Outputs, per lecture

| File | What it is |
|---|---|
| `<name>_edited.mp4` | the auto-cut video |
| `<name>_report.html` | **start here** — inline player, every flag, clickable timestamps, category filters |
| `<name>_flags.csv` | every detection as a spreadsheet |
| `<name>_markers.csv` | markers to import into DaVinci Resolve |
| `<name>.edl` | CMX3600 keep-list — load in Resolve/Premiere to get the cut timeline with no re-encode |
| `<name>_plan.json` | machine-readable cut plan |
| `<name>.srt` | subtitles from the transcript |
| `<name>_concept_review.md` | the review checklist described above |
| `batch_summary.json` | one row per lecture across the whole run |

The HTML report's player loads the **uncut source**, so every timestamp lands
on the real moment — that is what you want when deciding whether a cut was right.

---

## The workflow I'd suggest

The first time, do **not** trust the cuts blindly:

```bash
python -m lecturecut ./raw/ch12 -o ./reviewed --preview
```

`--preview` renders `<name>_cuts_preview.mp4` — a short reel of **only** the
moments it cut, with context either side. Watching two minutes of that tells
you in one pass whether your thresholds are right. Tune, rerun, and once you
trust the settings, drop `--preview` and run the batch.

If you would rather cut by hand, use `--no-render` and import the `.edl` or the
marker CSV into your editor. You get the detection work without the re-encode.

---

## Tuning

`config.yaml` documents every knob. The ones that matter:

```bash
--pause 3.0        # only cut pauses longer than 3s (default 2.5)
--noise-db -28     # noisier room: treat more as silence (default -34)
--cut-fillers      # actually remove "matlab"/"basically" instead of flagging
--model medium     # faster than large-v3, slightly less accurate on Hinglish
--max-removed 50   # raise the safety limit
```

**`--noise-db` is the first dial to reach for.** If pauses are being missed,
raise it toward `-28`. If speech is being clipped, lower it toward `-40`.

### Safety rails, and why they're there

- **Speech protection** — a cut never crosses a word Whisper recognised
  confidently. A sneeze detected on top of speech is skipped rather than cut.
- **Silence snapping** — every cut boundary is nudged up to 0.35 s to land in a
  gap, so joins never clip a syllable.
- **Budget guard** — if the plan would remove more than 35% of the lecture, it
  refuses to render and tells you, because that almost always means a threshold
  is wrong rather than that the lecture is 35% rubbish. Reports are still
  written so you can see which category ran away. Override with `--max-removed`.
- **Slide-only detection** — if the presenter is visible in under 25% of sampled
  frames, it assumes a screen recording and disables presence detection rather
  than flagging the entire file.
- **Talking off-camera is not absence** — an off-screen stretch is only cut if
  it also overlaps silence. Stepping aside while still teaching is kept.

---

## Resume

Every stage caches to `<out>/.work/<name>/`. Interrupt a batch and rerun the
same command — it picks up where it stopped instead of re-transcribing hours of
audio. Stages: `merge audio silence events transcribe words vision plan render report`.

```bash
--force plan report     # recompute these and everything downstream
```

Changing a threshold **automatically** invalidates the rendered video, so you
can never end up with an edited file that disagrees with its own plan.

---

## Subjects

```bash
python -m lecturecut ./raw/ch12 -o ./reviewed --subject physics
```

Each subject is one file in `subjects/` (`biology`, `chemistry`, `physics`).
It sets the Whisper vocabulary, the units and confusable pairs on the concept
sheet, the exam named on the sign-off, and config overrides. Physics and
Chemistry wait 5 s before cutting a pause (Biology 2.5 s), because teachers
write derivations and reactions in silence. To add a subject, copy a file,
edit it, and add its id to `web/lib/subjects.ts`. See `subjects/README.md`.

**Board-work protection** applies to every subject: a pause or off-screen
stretch where the picture keeps changing (someone writing on the board,
slides moving) is flagged for review instead of cut.

## Checking accuracy against a human editor

Run a lecture that an editor has already cut by hand, then compare:

```bash
python -m lecturecut evaluate reviewed/ch12/ch12_plan.json editor_cuts.csv
```

The editor's cuts can be a CSV of `start,end` ranges on the raw lecture, or
the `.edl` exported from their finished timeline (one source file;
`--edl-offset` for a camera start timecode). The tool writes
`<name>_accuracy.md`: precision (how much of what lecturecut cut, the editor
also cut), recall (how much of the editor's cuts lecturecut found), agreement
per detector, and every wrong cut and miss with its timestamp, longest first.

## Wordlists

`wordlists/inappropriate_hinglish.txt` (cut), `wordlists/fillers.txt` (flagged)
and `wordlists/review_words.txt` (always flagged, never cut) are plain text,
one entry per line, `#` for comments. A line wrapped in `/slashes/` is a regex
for one word. A line with spaces is a phrase and matches consecutive words.
Everything else is matched against a folded form, so `bakwaas` also catches
`bakwas` and `bakvaas`. Devanagari works alongside Roman.

The lists ship as a starting point — **tune them to your footage**.
Recording chatter ("cut", "retake", "ek baar aur") is in the review list, not
the cut list, because teachers say the same words while teaching
("restriction enzyme DNA ko cut karta hai"). Real retakes are cut by the
retake detector, which finds the repeated sentence.

---

## Performance

Per 2-hour lecture on a mid-range NVIDIA GPU, roughly:

| Stage | Time |
|---|---|
| Merge (stream copy) | seconds |
| Silence | ~30 s |
| Audio events | 2–4 min |
| Whisper large-v3 | 5–10 min |
| Presence detection | 1–2 min |
| Render (NVENC) | 3–6 min |

`--no-render` skips the last one. `--model medium` roughly halves the Whisper
stage. If VRAM runs short, lower `events.batch_size` in the config.

## Troubleshooting

- **`h264_nvenc` fails** → the code falls back to `libx264` automatically; force
  it with `--encoder libx264`.
- **Whisper CUDA/cuDNN error** → it falls back to CPU int8 and warns. For a real
  fix, reinstall torch matching your driver's CUDA version.
- **Too many false sneezes** → raise the thresholds in `events.TARGETS`
  (`lecturecut/events.py`), or run `--no-events` and rely on the report.
- **Whole lecture flagged off-screen** → that is the slide-only guard not
  triggering; set `vision.enabled: false`.
