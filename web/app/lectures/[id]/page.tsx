import Link from "next/link";
import { notFound } from "next/navigation";
import { currentEmail } from "@/lib/auth";
import { loadCandidates } from "@/lib/candidates";
import { getLecture } from "@/lib/db";
import { hms, statusText, when } from "@/lib/format";
import { signedGet } from "@/lib/s3";
import { subjectName } from "@/lib/subjects";
import { loadClaims, loadTranscript } from "@/lib/transcript";
import { Live, Reanalyse, Retry, RunLog } from "./live";
import { Workspace } from "./workspace";

export const dynamic = "force-dynamic";

type Dl = [key: string, label: string, hint: string];
const GROUPS: [string, Dl[]][] = [
  ["Edited video", [
    ["edited", "Edited video (MP4)", "Only the cuts you approved"],
    ["edited_srt", "Subtitles for the edited video (SRT)", "Timed to the edited video"],
    ["edited_txt", "Transcript of the edited video (TXT)", "Plain text with timestamps"],
    ["final_edl", "Final timeline (EDL)", "The approved cuts, for Resolve / Premiere"],
  ]],
  ["Transcript of the full lecture", [
    ["transcript_txt", "Transcript (TXT)", "Plain text with timestamps"],
    ["srt", "Subtitles (SRT)", "Timed to the original recording"],
  ]],
  ["For editors and experts", [
    ["edl", "Suggested timeline (EDL)", "Every suggested cut, before review"],
    ["markers_csv", "Resolve markers (CSV)", "Every flag as a timeline marker"],
    ["flags_csv", "All flags (CSV)", "Spreadsheet of everything found"],
    ["concepts", "Content check sheet (MD)", "Statements for the subject expert"],
    ["report", "HTML report", "Stand-alone report"],
  ]],
];

export default async function LecturePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [l, email] = await Promise.all([getLecture(id), currentEmail()]);
  if (!l) notFound();

  const busy = l.status === "queued" || l.status === "running";
  const analysed = !!l.outputs?.plan;
  const canReanalyse = !!l.outputs?.plan && ["review", "done", "failed"].includes(l.status);
  const pill = (
    <div className="row gap-s">
      {canReanalyse && <Reanalyse id={l.id} decided={Object.keys(l.decisions || {}).length} />}
      <span className={`pill ${l.status}`}>{statusText(l.status, l.job)}</span>
    </div>
  );
  const head = (
    <div className="page-head">
      <div>
        <Link href="/" className="small back">← Lectures</Link>
        <h1>{l.name}</h1>
        <p className="small muted">
          {subjectName(l.subject)} · {l.parts.length} part{l.parts.length > 1 ? "s" : ""} · {l.owner_email.split("@")[0]} · {when(l.created_at)}
        </p>
      </div>
      {pill}
    </div>
  );

  // Not analysed yet, or (re-)analysing: upload, waiting, analysing or a failed analysis.
  if (!analysed || (l.job === "analyse" && (busy || l.status === "failed"))) {
    return (
      <>
        {head}
        <div className="card narrow-ish">
          {l.status === "failed" ? (
            <>
              <p className="strong">The analysis stopped.</p>
              <p className="error small">{l.error || "Processing failed."}</p>
              <Retry id={l.id} />
              {(l.log || []).length > 0 && <RunLog log={l.log} job={l.job} running={false} />}
            </>
          ) : l.status === "uploading" ? (
            <p className="muted">
              The upload has not finished.{l.owner_email === email ? " If the upload tab was closed, add the lecture again." : ""}
            </p>
          ) : (
            <Live id={l.id} initial={{ status: l.status, job: l.job, progress: l.progress, log: l.log || [] }} />
          )}
        </div>
      </>
    );
  }

  const out = l.outputs || {};
  const s = l.summary!;
  // Only a video made from approved cuts counts; lectures from before the review
  // step have an automatic edit, which is not offered.
  const final = s.final;
  const shownGroups = final ? GROUPS : GROUPS.slice(1);
  const [src, candidates, lines, claims, groups] = await Promise.all([
    out.proxy ? signedGet(out.proxy) : Promise.resolve(null),
    loadCandidates(l),
    loadTranscript(l),
    loadClaims(l),
    Promise.all(shownGroups.map(async ([title, items]) => ({
      title,
      items: await Promise.all(items.filter(([k]) => out[k]).map(async ([k, label, hint]) => ({
        k, label, hint, url: await signedGet(out[k], out[k].split("/").pop()),
      }))),
    }))),
  ]);
  const renderJob = l.job === "render";
  const canDecide = !busy && (l.status === "review" || l.status === "done" || (l.status === "failed" && renderJob));
  const suggested = candidates.filter((c) => c.suggested).length;
  const edited = final ? groups[0].items.find((d) => d.k === "edited") : undefined;

  return (
    <>
      {head}

      <div className="stats">
        <div className="stat"><span>Recording</span><b>{hms(s.total_seconds)}</b></div>
        <div className="stat"><span>Suggested cuts</span><b>{suggested}</b><em>{hms(s.removed_seconds)} in total</em></div>
        <div className="stat"><span>Flags to check</span><b>{candidates.length - suggested}</b><em>retakes, fillers, off-screen</em></div>
        {final ? (
          <div className="stat accent"><span>Edited video</span><b>{hms(final.kept_seconds)}</b><em>{final.cuts} cuts · {hms(final.removed_seconds)} removed</em></div>
        ) : (
          <div className="stat"><span>Edited video</span><b>–</b><em>made after your review</em></div>
        )}
      </div>

      {busy && renderJob && (
        <div className="card"><Live id={l.id} initial={{ status: l.status, job: l.job, progress: l.progress, log: l.log || [] }} /></div>
      )}
      {l.status === "failed" && renderJob && (
        <div className="notice bad">
          <div className="strong">Making the edited video failed.</div>
          <div className="small">{l.error}</div>
          <Retry id={l.id} />
          {(l.log || []).length > 0 && <RunLog log={l.log} job={l.job} running={false} />}
        </div>
      )}
      {(l.status === "review" || (l.status === "done" && !final)) && (
        <div className="notice info">
          Nothing is cut yet. Listen to each suggestion and choose <b>Cut it</b> or <b>Keep it</b>, then make the edited video.
          Anything you leave undecided stays in.
        </div>
      )}
      {l.status === "done" && edited && (
        <div className="notice ok row">
          <span className="grow">The edited video is ready. Change any decision below and make it again if needed.</span>
          <a className="btn" href={edited.url}>Download edited video</a>
        </div>
      )}
      {s.over_budget && (
        <p className="error small">The analysis hit the removal limit, so some suggestions were left out.</p>
      )}

      <Workspace
        id={l.id}
        src={src}
        total={s.total_seconds}
        candidates={candidates}
        decisions={l.decisions || {}}
        lines={lines}
        claims={claims}
        canDecide={canDecide}
        rendering={busy && renderJob}
        rendered={!!final}
      />

      {(l.log || []).length > 0 && !busy && (
        <details className="card fold">
          <summary><h2>Processing log</h2><span className="small muted">What the server did, step by step</span></summary>
          <RunLog log={l.log} job={l.job} running={false} />
        </details>
      )}

      <div className="card">
        <h2>Downloads</h2>
        <p className="small muted">Links stay valid for 6 hours; reload the page for fresh ones.</p>
        <div className="downloads">
          {groups.filter((g) => g.items.length).map((g) => (
            <div key={g.title}>
              <h3>{g.title}</h3>
              <ul>
                {g.items.map((d) => (
                  <li key={d.k}><a href={d.url}>{d.label}</a><span className="small muted">{d.hint}</span></li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
