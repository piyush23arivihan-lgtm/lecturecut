"use client";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import type { LogEntry } from "@/lib/joblog";

// Steps in the order the worker runs them, with the names people see.
const ANALYSE: [string, string][] = [
  ["download", "Download the recording"],
  ["merge", "Join the parts"],
  ["audio", "Pull out the audio"],
  ["silence", "Find long pauses"],
  ["speech", "Mark where the teacher talks"],
  ["events", "Listen for sips, coughs, sneezes"],
  ["transcribe", "Write out what was said"],
  ["words", "Check words"],
  ["vision", "Check when the teacher leaves the frame"],
  ["plan", "Prepare the cut suggestions"],
  ["report", "Write the report and transcript"],
  ["proxy", "Make the preview"],
  ["upload", "Save the results"],
];
const RENDER: [string, string][] = [
  ["download", "Download the recording"],
  ["render", "Cut the approved parts"],
  ["upload", "Save the edited video"],
];

type State = {
  status: string;
  job?: string;
  progress: { stage?: string; label?: string } | null;
  error?: string | null;
  log?: LogEntry[];
};

const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Kolkata" });

function took(a?: string, b?: string): string {
  if (!a || !b) return "";
  const s = Math.max(0, Math.round((Date.parse(b) - Date.parse(a)) / 1000));
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60}s` : `${s}s`;
}

/** Entries of the latest run only: everything after the last "started" line. */
function currentRun(log: LogEntry[]): LogEntry[] {
  let i = -1;
  log.forEach((e, k) => { if (e.msg && /^(Analysis started|Making the edited video) on/.test(e.msg)) i = k; });
  return i >= 0 ? log.slice(i) : log;
}

/** Step checklist and log lines for one run. Used live and, folded, after the run. */
export function RunLog({ log, job, running, current }: { log: LogEntry[]; job?: string; running: boolean; current?: string }) {
  const run = currentRun(log);
  const steps = job === "render" ? RENDER : ANALYSE;
  const seen = (stage: string) => run.filter((e) => e.stage === stage);
  const lines = run.filter((e) => e.msg);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (open && box.current) box.current.scrollTop = box.current.scrollHeight; }, [open, lines.length]);

  return (
    <div className="runlog">
      <ol className="steps">
        {steps.map(([key, name], idx) => {
          const ev = seen(key);
          const start = ev.find((e) => e.status === "running")?.t;
          // Some steps only report that they started: a later step starting means they finished.
          const next = steps.slice(idx + 1).map(([k]) => seen(k)[0]).find(Boolean);
          const end = ev.find((e) => e.status === "done" || e.status === "cached")
            || (start && next ? { ...next, status: "done" } : undefined);
          const state = end ? (end.status === "cached" ? "cached" : "done")
            : (running && (current === key || start)) ? "now"
            : !running && start ? "stopped" : "todo";
          return (
            <li key={key} className={state}>
              <span className="ico">{state === "done" || state === "cached" ? "✓" : state === "stopped" ? "!" : ""}</span>
              <span className="grow">{name}</span>
              <span className="small muted mono">
                {state === "cached" ? "reused" : end ? took(start, end.t) : state === "now" && start ? `since ${clock(start)}` : ""}
              </span>
            </li>
          );
        })}
      </ol>
      <button className="ghost small" onClick={() => setOpen(!open)}>{open ? "Hide details" : `Show details (${lines.length} log lines)`}</button>
      {open && (
        <div className="logbox" ref={box}>
          {lines.length === 0 && <div className="muted">No log lines yet.</div>}
          {lines.map((e, i) => (
            <div key={i} className={`logline ${e.level}`}>
              <span className="mono muted">{clock(e.t)}</span> {e.msg}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** Polls the lecture while it is queued/running, shows each step, reloads when it finishes. */
export function Live({ id, initial }: { id: string; initial: State }) {
  const router = useRouter();
  const [s, setS] = useState<State>(initial);

  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const r = await fetch(`/api/lectures/${id}`, { cache: "no-store" });
        if (r.ok) {
          const next = (await r.json()) as State;
          if (stop) return;
          setS(next);
          if (next.status !== "queued" && next.status !== "running") {
            router.refresh();
            return;
          }
        }
      } catch {}
      if (!stop) setTimeout(tick, 4000);
    };
    const t = setTimeout(tick, 1500);
    return () => { stop = true; clearTimeout(t); };
  }, [id, router]);

  const steps = s.job === "render" ? RENDER : ANALYSE;
  const i = Math.max(0, steps.findIndex(([k]) => k === s.progress?.stage));
  const pct = s.status === "queued" ? 2 : Math.round((100 * (i + 0.5)) / steps.length);
  const now = steps.find(([k]) => k === s.progress?.stage)?.[1];
  return (
    <div className="live">
      <div className="row">
        <span className="strong">
          {s.status === "queued" ? "Waiting for a GPU…" : now || s.progress?.label || "Starting…"}
        </span>
        <span className="grow" />
        <span className="small muted">{s.status === "queued" ? "usually under a minute" : `${pct}%`}</span>
      </div>
      <div className="bar"><span style={{ width: `${pct}%` }} /></div>
      <RunLog log={s.log || []} job={s.job} running={s.status === "running"} current={s.progress?.stage} />
      <p className="small muted">You can close this page. Work continues on the server{s.job === "render" ? "" : " and the cuts will be ready to review here"}.</p>
    </div>
  );
}

export function Retry({ id }: { id: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  return (
    <button
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        await fetch(`/api/lectures/${id}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ action: "retry" }) });
        router.refresh();
      }}
    >
      Try again
    </button>
  );
}

export function Reanalyse({ id, decided }: { id: string; decided: number }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  return (
    <button
      className="ghost small"
      disabled={busy}
      title="Run the detectors again with the latest version. Decisions are cleared."
      onClick={async () => {
        if (decided && !confirm(`Analyse again? Your ${decided} decision${decided > 1 ? "s" : ""} will be cleared.`)) return;
        setBusy(true);
        await fetch(`/api/lectures/${id}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ action: "reanalyse" }) });
        router.refresh();
      }}
    >
      {busy ? "Starting…" : "Analyse again"}
    </button>
  );
}
