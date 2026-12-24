import Link from "next/link";
import { notFound } from "next/navigation";
import { currentEmail } from "@/lib/auth";
import { getLecture } from "@/lib/db";
import { hms, kindColour, kindLabel } from "@/lib/format";
import { getJson, signedGet } from "@/lib/s3";
import { Live, Retry } from "./live";
import { Review, type Det } from "./review";

export const dynamic = "force-dynamic";

const DOWNLOADS: [string, string, string][] = [
  ["edited", "Edited video", "Final cut, ready to publish after review"],
  ["edl", "EDL timeline", "Import into Resolve / Premiere to fine-tune the cuts"],
  ["markers_csv", "Resolve markers", "Every flag as a timeline marker"],
  ["flags_csv", "Flags (CSV)", "All detections in a spreadsheet"],
  ["srt", "Subtitles (SRT)", "Transcript of the edited video"],
  ["concepts", "Concept review", "Statements for the subject expert to check"],
  ["report", "HTML report", "Stand-alone report"],
  ["plan", "Plan (JSON)", "Machine-readable cut plan"],
];

export default async function LecturePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [l, email] = await Promise.all([getLecture(id), currentEmail()]);
  if (!l) notFound();

  const head = (
    <div className="row" style={{ marginBottom: 12 }}>
      <div className="grow">
        <Link href="/" className="small">← All lectures</Link>
        <h2 style={{ margin: "4px 0" }}>{l.name}</h2>
        <span className="small muted">
          {l.parts.length} part{l.parts.length > 1 ? "s" : ""} · uploaded by {l.owner_email} ·{" "}
          {new Date(l.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
        </span>
      </div>
      <span className={`pill ${l.status}`}>{l.status}</span>
    </div>
  );

  if (l.status !== "done") {
    return (
      <div className="card">
        {head}
        {l.status === "failed" ? (
          <>
            <p className="error">{l.error || "Processing failed."}</p>
            <Retry id={l.id} />
          </>
        ) : l.status === "uploading" ? (
          <p className="muted">
            Upload not finished. {l.owner_email === email ? "If the upload tab was closed, create the lecture again." : ""}
          </p>
        ) : (
          <Live id={l.id} initial={{ status: l.status, progress: l.progress }} />
        )}
      </div>
    );
  }

  const out = l.outputs || {};
  const [proxyUrl, plan, links] = await Promise.all([
    out.proxy ? signedGet(out.proxy) : Promise.resolve(null),
    out.plan ? getJson<{ detections: Det[]; cuts: { start: number; end: number }[] }>(out.plan) : Promise.resolve(null),
    Promise.all(
      DOWNLOADS.filter(([k]) => out[k]).map(async ([k, label, hint]) => ({
        k, label, hint, url: await signedGet(out[k], out[k].split("/").pop()),
      })),
    ),
  ]);
  const s = l.summary!;

  return (
    <>
      <div className="card">
        {head}
        <div className="stats">
          <div className="stat"><div className="small muted">Source</div><div className="v">{hms(s.total_seconds)}</div></div>
          <div className="stat"><div className="small muted">Edited</div><div className="v">{hms(s.kept_seconds)}</div></div>
          <div className="stat"><div className="small muted">Removed</div><div className="v">{hms(s.removed_seconds)} <span className="small muted">({s.removed_pct.toFixed(1)}%)</span></div></div>
          <div className="stat"><div className="small muted">Cuts</div><div className="v">{s.num_cuts}</div></div>
        </div>
        {s.over_budget && (
          <p className="error small">The plan hit the removal limit, so some suggested cuts were skipped. Check the review list.</p>
        )}
        <table style={{ marginTop: 14 }}>
          <thead><tr><th>Found</th><th>Count</th><th>Time</th><th>Action</th></tr></thead>
          <tbody>
            {Object.entries(s.by_kind).sort((a, b) => b[1].seconds - a[1].seconds).map(([k, v]) => (
              <tr key={k}>
                <td><span className="swatch" style={{ background: kindColour(k) }} />{kindLabel(k)}</td>
                <td>{v.count}</td>
                <td>{v.seconds.toFixed(1)} s</td>
                <td className="small">{v.action}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Review</h3>
        {proxyUrl && plan ? (
          <Review src={proxyUrl} detections={plan.detections} cuts={plan.cuts} total={s.total_seconds} />
        ) : (
          <p className="muted">Preview not available for this lecture.</p>
        )}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Downloads</h3>
        <p className="small muted">Links stay valid for 6 hours; reload the page for fresh ones.</p>
        <ul className="files">
          {links.map((d) => (
            <li key={d.k}><a href={d.url}>{d.label}</a> <span className="small muted">– {d.hint}</span></li>
          ))}
        </ul>
      </div>
    </>
  );
}
