"""Review outputs: HTML (clickable, with the source video inline), CSV,
Resolve/Premiere marker CSV, and a CMX3600 EDL of the keep list."""
from __future__ import annotations

import csv
import html
import json
import logging
from pathlib import Path

from .plan import CutPlan
from .util import hhmmss, timecode

log = logging.getLogger("lecturecut.report")

KIND_LABEL = {
    "silence": "Long pause",
    "sneeze": "Sneeze / sniff",
    "cough": "Cough / throat-clear",
    "drink": "Drinking / sipping",
    "filler": "Filler word",
    "profanity": "Inappropriate word",
    "offscreen": "Off screen",
    "retake": "Retake (said again)",
    "review_word": "Word to check",
}
KIND_COLOR = {
    "silence": "#6b7fd7", "sneeze": "#d77a6b", "cough": "#d7a76b",
    "drink": "#6bb0d7", "filler": "#9a9aa8", "profanity": "#c9545f",
    "offscreen": "#7bb87b", "retake": "#b07bd7", "review_word": "#c9a03c",
}


def write_csv(plan: CutPlan, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["start", "end", "duration_s", "timecode_in", "timecode_out",
                    "kind", "label", "action", "confidence", "source", "context"])
        for d in sorted(plan.detections, key=lambda x: x.start):
            w.writerow([
                f"{d.start:.3f}", f"{d.end:.3f}", f"{d.duration:.3f}",
                hhmmss(d.start), hhmmss(d.end),
                KIND_LABEL.get(d.kind, d.kind), d.label, d.action,
                f"{d.confidence:.3f}", d.source, d.text,
            ])


def write_markers_csv(plan: CutPlan, path: Path, fps: float = 25.0) -> None:
    """DaVinci Resolve marker import format."""
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Source In", "Source Out", "Notes", "Color", "Name"])
        for d in sorted(plan.detections, key=lambda x: x.start):
            w.writerow([
                timecode(d.start, fps), timecode(d.end, fps),
                f"{d.label} ({d.action}, conf {d.confidence:.2f})",
                "Red" if d.action == "cut" else "Yellow",
                KIND_LABEL.get(d.kind, d.kind),
            ])


def write_edl(plan: CutPlan, path: Path, *, title: str, fps: float = 25.0) -> None:
    """CMX3600 EDL of the keep-list - drop into Resolve/Premiere to get the
    cut timeline without re-encoding anything."""
    lines = [f"TITLE: {title}", "FCM: NON-DROP FRAME", ""]
    rec = 0.0
    for i, (a, b) in enumerate(plan.keeps, 1):
        dur = b - a
        lines.append(
            f"{i:03d}  AX       AA/V  C        "
            f"{timecode(a, fps)} {timecode(b, fps)} "
            f"{timecode(rec, fps)} {timecode(rec + dur, fps)}"
        )
        lines.append(f"* FROM CLIP NAME: {title}")
        lines.append("")
        rec += dur
    path.write_text("\n".join(lines), encoding="utf-8")


def write_json(plan: CutPlan, path: Path, *, extra: dict | None = None) -> None:
    payload = {
        "summary": plan.summary(),
        "cuts": [{"start": round(a, 3), "end": round(b, 3)} for a, b in plan.cuts],
        "keeps": [{"start": round(a, 3), "end": round(b, 3)} for a, b in plan.keeps],
        "detections": [d.to_dict() for d in sorted(plan.detections, key=lambda x: x.start)],
        "skipped": [d.to_dict() for d in plan.skipped],
        "candidates": plan.candidates(),
    }
    if extra:
        payload["meta"] = extra
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def write_html(plan: CutPlan, path: Path, *, title: str, video_rel: str | None = None) -> None:
    s = plan.summary()
    rows = []
    for d in sorted(plan.detections, key=lambda x: x.start):
        colour = KIND_COLOR.get(d.kind, "#888")
        rows.append(f"""
      <tr data-kind="{html.escape(d.kind)}" data-action="{html.escape(d.action)}">
        <td><button class="jump" data-t="{d.start:.3f}">{hhmmss(d.start, millis=False)}</button></td>
        <td>{d.duration:.2f}s</td>
        <td><span class="pill" style="--c:{colour}">{html.escape(KIND_LABEL.get(d.kind, d.kind))}</span></td>
        <td>{html.escape(d.label)}</td>
        <td><span class="act act-{html.escape(d.action)}">{html.escape(d.action)}</span></td>
        <td class="num">{d.confidence:.2f}</td>
        <td class="ctx">{html.escape(d.text)}</td>
      </tr>""")

    kinds = sorted({d.kind for d in plan.detections})
    filters = "".join(
        f'<label><input type="checkbox" checked value="{html.escape(k)}"> '
        f'{html.escape(KIND_LABEL.get(k, k))}</label>' for k in kinds
    )
    maxsec = max([v["seconds"] for v in s["by_kind"].values()] or [1])
    bars = "".join(
        f'<tr><td>{html.escape(KIND_LABEL.get(k, k))}</td><td class="num">{v["count"]}</td>'
        f'<td class="num">{v["seconds"]:.1f}s</td>'
        f'<td class="barcell"><span class="bar" style="width:{100 * v["seconds"] / maxsec:.1f}%;'
        f'background:{KIND_COLOR.get(k, "#888")}"></span></td></tr>'
        for k, v in sorted(s["by_kind"].items(), key=lambda kv: -kv[1]["seconds"])
    )
    player = (
        f'<video id="vid" controls preload="metadata" src="{html.escape(video_rel)}"></video>'
        f'<p class="hint">Player shows the <b>uncut source</b> — every timestamp below is on '
        f'the source timeline, so clicking one lands on the real moment.</p>'
        if video_rel else
        '<p class="hint">The merged source video was not reachable from this folder, '
        'so the inline player is disabled. Timestamps below are on the source timeline.</p>'
    )

    path.write_text(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Review — {html.escape(title)}</title>
<style>
  :root {{ color-scheme: light dark;
    --bg:#fbfbfc; --fg:#1b1b1f; --mut:#6c6c78; --line:#e3e3e9; --card:#fff; }}
  @media (prefers-color-scheme: dark) {{ :root {{
    --bg:#141418; --fg:#ececf1; --mut:#9a9aa8; --line:#2a2a33; --card:#1c1c22; }} }}
  * {{ box-sizing:border-box }}
  body {{ margin:0; padding:28px 20px 60px; background:var(--bg); color:var(--fg);
    font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif; }}
  .wrap {{ max-width:1180px; margin:0 auto }}
  h1 {{ font-size:22px; margin:0 0 4px; letter-spacing:-.01em }}
  .sub {{ color:var(--mut); margin:0 0 22px; font-size:13.5px }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:22px }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:13px 15px }}
  .card .k {{ color:var(--mut); font-size:12px; text-transform:uppercase; letter-spacing:.05em }}
  .card .v {{ font-size:21px; font-weight:600; margin-top:3px; font-variant-numeric:tabular-nums }}
  video {{ width:100%; max-height:430px; background:#000; border-radius:10px; margin-bottom:18px }}
  table {{ width:100%; border-collapse:collapse; background:var(--card);
    border:1px solid var(--line); border-radius:10px; overflow:hidden; margin-bottom:24px }}
  th,td {{ text-align:left; padding:8px 11px; border-bottom:1px solid var(--line); font-size:13.5px; vertical-align:top }}
  th {{ font-size:11.5px; text-transform:uppercase; letter-spacing:.05em; color:var(--mut); font-weight:600 }}
  tr:last-child td {{ border-bottom:none }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums }}
  .ctx {{ color:var(--mut); font-size:12.5px; max-width:340px }}
  .pill {{ display:inline-block; padding:2px 8px; border-radius:99px; font-size:12px;
    background:color-mix(in srgb, var(--c) 18%, transparent); color:var(--c); font-weight:500 }}
  .act {{ font-size:12px; font-weight:600 }}
  .act-cut {{ color:#c9545f }} .act-review {{ color:#b08a28 }}
  .jump {{ font:inherit; font-variant-numeric:tabular-nums; background:none; border:none;
    color:#4a7fd4; cursor:pointer; padding:0; text-decoration:underline }}
  .bar {{ display:block; height:9px; border-radius:99px }}
  .barcell {{ width:38% }}
  .filters {{ display:flex; flex-wrap:wrap; gap:14px; margin-bottom:12px; font-size:13px; color:var(--mut) }}
  .filters label {{ display:flex; align-items:center; gap:5px; cursor:pointer }}
  h2 {{ font-size:14px; text-transform:uppercase; letter-spacing:.05em; color:var(--mut); margin:26px 0 9px }}
  .hint {{ color:var(--mut); font-size:13px; background:var(--card); border:1px solid var(--line);
    border-radius:10px; padding:12px 14px }}
  code {{ background:color-mix(in srgb,var(--fg) 8%,transparent); padding:1px 5px; border-radius:4px; font-size:12.5px }}
</style></head><body><div class="wrap">
<h1>{html.escape(title)}</h1>
<p class="sub">Automated review · red rows were removed from the edited file, amber rows were flagged only.</p>

<div class="cards">
  <div class="card"><div class="k">Source</div><div class="v">{hhmmss(s['total_seconds'], millis=False)}</div></div>
  <div class="card"><div class="k">Edited</div><div class="v">{hhmmss(s['kept_seconds'], millis=False)}</div></div>
  <div class="card"><div class="k">Removed</div><div class="v">{s['removed_pct']:.1f}%</div></div>
  <div class="card"><div class="k">Cuts</div><div class="v">{s['num_cuts']}</div></div>
  <div class="card"><div class="k">Flags</div><div class="v">{len(plan.detections)}</div></div>
</div>

{player}

<h2>By category</h2>
<table><thead><tr><th>Category</th><th class="num">Count</th><th class="num">Total</th><th></th></tr></thead>
<tbody>{bars}</tbody></table>

<h2>Every flag</h2>
<div class="filters">{filters}</div>
<table id="tbl"><thead><tr>
  <th>At</th><th>Dur</th><th>Category</th><th>Detail</th><th>Action</th><th class="num">Conf</th><th>Transcript around it</th>
</tr></thead><tbody>{''.join(rows)}</tbody></table>
</div>
<script>
 const vid = document.getElementById('vid');
 document.querySelectorAll('.jump').forEach(b => b.addEventListener('click', () => {{
   if (!vid) return;
   vid.currentTime = Math.max(0, parseFloat(b.dataset.t) - 2);
   vid.play();
 }}));
 const boxes = [...document.querySelectorAll('.filters input')];
 const apply = () => {{
   const on = new Set(boxes.filter(b => b.checked).map(b => b.value));
   document.querySelectorAll('#tbl tbody tr').forEach(tr => {{
     tr.style.display = on.has(tr.dataset.kind) ? '' : 'none';
   }});
 }};
 boxes.forEach(b => b.addEventListener('change', apply));
</script></body></html>""", encoding="utf-8")
    log.info("wrote %s", path.name)
