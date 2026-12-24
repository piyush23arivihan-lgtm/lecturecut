"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const STAGES = ["download", "merge", "audio", "silence", "events", "transcribe", "words", "vision", "plan", "render", "report", "proxy", "upload"];

type State = { status: string; progress: { stage?: string; label?: string } | null; error?: string | null };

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
          if (next.status === "done" || next.status === "failed") {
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

  const i = Math.max(0, STAGES.indexOf(s.progress?.stage || ""));
  const pct = s.status === "queued" ? 0 : Math.round((100 * (i + 0.5)) / STAGES.length);
  return (
    <div>
      <div className="bar"><span style={{ width: `${pct}%` }} /></div>
      <p className="muted small">
        {s.status === "queued"
          ? "Waiting for the GPU worker. If this stays here for long, check that the worker is running."
          : s.progress?.label || "Starting…"}
      </p>
      <p className="small muted">You can close this page; processing continues on the worker.</p>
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
