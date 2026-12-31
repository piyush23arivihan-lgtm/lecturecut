"use client";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { SUBJECTS } from "@/lib/subjects";

const PART_SIZE = 64 * 1024 * 1024; // must match lib/s3.ts
const CONCURRENCY = 4;

type Progress = { done: number; total: number };

async function api(body: unknown) {
  const r = await fetch("/api/uploads", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `upload broker: ${r.status}`);
  return r.json();
}

/** Browser -> bucket multipart upload: 64 MB chunks, 4 in flight, each retried. */
async function uploadFile(file: File, key: string, onBytes: (n: number) => void, signal: AbortSignal) {
  const { uploadId } = await api({ action: "create", key, contentType: file.type || "video/mp4" });
  const count = Math.max(1, Math.ceil(file.size / PART_SIZE));
  const etags: { PartNumber: number; ETag: string }[] = [];
  let next = 1;
  try {
    const work = async () => {
      while (next <= count) {
        const n = next++;
        const blob = file.slice((n - 1) * PART_SIZE, Math.min(n * PART_SIZE, file.size));
        for (let attempt = 1; ; attempt++) {
          try {
            const { urls } = await api({ action: "sign", key, uploadId, partNumbers: [n] });
            const r = await fetch(urls[0].url, { method: "PUT", body: blob, signal });
            if (!r.ok) throw new Error(`part ${n}: HTTP ${r.status}`);
            const etag = r.headers.get("etag");
            if (!etag) throw new Error("bucket CORS must expose the ETag header (see README)");
            etags.push({ PartNumber: n, ETag: etag });
            onBytes(blob.size);
            break;
          } catch (e) {
            if (signal.aborted || attempt >= 4 || String(e).includes("ETag")) throw e;
            await new Promise((res) => setTimeout(res, 1500 * attempt));
          }
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(CONCURRENCY, count) }, work));
    await api({ action: "complete", key, uploadId, parts: etags });
  } catch (e) {
    await api({ action: "abort", key, uploadId }).catch(() => {});
    throw e;
  }
}

export default function NewLecture() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [subject, setSubject] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [over, setOver] = useState(false);
  const [adv, setAdv] = useState(false);
  const [opts, setOpts] = useState<{ pause: number | ""; noiseDb: number; maxRemoved: number; cutFillers: boolean; retakes: boolean; model: string; language: string }>({ pause: "", noiseDb: -34, maxRemoved: 35, cutFillers: false, retakes: true, model: "", language: "" });
  const [busy, setBusy] = useState(false);
  const [prog, setProg] = useState<Progress | null>(null);
  const [err, setErr] = useState("");
  const abort = useRef<AbortController | null>(null);

  const add = (list: FileList | null) => {
    if (!list) return;
    const more = Array.from(list).filter((f) => /\.(mp4|mov|mkv|mts|m2ts|ts|avi|m4v|webm)$/i.test(f.name));
    const all = [...files, ...more].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    setFiles(all);
    if (!name && all.length) setName(all[0].name.replace(/\.[^.]+$/, "").replace(/[_-]?\d+$/, ""));
  };
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= files.length) return;
    const f = [...files];
    [f[i], f[j]] = [f[j], f[i]];
    setFiles(f);
  };

  async function submit() {
    setErr("");
    setBusy(true);
    abort.current = new AbortController();
    try {
      const options: Record<string, unknown> = {
        noiseDb: opts.noiseDb, maxRemoved: opts.maxRemoved,
        cutFillers: opts.cutFillers, retakes: opts.retakes,
      };
      // Left empty, the pause threshold comes from the subject profile
      // (Physics and Chemistry wait longer, because of silent board work).
      if (opts.pause !== "") options.pause = opts.pause;
      if (opts.model) options.model = opts.model;
      if (opts.language) options.language = opts.language;
      const r = await fetch("/api/lectures", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ name, subject, parts: files.map((f) => ({ name: f.name, size: f.size })), options }),
      });
      const created = await r.json();
      if (!r.ok) throw new Error(created.error || "could not create lecture");
      const total = files.reduce((s, f) => s + f.size, 0);
      let done = 0;
      setProg({ done, total });
      for (let i = 0; i < files.length; i++) {
        await uploadFile(files[i], created.keys[i], (n) => { done += n; setProg({ done, total }); }, abort.current.signal);
      }
      const s = await fetch(`/api/lectures/${created.id}`, {
        method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ action: "start" }),
      });
      if (!s.ok) throw new Error((await s.json()).error || "could not queue");
      router.push(`/lectures/${created.id}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  const gb = (n: number) => (n / 1024 ** 3).toFixed(2) + " GB";
  return (
    <div className="card" style={{ maxWidth: 860 }}>
      <h1>New lecture</h1>
      <p className="muted small" style={{ marginBottom: 16 }}>
        Upload all camera files of one lecture. You get suggested cuts and a transcript to review; nothing is cut until you approve it.
      </p>
      <div className="form-grid" style={{ marginBottom: 16 }}>
      <label className="field">
        Name
        <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Hydrocarbon L3 – Mohit sir" disabled={busy} />
      </label>

      <label className="field">
        Subject
        <select value={subject} onChange={(e) => setSubject(e.target.value)} disabled={busy} required>
          <option value="">Choose…</option>
          {SUBJECTS.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      </div>

      <div
        className={`drop ${over ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!busy) add(e.dataTransfer.files); }}
      >
        <span className="big">Drop the camera files here</span>
        all parts of one lecture, in any order, or{" "}
        <label style={{ color: "var(--accent)", cursor: "pointer", fontWeight: 600 }}>
          choose files
          <input type="file" multiple accept="video/*,.mts,.m2ts" hidden disabled={busy} onChange={(e) => add(e.target.files)} />
        </label>
      </div>

      {files.length > 0 && (
        <div className="files-table"><table>
          <thead><tr><th>#</th><th>Part (play order)</th><th>Size</th><th></th></tr></thead>
          <tbody>
            {files.map((f, i) => (
              <tr key={f.name + i}>
                <td>{i + 1}</td>
                <td>{f.name}</td>
                <td>{gb(f.size)}</td>
                <td className="actions">
                  <button className="ghost small" title="Move up" disabled={busy} onClick={() => move(i, -1)}>↑</button>
                  <button className="ghost small" title="Move down" disabled={busy} onClick={() => move(i, 1)}>↓</button>
                  <button className="ghost small danger" title="Remove" disabled={busy} onClick={() => setFiles(files.filter((_, k) => k !== i))}>✕</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}

      <details className="adv" open={adv} onToggle={(e) => setAdv((e.target as HTMLDetailsElement).open)}>
        <summary>Advanced settings</summary>
        <div className="form-grid" style={{ marginBottom: 14 }}>
          <label className="field">Cut pauses longer than (s)
            <input type="number" step="0.5" min="0.5" max="60" placeholder="subject default" value={opts.pause} onChange={(e) => setOpts({ ...opts, pause: e.target.value === "" ? "" : +e.target.value })} />
          </label>
          <label className="field">Silence below (dB)
            <input type="number" step="1" min="-70" max="-10" value={opts.noiseDb} onChange={(e) => setOpts({ ...opts, noiseDb: +e.target.value })} />
          </label>
          <label className="field">Suggest at most (% of the lecture)
            <input type="number" step="1" min="1" max="90" value={opts.maxRemoved} onChange={(e) => setOpts({ ...opts, maxRemoved: +e.target.value })} />
          </label>
          <label className="field">Speech model
            <select value={opts.model} onChange={(e) => setOpts({ ...opts, model: e.target.value })}>
              <option value="">worker default</option>
              <option value="small">small (fast)</option>
              <option value="medium">medium</option>
              <option value="large-v3">large-v3 (best)</option>
            </select>
          </label>
          <label className="row small"><input type="checkbox" checked={opts.retakes} onChange={(e) => setOpts({ ...opts, retakes: e.target.checked })} /> Look for retakes</label>
          <label className="row small"><input type="checkbox" checked={opts.cutFillers} onChange={(e) => setOpts({ ...opts, cutFillers: e.target.checked })} /> Suggest cutting filler words</label>
        </div>
      </details>

      {prog && (
        <div style={{ marginBottom: 12 }}>
          <div className="bar"><span style={{ width: `${(100 * prog.done) / Math.max(1, prog.total)}%` }} /></div>
          <div className="small muted">Uploading {gb(prog.done)} of {gb(prog.total)} – keep this tab open</div>
        </div>
      )}
      {err && <p className="error">{err}</p>}
      <div className="row">
        <button disabled={busy || !files.length || !name.trim() || !subject} onClick={submit}>{busy ? "Uploading…" : "Upload and analyse"}</button>
        {busy && <button className="secondary" onClick={() => abort.current?.abort()}>Cancel</button>}
      </div>
    </div>
  );
}
