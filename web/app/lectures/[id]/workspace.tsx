"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Candidate, Decision } from "@/lib/db";
import { hms, kindColour, kindLabel } from "@/lib/format";
import type { Claim, Line } from "@/lib/transcript";

type Tab = "cuts" | "transcript" | "content";
type Filter = "pending" | "approve" | "reject" | "all";

const decided = (d: Record<string, Decision>, c: Candidate) => d[c.id];

export function Workspace(props: {
  id: string;
  src: string | null;
  total: number;
  candidates: Candidate[];
  decisions: Record<string, Decision>;
  lines: Line[];
  claims: Claim[];
  canDecide: boolean;
  rendering: boolean;
  rendered: boolean;
}) {
  const { id, src, total, candidates, lines, claims, canDecide } = props;
  const router = useRouter();
  const v = useRef<HTMLVideoElement>(null);
  const stopAt = useRef<number | null>(null);
  const [t, setT] = useState(0);
  const [tab, setTab] = useState<Tab>("cuts");
  const [filter, setFilter] = useState<Filter>(() => (candidates.some((c) => !props.decisions[c.id]) ? "pending" : "all"));
  const [decisions, setDecisions] = useState<Record<string, Decision>>(props.decisions || {});
  const [active, setActive] = useState<string | null>(null);
  const [asEdited, setAsEdited] = useState(false);
  const [saving, setSaving] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [err, setErr] = useState("");
  const [query, setQuery] = useState("");
  const [starting, setStarting] = useState(false);

  const approved = useMemo(() => candidates.filter((c) => decisions[c.id] === "approve"), [candidates, decisions]);
  const approvedSecs = approved.reduce((s, c) => s + (c.end - c.start), 0);
  const pending = candidates.filter((c) => !decisions[c.id]);
  const pendingSuggested = pending.filter((c) => c.suggested);
  const shown = candidates.filter((c) =>
    filter === "all" ? true : filter === "pending" ? !decisions[c.id] : decisions[c.id] === filter);

  // ---------- player
  const seek = useCallback((sec: number, play = true, until: number | null = null) => {
    const el = v.current;
    if (!el) return;
    stopAt.current = until;
    el.currentTime = Math.max(0, sec);
    if (play) el.play().catch(() => {});
  }, []);

  const onTime = () => {
    const el = v.current;
    if (!el) return;
    setT(el.currentTime);
    if (stopAt.current !== null && el.currentTime >= stopAt.current) {
      el.pause();
      stopAt.current = null;
    }
    if (asEdited) {
      const c = approved.find((c) => el.currentTime >= c.start && el.currentTime < c.end - 0.05);
      if (c) el.currentTime = c.end;
    }
  };

  const preview = (c: Candidate) => {
    setActive(c.id);
    seek(c.start - 2, true, c.end + 2);
  };

  // ---------- decisions
  const save = useCallback(async (patch: Record<string, Decision | null>, before: Record<string, Decision>) => {
    setSaving("saving");
    setErr("");
    try {
      const r = await fetch(`/api/lectures/${id}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ action: "decide", decisions: patch }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || "Could not save.");
      setDecisions(j.decisions || {});
      setSaving("saved");
    } catch (e) {
      setDecisions(before);
      setSaving("error");
      setErr(e instanceof Error ? e.message : String(e));
    }
  }, [id]);

  const decide = (ids: string[], value: Decision | null) => {
    if (!canDecide || !ids.length) return;
    const before = decisions;
    const next = { ...decisions };
    const patch: Record<string, Decision | null> = {};
    for (const k of ids) {
      if (value) next[k] = value;
      else delete next[k];
      patch[k] = value;
    }
    setDecisions(next);
    save(patch, before);
  };

  const toggle = (c: Candidate, value: Decision) => decide([c.id], decisions[c.id] === value ? null : value);

  // Keyboard: A approve, R reject, J/K or arrows move, P preview.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (tab !== "cuts" || e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT")) return;
      const list = shown;
      if (!list.length) return;
      const i = Math.max(0, list.findIndex((c) => c.id === active));
      const cur = list.find((c) => c.id === active) || list[0];
      const go = (j: number) => { const c = list[Math.min(list.length - 1, Math.max(0, j))]; if (c) preview(c); };
      const k = e.key.toLowerCase();
      if (k === "a" || k === "r") {
        e.preventDefault();
        decide([cur.id], k === "a" ? "approve" : "reject");
        go(filter === "pending" ? i : i + 1);
      } else if (k === "j" || e.key === "ArrowDown") { e.preventDefault(); go(i + 1); }
      else if (k === "k" || e.key === "ArrowUp") { e.preventDefault(); go(i - 1); }
      else if (k === "p") { e.preventDefault(); preview(cur); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // Keep the active card in view.
  useEffect(() => {
    if (active) document.getElementById(`cand-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const startRender = async () => {
    setStarting(true);
    setErr("");
    const r = await fetch(`/api/lectures/${id}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ action: "render" }),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { setErr(j.error || "Could not start."); setStarting(false); return; }
    router.refresh();
  };

  // ---------- transcript
  const q = query.trim().toLowerCase();
  const shownLines = q ? lines.filter((l) => l[2].toLowerCase().includes(q)) : lines;
  const nowLine = lines.findIndex((l) => t >= l[0] && t < l[1] + 0.3);

  const dur = total || 1;
  const pct = (s: number) => `${(100 * s) / dur}%`;

  return (
    <div className="workspace">
      <div className="stage">
        {src ? (
          <video ref={v} src={src} controls preload="metadata" onTimeUpdate={onTime} />
        ) : (
          <div className="video-missing">Preview not available for this lecture.</div>
        )}
        <div className="timeline" title="Click to jump"
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            seek(((e.clientX - r.left) / r.width) * dur, false);
          }}>
          {candidates.map((c) => {
            const d = decisions[c.id];
            const cls = d === "approve" ? "on" : d === "reject" ? "off" : c.suggested ? "wait" : "flag";
            return <i key={c.id} className={`${cls} ${active === c.id ? "sel" : ""}`} style={{ left: pct(c.start), width: pct(c.end - c.start) }} />;
          })}
          <b style={{ left: pct(t) }} />
        </div>
        <div className="legend small muted">
          <span><i className="dot on" />Approved: will be cut</span>
          <span><i className="dot wait" />Suggested, not decided</span>
          <span><i className="dot flag" />Flag for review</span>
          <span><i className="dot off" />Rejected: stays in</span>
          <label className="check"><input type="checkbox" checked={asEdited} onChange={(e) => setAsEdited(e.target.checked)} /> Play as edited</label>
        </div>
      </div>

      <div className="side">
        <div className="tabs">
          <button className={tab === "cuts" ? "on" : ""} onClick={() => setTab("cuts")}>Cuts <span className="count">{candidates.length}</span></button>
          <button className={tab === "transcript" ? "on" : ""} onClick={() => setTab("transcript")}>Transcript</button>
          <button className={tab === "content" ? "on" : ""} onClick={() => setTab("content")}>Content check <span className="count">{claims.length}</span></button>
        </div>

        {tab === "cuts" && (
          <>
            <div className="toolbar">
              <div className="segmented">
                {([["pending", `To decide ${pending.length}`], ["approve", `Approved ${approved.length}`],
                   ["reject", `Rejected ${candidates.length - pending.length - approved.length}`], ["all", "All"]] as [Filter, string][])
                  .map(([f, label]) => <button key={f} className={filter === f ? "on" : ""} onClick={() => setFilter(f)}>{label}</button>)}
              </div>
              {canDecide && pending.length > 0 && (
                <div className="row gap-s">
                  {pendingSuggested.length > 0 && (
                    <button className="ghost small" onClick={() => decide(pendingSuggested.map((c) => c.id), "approve")}>
                      Approve all {pendingSuggested.length} suggested
                    </button>
                  )}
                  <button className="ghost small" onClick={() => decide(pending.map((c) => c.id), "reject")}>Reject the rest</button>
                </div>
              )}
            </div>
            <div className="list-scroll">
              {shown.map((c) => {
                const d = decided(decisions, c);
                return (
                  <div key={c.id} id={`cand-${c.id}`} className={`cand ${active === c.id ? "active" : ""} ${d || ""}`} onClick={() => preview(c)}>
                    <div className="cand-head">
                      <span className="swatch" style={{ background: kindColour(c.kinds[0]) }} />
                      <span className="strong">{c.kinds.map(kindLabel).join(" + ")}</span>
                      {!c.suggested && <span className="tag flag">Check</span>}
                      <span className="grow" />
                      <span className="small muted mono">{hms(c.start)} · {(c.end - c.start).toFixed(1)}s</span>
                    </div>
                    {(c.label || c.text) && (
                      <div className="small muted clamp">{c.text ? `“${c.text}”` : c.label}</div>
                    )}
                    {canDecide && (
                      <div className="cand-actions" onClick={(e) => e.stopPropagation()}>
                        <button className={`choice approve ${d === "approve" ? "on" : ""}`} onClick={() => toggle(c, "approve")}>✓ Cut it</button>
                        <button className={`choice reject ${d === "reject" ? "on" : ""}`} onClick={() => toggle(c, "reject")}>✕ Keep it</button>
                      </div>
                    )}
                  </div>
                );
              })}
              {shown.length === 0 && (
                <p className="empty">{filter === "pending" ? "Everything is decided." : "Nothing here."}</p>
              )}
            </div>
            <p className="hint small muted">Click a cut to hear it. Keys: <kbd>A</kbd> cut · <kbd>R</kbd> keep · <kbd>J</kbd>/<kbd>K</kbd> next/previous · <kbd>P</kbd> play again</p>
          </>
        )}

        {tab === "transcript" && (
          <>
            <div className="toolbar">
              <input type="search" placeholder="Search the transcript" value={query} onChange={(e) => setQuery(e.target.value)} />
              {nowLine >= 0 && !q && (
                <button className="ghost small" onClick={() => document.getElementById(`line-${nowLine}`)?.scrollIntoView({ block: "center" })}>Now playing</button>
              )}
            </div>
            <div className="list-scroll transcript">
              {shownLines.map((l) => {
                const i = lines.indexOf(l);
                return (
                  <div key={i} id={`line-${i}`} className={`line ${i === nowLine ? "now" : ""}`} onClick={() => seek(l[0])}>
                    <span className="mono small muted">{hms(l[0])}</span>
                    <span>{l[2]}</span>
                  </div>
                );
              })}
              {lines.length === 0 && <p className="empty">No transcript for this lecture.</p>}
              {lines.length > 0 && shownLines.length === 0 && <p className="empty">No line contains “{query}”.</p>}
            </div>
          </>
        )}

        {tab === "content" && (
          <>
            <p className="hint small muted">
              Statements worth a subject expert&apos;s look: numbers, definitions, absolutes and easily mixed-up terms.
              They are <b>not</b> fact-checked yet. Click one to hear it.
            </p>
            <div className="list-scroll">
              {claims.map((c, i) => (
                <div key={i} className="line claim" onClick={() => seek(c.t - 1)}>
                  <span className="mono small muted">{hms(c.t)}</span>
                  <span><span className="tag">{c.kind}</span> {c.text}</span>
                </div>
              ))}
              {claims.length === 0 && <p className="empty">No statements picked out.</p>}
            </div>
          </>
        )}
      </div>

      {(canDecide || props.rendering) && (
        <div className="decide-bar">
          <div className="grow">
            <div className="strong">
              {approved.length} cut{approved.length === 1 ? "" : "s"} approved · {hms(approvedSecs)} removed ·
              edited length {hms(total - approvedSecs)}
            </div>
            <div className="small muted">
              {pending.length > 0
                ? `${pending.length} not decided yet: these stay in the video unless you approve them.`
                : "Every cut is decided."}
              {saving === "saving" && " · Saving…"}
              {saving === "saved" && " · Saved"}
            </div>
            {err && <div className="small error">{err}</div>}
          </div>
          <button disabled={starting || props.rendering} onClick={startRender}>
            {props.rendering ? "Rendering…" : starting ? "Starting…" : props.rendered ? "Make the edited video again" : "Make the edited video"}
          </button>
        </div>
      )}
    </div>
  );
}
