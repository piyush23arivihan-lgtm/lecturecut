"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const ANALYSE = ["download", "merge", "audio", "silence", "speech", "events", "transcribe", "words", "vision", "plan", "report", "proxy", "upload"];
const RENDER = ["download", "render", "upload"];

type State = { status: string; job?: string; progress: { stage?: string; label?: string } | null; error?: string | null };

/** Polls the lecture while it is queued/running and reloads when it finishes. */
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
      if (!stop) setTimeout(tick, 5000);
    };
    const t = setTimeout(tick, 5000);
    return () => { stop = true; clearTimeout(t); };
  }, [id, router]);

  const stages = s.job === "render" ? RENDER : ANALYSE;
  const i = Math.max(0, stages.indexOf(s.progress?.stage || ""));
  const pct = s.status === "queued" ? 2 : Math.round((100 * (i + 0.5)) / stages.length);
  return (
    <div className="live">
      <div className="bar"><span style={{ width: `${pct}%` }} /></div>
      <div className="row">
        <span className="strong">
          {s.status === "queued" ? "Waiting for a GPU…" : s.progress?.label || "Starting…"}
        </span>
        <span className="grow" />
        <span className="small muted">{s.status === "queued" ? "usually under a minute" : `${pct}%`}</span>
      </div>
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
