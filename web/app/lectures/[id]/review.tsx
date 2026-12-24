"use client";
import { useMemo, useRef, useState } from "react";
import { hms, kindColour, kindLabel } from "@/lib/format";

export type Det = {
  start: number;
  end: number;
  kind: string;
  label: string;
  confidence: number;
  source: string;
  text: string;
  action: "cut" | "review";
};

/** Uncut source preview + every detection. Times are on the source timeline,
 *  so a click lands on the real moment; "Play as edited" skips the cuts. */
export function Review({ src, detections, cuts, total }: { src: string; detections: Det[]; cuts: { start: number; end: number }[]; total: number }) {
  const v = useRef<HTMLVideoElement>(null);
  const [t, setT] = useState(0);
  const [active, setActive] = useState<number | null>(null);
  const [filter, setFilter] = useState<"all" | "cut" | "review">("all");
  const [edited, setEdited] = useState(false);
  const shown = useMemo(
    () => detections.map((d, i) => ({ d, i })).filter(({ d }) => filter === "all" || d.action === filter),
    [detections, filter],
  );

  const seek = (sec: number, play = true) => {
    const el = v.current;
    if (!el) return;
    el.currentTime = Math.max(0, sec);
    if (play) el.play().catch(() => {});
  };

  const onTime = () => {
    const el = v.current;
    if (!el) return;
    setT(el.currentTime);
    if (edited) {
      const c = cuts.find((c) => el.currentTime >= c.start && el.currentTime < c.end - 0.05);
      if (c) el.currentTime = c.end;
    }
  };

  const dur = total || 1;
  return (
    <div className="player">
      <div>
        <video ref={v} src={src} controls preload="metadata" onTimeUpdate={onTime} />
        <div
          className="timeline"
          title="Click to jump"
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            seek(((e.clientX - r.left) / r.width) * dur, false);
          }}
        >
          {cuts.map((c, i) => (
            <i key={`c${i}`} style={{ left: `${(100 * c.start) / dur}%`, width: `${(100 * (c.end - c.start)) / dur}%`, background: "rgba(192,57,43,.35)" }} />
          ))}
          {detections.filter((d) => d.action === "review").map((d, i) => (
            <i key={`r${i}`} style={{ left: `${(100 * d.start) / dur}%`, width: `${(100 * (d.end - d.start)) / dur}%`, background: kindColour(d.kind), opacity: 0.8, top: 14 }} />
          ))}
          <b style={{ left: `${(100 * t) / dur}%` }} />
        </div>
        <div className="row small" style={{ marginTop: 8 }}>
          <label className="row" style={{ gap: 6 }}>
            <input type="checkbox" checked={edited} onChange={(e) => setEdited(e.target.checked)} /> Play as edited (skip cuts)
          </label>
          <span className="muted">Red = will be cut · coloured ticks = needs a human look</span>
        </div>
      </div>
      <div>
        <div className="row small" style={{ marginBottom: 6 }}>
          {(["all", "cut", "review"] as const).map((f) => (
            <button key={f} className={filter === f ? "" : "secondary"} onClick={() => setFilter(f)}>
              {f === "all" ? `All (${detections.length})` : f === "cut" ? "Cut" : "Review"}
            </button>
          ))}
        </div>
        <div className="dets">
          {shown.map(({ d, i }) => (
            <div key={i} className={`det ${active === i ? "active" : ""}`} onClick={() => { setActive(i); seek(d.start - 2); }}>
              <div className="row" style={{ gap: 6 }}>
                <span className="swatch" style={{ background: kindColour(d.kind) }} />
                <span className="k grow">{kindLabel(d.kind)}</span>
                <span className="small muted">{hms(d.start)} · {(d.end - d.start).toFixed(1)}s</span>
              </div>
              <div className="small">{d.label} <span className={d.action === "cut" ? "error" : "muted"}>({d.action})</span></div>
              {d.text && <div className="small muted">“{d.text.slice(0, 160)}”</div>}
            </div>
          ))}
          {shown.length === 0 && <p className="muted small">Nothing here.</p>}
        </div>
      </div>
    </div>
  );
}
