import Link from "next/link";
import { q, type Lecture } from "@/lib/db";
import { cutDecisionCount, hms, statusText, when } from "@/lib/format";
import { SUBJECTS, subjectName } from "@/lib/subjects";

export const dynamic = "force-dynamic";

const VIEWS = [
  ["all", "All"],
  ["review", "Needs review"],
  ["working", "In progress"],
  ["done", "Edited"],
  ["failed", "Failed"],
] as const;

type View = (typeof VIEWS)[number][0];

export default async function Home({ searchParams }: { searchParams: Promise<{ view?: string; subject?: string }> }) {
  const sp = await searchParams;
  const view: View = (VIEWS.find(([k]) => k === sp.view)?.[0] ?? "all") as View;
  const subject = SUBJECTS.some((s) => s.id === sp.subject) ? sp.subject! : "";

  const rows = await q<Lecture>(
    `select id, name, subject, owner_email, status, job, progress, summary, decisions, error, created_at
       from lectures order by created_at desc limit 300`,
  );
  const counts = {
    all: rows.length,
    review: rows.filter((l) => l.status === "review").length,
    working: rows.filter((l) => ["uploading", "queued", "running"].includes(l.status)).length,
    done: rows.filter((l) => l.status === "done").length,
    failed: rows.filter((l) => l.status === "failed").length,
  };
  const shown = rows.filter((l) =>
    (!subject || l.subject === subject) &&
    (view === "all" ? true
      : view === "working" ? ["uploading", "queued", "running"].includes(l.status)
      : l.status === view));

  const link = (v: string, s: string) => {
    const p = new URLSearchParams();
    if (v !== "all") p.set("view", v);
    if (s) p.set("subject", s);
    const qs = p.toString();
    return qs ? `/?${qs}` : "/";
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Lectures</h1>
          <p className="muted">Upload a raw recording, review the suggested cuts, download the edit.</p>
        </div>
      </div>

      <div className="filters">
        <div className="segmented">
          {VIEWS.map(([k, label]) => (
            <Link key={k} href={link(k, subject)} className={view === k ? "on" : ""}>
              {label} <span className="count">{counts[k]}</span>
            </Link>
          ))}
        </div>
        <div className="segmented">
          <Link href={link(view, "")} className={!subject ? "on" : ""}>All subjects</Link>
          {SUBJECTS.map((s) => (
            <Link key={s.id} href={link(view, s.id)} className={subject === s.id ? "on" : ""}>{s.name}</Link>
          ))}
        </div>
      </div>

      <div className="card flush">
        {rows.length === 0 ? (
          <div className="empty-state">
            <p className="strong">No lectures yet</p>
            <p className="muted">Upload the raw camera files of a lecture to get suggested cuts and a transcript.</p>
            <Link href="/new" className="btn">+ New lecture</Link>
          </div>
        ) : shown.length === 0 ? (
          <p className="empty">Nothing matches this filter.</p>
        ) : (
          <table className="list">
            <thead>
              <tr><th>Lecture</th><th>Status</th><th>Length</th><th>Cuts</th><th>Added</th></tr>
            </thead>
            <tbody>
              {shown.map((l) => {
                const decided = cutDecisionCount(l.decisions);
                const final = l.summary?.final;
                return (
                  <tr key={l.id} className="clickable">
                    <td>
                      <Link href={`/lectures/${l.id}`} className="row-link strong">{l.name}</Link>
                      <div className="small muted">{subjectName(l.subject)} · {l.owner_email.split("@")[0]}</div>
                    </td>
                    <td>
                      <span className={`pill ${l.status}`}>{statusText(l.status, l.job)}</span>
                      {l.status === "running" && l.progress?.label && <div className="small muted">{l.progress.label}</div>}
                    </td>
                    <td className="mono">{l.summary ? hms(l.summary.total_seconds) : "–"}</td>
                    <td className="small">
                      {final ? `${final.cuts} cut · ${hms(final.removed_seconds)}`
                        : l.summary ? `${l.summary.num_cuts} suggested${decided ? ` · ${decided} decided` : ""}` : "–"}
                    </td>
                    <td className="small muted">{when(l.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
