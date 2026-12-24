"""The dashboard page. Plain HTML/CSS/JS in one string - no build step, no CDN."""

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>lecturecut</title>
<style>
:root{color-scheme:light dark;--bg:#fafafb;--fg:#17171c;--mut:#6a6a78;--line:#e4e4ea;
 --card:#fff;--acc:#4a7fd4;--ok:#2f9e5f;--warn:#b08a28;--bad:#c9545f;--soft:#f2f2f6}
@media(prefers-color-scheme:dark){:root{--bg:#121216;--fg:#ededf2;--mut:#9898a6;
 --line:#2a2a33;--card:#1b1b21;--soft:#232329}}
*{box-sizing:border-box}
body{margin:0;padding:26px 18px 70px;background:var(--bg);color:var(--fg);
 font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{max-width:860px;margin:0 auto}
h1{font-size:23px;margin:0 0 3px;letter-spacing:-.01em}
.sub{color:var(--mut);font-size:13.5px;margin:0 0 24px}
.step{background:var(--card);border:1px solid var(--line);border-radius:12px;
 padding:18px 20px;margin-bottom:14px}
.step h2{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--mut);
 margin:0 0 12px;font-weight:600}
button{font:inherit;border-radius:9px;border:1px solid var(--line);background:var(--soft);
 color:var(--fg);padding:9px 15px;cursor:pointer}
button:hover:not(:disabled){border-color:var(--acc)}
button:disabled{opacity:.45;cursor:not-allowed}
.primary{background:var(--acc);border-color:var(--acc);color:#fff;font-weight:600;
 padding:13px 26px;font-size:15.5px;border-radius:10px}
.primary:hover:not(:disabled){filter:brightness(1.08)}
.danger{background:transparent;border-color:var(--bad);color:var(--bad)}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.path{flex:1;min-width:220px;font:13px ui-monospace,Menlo,Consolas,monospace;
 background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:10px 12px;
 color:var(--fg);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
input[type=text]{font:13px ui-monospace,Menlo,Consolas,monospace;flex:1;min-width:220px;
 background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:10px 12px;color:var(--fg)}
label.chk{display:flex;gap:9px;align-items:flex-start;cursor:pointer;margin:11px 0;font-size:14px}
label.chk input{margin-top:3px;flex:none}
label.chk .d{color:var(--mut);font-size:12.5px;display:block;margin-top:1px}
.lec{display:flex;justify-content:space-between;gap:10px;padding:8px 0;
 border-bottom:1px solid var(--line);font-size:14px}
.lec:last-child{border-bottom:none}
.lec .n{font-weight:500}
.lec .p{color:var(--mut);font-size:12.5px}
.bar{height:7px;background:var(--soft);border-radius:99px;overflow:hidden;margin:9px 0 6px}
.bar i{display:block;height:100%;background:var(--acc);border-radius:99px;
 transition:width .5s ease;width:0}
.jb{padding:14px 0;border-bottom:1px solid var(--line)}
.jb:last-child{border-bottom:none}
.jb .top{display:flex;justify-content:space-between;gap:10px;align-items:baseline}
.jb .nm{font-weight:600}
.jb .st{font-size:12.5px;color:var(--mut)}
.badge{font-size:11.5px;font-weight:600;padding:2px 9px;border-radius:99px}
.b-done{background:color-mix(in srgb,var(--ok) 16%,transparent);color:var(--ok)}
.b-run{background:color-mix(in srgb,var(--acc) 16%,transparent);color:var(--acc)}
.b-wait{background:var(--soft);color:var(--mut)}
.b-fail{background:color-mix(in srgb,var(--bad) 16%,transparent);color:var(--bad)}
.acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:11px}
.acts button{font-size:13px;padding:7px 13px}
.stats{display:flex;gap:16px;flex-wrap:wrap;color:var(--mut);font-size:12.5px;margin-top:7px}
.stats b{color:var(--fg);font-variant-numeric:tabular-nums}
details{margin-top:12px}
summary{cursor:pointer;color:var(--mut);font-size:13px;user-select:none}
pre{background:#0e0e12;color:#c8c8d4;border-radius:9px;padding:12px;font-size:11.5px;
 max-height:260px;overflow:auto;margin:10px 0 0;white-space:pre-wrap;line-height:1.5}
.note{background:color-mix(in srgb,var(--warn) 11%,transparent);border:1px solid
 color-mix(in srgb,var(--warn) 32%,transparent);border-radius:9px;padding:11px 13px;
 font-size:13px;margin-top:11px}
.err{background:color-mix(in srgb,var(--bad) 11%,transparent);border:1px solid
 color-mix(in srgb,var(--bad) 32%,transparent);border-radius:9px;padding:11px 13px;
 font-size:13px;margin-top:11px;color:var(--bad)}
video{width:100%;border-radius:10px;background:#000;margin-top:11px;max-height:400px}
.hide{display:none}
.brow{margin-top:13px;border:1px solid var(--line);border-radius:10px;padding:13px;background:var(--soft)}
.crumb{font:12px ui-monospace,Menlo,Consolas,monospace;color:var(--mut);margin-bottom:9px;
 word-break:break-all}
.dirs{max-height:250px;overflow:auto;background:var(--card);border:1px solid var(--line);
 border-radius:8px}
.dirs div{padding:8px 11px;border-bottom:1px solid var(--line);cursor:pointer;font-size:13.5px;
 display:flex;justify-content:space-between;gap:10px}
.dirs div:last-child{border-bottom:none}
.dirs div:hover{background:var(--soft)}
.dirs .v{color:var(--ok);font-size:12px;flex:none}
.dirs .up{color:var(--acc)}
.muted{color:var(--mut);font-size:13px}
</style></head><body><div class="wrap">

<h1>lecturecut</h1>
<p class="sub" id="tagline">Pick a lecture, press Start, come back when it's done.
Everything runs on this computer — nothing is uploaded.</p>

<div class="step">
  <h2>Step 1 &nbsp;·&nbsp; Which lecture?</h2>
  <div class="row">
    <button id="pick">Choose folder…</button>
    <button id="browse">Browse…</button>
    <div class="path" id="pathview">No folder chosen yet</div>
  </div>
  <div id="browser" class="hide brow">
    <div class="crumb" id="crumb"></div>
    <div class="dirs" id="dirs"></div>
    <div class="row" style="margin-top:11px">
      <button class="primary" id="usehere" style="padding:9px 18px;font-size:14px">Use this folder</button>
      <button id="browseclose">Cancel</button>
    </div>
  </div>
  <label class="chk"><input type="checkbox" id="batch">
    <span>This folder holds <b>many</b> lectures
      <span class="d">Tick this if you picked the outer folder that contains one
      folder per lecture. Leave it off for a single lecture.</span></span></label>
  <div id="found"></div>
  <div id="pickerr" class="err hide"></div>
</div>

<div class="step">
  <h2>Step 2 &nbsp;·&nbsp; Settings <span style="text-transform:none;letter-spacing:0">(the defaults are fine)</span></h2>
  <label class="chk"><input type="checkbox" id="reportonly">
    <span>Don't make the edited video — just tell me what's wrong
      <span class="d">Much faster. You get the report and a list of timestamps
      to cut yourself in Premiere or Resolve.</span></span></label>
  <label class="chk"><input type="checkbox" id="cutfillers">
    <span>Also remove filler words (<i>matlab</i>, <i>basically</i>, <i>toh</i>)
      <span class="d">Off by default — removing every single one makes a lecture
      sound choppy. Try it on one lecture first.</span></span></label>
  <label class="chk"><input type="checkbox" id="fast">
    <span>Fast mode — pauses only
      <span class="d">Skips sneeze/cough and off-screen detection and uses a
      smaller language model. Roughly 4× quicker. Good for a first test.</span></span></label>
  <div class="row" style="margin-top:13px">
    <span class="muted">Cut pauses longer than</span>
    <input type="text" id="pause" value="2.5" style="flex:none;width:70px;text-align:center">
    <span class="muted">seconds</span>
  </div>
</div>

<div class="step">
  <div class="row" style="justify-content:space-between">
    <button class="primary" id="start" disabled>Start</button>
    <button class="danger hide" id="cancel">Stop after this lecture</button>
    <span class="muted" id="outline"></span>
  </div>
  <div id="starterr" class="err hide"></div>
  <div class="note" id="firstnote">The <b>first</b> run downloads about 2 GB of AI
  models and can look frozen for several minutes. That's normal — it only happens once.</div>
</div>

<div class="step hide" id="progress">
  <h2>Progress</h2>
  <div id="jobs"></div>
  <details><summary>Show technical log</summary><pre id="log"></pre></details>
</div>

<div class="step hide" id="results">
  <h2>Results</h2>
  <div id="rlist"></div>
</div>

</div>
<script>
const $ = id => document.getElementById(id);
let chosen = "", logSeq = 0, wasRunning = false;
// Signatures of what is on screen. Re-rendering blindly on every poll would
// destroy an open <video> a second after the user pressed play.
let sigJobs = "", sigRes = "", isLocal = true;

function post(url, body) {
  return fetch(url, {method:"POST", headers:{"Content-Type":"application/json"},
    body: JSON.stringify(body||{})}).then(r => r.json());
}
function show(el, on) { el.classList.toggle("hide", !on); }
function esc(s) { return String(s==null?"":s).replace(/[&<>"]/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
function mmss(s) { s = Math.round(s||0); const m = Math.floor(s/60);
  return m + "m " + String(s%60).padStart(2,"0") + "s"; }

$("pick").onclick = async () => {
  $("pick").disabled = true;
  const r = await post("/api/pick");
  $("pick").disabled = false;
  if (r.cancelled) return;
  if (!r.ok) { $("pickerr").textContent = r.error || "Could not open the chooser.";
               show($("pickerr"), true); return; }
  show($("pickerr"), false);
  chosen = r.path;
  $("pathview").textContent = chosen;
  refreshFound();
};
$("batch").onchange = refreshFound;

// Remote users get a server-side browser: the native picker would open a
// dialog on the host computer's screen, where nobody is sitting.
let browsePath = "";
$("browse").onclick = () => { show($("browser"), true); loadDir(chosen || ""); };
$("browseclose").onclick = () => show($("browser"), false);
$("usehere").onclick = () => {
  if (!browsePath) return;
  chosen = browsePath;
  $("pathview").textContent = chosen;
  show($("browser"), false);
  refreshFound();
};

async function loadDir(path) {
  const r = await post("/api/browse", {path: path});
  if (!r.ok) { $("dirs").innerHTML = '<div style="color:var(--bad)">' +
      esc(r.error) + '</div>'; return; }
  browsePath = r.path;
  $("crumb").textContent = r.path || "This computer";
  $("usehere").disabled = !r.path;
  let rows = "";
  if (r.parent !== null && r.parent !== undefined)
    rows += '<div class="up" data-p="' + esc(r.parent) + '">↑ up one level</div>';
  rows += r.dirs.map(d => '<div data-p="' + esc(d.path) + '">' +
    '<span>' + esc(d.name) + '</span>' +
    (d.videos ? '<span class="v">' + d.videos + ' video' + (d.videos===1?'':'s') +
      '</span>' : '') + '</div>').join("");
  if (!r.dirs.length && r.path)
    rows += '<div style="color:var(--mut);cursor:default">' +
      (r.videos ? r.videos + ' video file' + (r.videos===1?'':'s') +
       ' here — press "Use this folder"' : 'Nothing in here') + '</div>';
  $("dirs").innerHTML = rows;
  $("dirs").querySelectorAll("div[data-p]").forEach(el =>
    el.onclick = () => loadDir(el.dataset.p));
}

async function refreshFound() {
  if (!chosen) return;
  const r = await post("/api/preview", {path: chosen, batch: $("batch").checked});
  if (!r.ok) {
    $("found").innerHTML = '<div class="err">' + esc(r.error) + '</div>';
    $("start").disabled = true; return;
  }
  const n = r.lectures.length;
  $("found").innerHTML =
    '<p class="muted" style="margin:13px 0 4px">Found <b>' + n + '</b> lecture' +
    (n===1?"":"s") + ':</p>' +
    r.lectures.map(l => '<div class="lec"><span class="n">' + esc(l.name) +
      '</span><span class="p">' + l.parts + ' file' + (l.parts===1?"":"s") +
      '</span></div>').join("");
  $("start").disabled = false;
}

$("start").onclick = async () => {
  $("start").disabled = true;
  show($("starterr"), false);
  const r = await post("/api/start", {
    path: chosen, batch: $("batch").checked,
    options: {
      report_only: $("reportonly").checked,
      cut_fillers: $("cutfillers").checked,
      fast: $("fast").checked,
      pause: parseFloat($("pause").value) || 2.5,
    }});
  if (!r.ok) { $("starterr").textContent = r.error; show($("starterr"), true);
               $("start").disabled = false; }
};
$("cancel").onclick = () => post("/api/cancel");

function jobCard(j) {
  const cls = {done:"b-done", running:"b-run", failed:"b-fail",
               cancelled:"b-wait"}[j.status] || "b-wait";
  const txt = {done:"Done", running:"Working", failed:"Failed",
               cancelled:"Skipped"}[j.status] || "Waiting";
  let extra = "";
  if (j.status === "failed")
    extra = '<div class="err">' + esc(j.error) + '</div>';
  return '<div class="jb"><div class="top"><span class="nm">' + esc(j.name) +
    '</span><span class="badge ' + cls + '">' + txt + '</span></div>' +
    '<div class="bar"><i style="width:' + (j.pct||0) + '%"></i></div>' +
    '<div class="st">' + esc(j.label || "") + '</div>' + extra + '</div>';
}

function resultCard(j, outdir) {
  const s = j.summary, o = (s && s.outputs) || {};
  const dir = j.name + "/";
  let b = [];
  if (o.preview) b.push('<button onclick="playPrev(\'' + esc(dir+o.preview) +
    '\',\'' + esc(j.name) + '\')">Watch what it cut</button>');
  if (o.report) b.push('<button onclick="window.open(\'/files/' +
    encodeURI(dir+o.report) + '\',\'_blank\')">Open full report</button>');
  if (o.edited) b.push('<button onclick="window.open(\'/files/' +
    encodeURI(dir+o.edited) + '\',\'_blank\')">Watch edited video</button>');
  if (isLocal)
    b.push('<button onclick="openFolder(\'' + esc(j.name) + '\')">Open folder</button>');

  const warn = s && s.over_budget ?
    '<div class="note">It wanted to remove ' + s.removed_pct.toFixed(1) +
    '% of this lecture, which is too much to be right — so <b>no video was made</b>. ' +
    'Open the report to see which category ran away.</div>' : "";

  return '<div class="jb"><div class="top"><span class="nm">' + esc(j.name) +
    '</span></div>' +
    (s ? '<div class="stats"><span>Original <b>' + mmss(s.total_seconds) +
      '</b></span><span>After cuts <b>' + mmss(s.kept_seconds) +
      '</b></span><span>Removed <b>' + s.removed_pct.toFixed(1) +
      '%</b></span><span>Things found <b>' +
      Object.values(s.by_kind||{}).reduce((a,v)=>a+v.count,0) + '</b></span></div>' : "") +
    warn + '<div class="acts">' + b.join("") + '</div>' +
    '<div id="pv_' + esc(j.name).replace(/\W/g,"_") + '"></div></div>';
}

function playPrev(rel, name) {
  const box = $("pv_" + name.replace(/\W/g,"_"));
  if (!box) return;
  if (box.innerHTML) { box.innerHTML = ""; return; }
  box.innerHTML = '<video controls autoplay src="/files/' + encodeURI(rel) + '"></video>' +
    '<p class="muted" style="margin:7px 0 0">This is only the parts it removed, ' +
    'with a little before and after. If this looks right, the cut is right.</p>';
}
function openFolder(name) { post("/api/open", {path: outdirGlobal + "/" + name}); }

let outdirGlobal = "";
async function tick() {
  let s;
  try { s = await (await fetch("/api/state?log_seq=" + logSeq)).json(); }
  catch (e) { return; }
  outdirGlobal = s.outdir;
  $("outline").textContent = "Results go to: " + s.outdir;
  if (s.is_local !== undefined && s.is_local !== isLocal) {
    isLocal = s.is_local;
    sigRes = "";                       // force the result buttons to re-render
    show($("pick"), isLocal);          // native picker is host-only
    if (!isLocal) {
      $("browse").textContent = "Choose folder…";
      $("tagline").textContent = "You are using the shared computer in your office. " +
        "Pick a folder on THAT computer, press Start, come back when it's done.";
    }
  }

  if (s.log && s.log.length) {
    logSeq = s.log_seq;
    const pre = $("log");
    pre.textContent += s.log.join("\n") + "\n";
    pre.scrollTop = pre.scrollHeight;
  }

  const jobs = s.jobs || [];
  show($("progress"), jobs.length > 0);
  const sj = jobs.map(j => j.name+j.status+j.pct+j.label+(j.error||"")).join("|");
  if (sj !== sigJobs) { sigJobs = sj; $("jobs").innerHTML = jobs.map(jobCard).join(""); }

  const done = jobs.filter(j => j.status === "done");
  show($("results"), done.length > 0);
  const sr = done.map(j => j.name + (j.summary ? j.summary.removed_pct : "")).join("|");
  if (sr !== sigRes) { sigRes = sr; $("rlist").innerHTML = done.map(j => resultCard(j, s.outdir)).join(""); }

  show($("cancel"), s.running);
  $("start").disabled = s.running || !chosen;
  $("pick").disabled = s.running;
  if (s.running) show($("firstnote"), true);
  if (wasRunning && !s.running) show($("firstnote"), false);
  wasRunning = s.running;
}
tick(); setInterval(tick, 1200);
</script></body></html>
"""
