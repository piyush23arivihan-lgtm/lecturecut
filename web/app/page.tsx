import Link from "next/link";
import { q, type Lecture } from "@/lib/db";
import { hms } from "@/lib/format";
import { subjectName } from "@/lib/subjects";

export const dynamic = "force-dynamic";

export default async function Home() {
  const rows = await q<Lecture>(
    "select id, name, subject, owner_email, status, progress, summary, error, created_at from lectures order by created_at desc limit 200",
  );
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 12 }}>
        <h2 className="grow" style={{ margin: 0 }}>Lectures</h2>
        <Link href="/new" className="btn">New lecture</Link>
      </div>
      {rows.length === 0 ? (
        <p className="muted">Nothing yet. Upload the raw camera files of a lecture to get a first-pass edit.</p>
      ) : (
        <table>
          <thead>
            <tr><th>Lecture</th><th>Subject</th><th>Status</th><th>Length</th><th>Cut</th><th>By</th><th>Added</th></tr>
          </thead>
          <tbody>
            {rows.map((l) => (
              <tr key={l.id}>
                <td><Link href={`/lectures/${l.id}`}>{l.name}</Link></td>
                <td className="small">{subjectName(l.subject)}</td>
                <td>
                  <span className={`pill ${l.status}`}>{l.status}</span>
                  {l.status === "running" && l.progress?.label && (
                    <div className="small muted">{l.progress.label}</div>
                  )}
                </td>
                <td>{l.summary ? hms(l.summary.total_seconds) : "–"}</td>
                <td>{l.summary ? `${hms(l.summary.removed_seconds)} (${l.summary.removed_pct.toFixed(1)}%)` : "–"}</td>
                <td className="small muted">{l.owner_email.split("@")[0]}</td>
                <td className="small muted">{new Date(l.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
