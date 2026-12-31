import { NextResponse } from "next/server";
import { approvedSpans, loadCandidates } from "@/lib/candidates";
import { currentEmail } from "@/lib/auth";
import { getLecture, q, type Decision } from "@/lib/db";
import { wakeWorker } from "@/lib/wake";

type Ctx = { params: Promise<{ id: string }> };

export async function GET(_req: Request, { params }: Ctx) {
  if (!(await currentEmail())) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const l = await getLecture((await params).id);
  if (!l) return NextResponse.json({ error: "not found" }, { status: 404 });
  return NextResponse.json({ id: l.id, status: l.status, job: l.job, progress: l.progress, error: l.error, log: l.log || [], updated_at: l.updated_at });
}

/** Decisions can change while the lecture is waiting for review, after an edit
 *  was made (to make a new one), or after a render failed. */
const DECIDABLE = (status: string, job: string) => status === "review" || status === "done" || (status === "failed" && job === "render");

/**
 * action:
 *  start   all parts uploaded -> queue the analysis
 *  retry   failed -> queue the same step again
 *  decide  { decisions: { <id>: "approve" | "reject" | null } } merged into the saved ones.
 *          c001.. = cuts (approve = cut it); f001.. = content-check statements (approve = correct, reject = wrong)
 *  render  make the edited video from the approved cuts only
 *  reanalyse  run the analysis again (newer detectors); clears decisions
 */
export async function POST(req: Request, { params }: Ctx) {
  const email = await currentEmail();
  if (!email) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const l = await getLecture((await params).id);
  if (!l) return NextResponse.json({ error: "not found" }, { status: 404 });
  const body = (await req.json().catch(() => ({}))) as { action?: string; decisions?: Record<string, Decision | null> };
  const action = body.action;

  if (action === "start" && l.status === "uploading" && l.owner_email === email) {
    await q("update lectures set status = 'queued', job = 'analyse', updated_at = now() where id = $1 and status = 'uploading'", [l.id]);
    await wakeWorker();
    return NextResponse.json({ ok: true });
  }

  if (action === "retry" && l.status === "failed") {
    await q(
      "update lectures set status = 'queued', error = null, progress = null, worker = null, attempts = 0, updated_at = now() where id = $1 and status = 'failed'",
      [l.id],
    );
    await wakeWorker();
    return NextResponse.json({ ok: true });
  }

  if (action === "decide" && DECIDABLE(l.status, l.job)) {
    const set: Record<string, Decision> = {};
    const unset: string[] = [];
    for (const [id, v] of Object.entries(body.decisions || {}).slice(0, 2000)) {
      if (!/^[cf]\d{1,5}$/.test(id)) continue;
      if (v === "approve" || v === "reject") set[id] = v;
      else unset.push(id);
    }
    const [row] = await q<{ decisions: Record<string, Decision> }>(
      `update lectures set decisions = (coalesce(decisions, '{}'::jsonb) - $3::text[]) || $2::jsonb, updated_at = now()
        where id = $1 returning decisions`,
      [l.id, JSON.stringify(set), unset],
    );
    return NextResponse.json({ ok: true, decisions: row?.decisions || {} });
  }

  if (action === "render" && DECIDABLE(l.status, l.job)) {
    // Undecided candidates are not cut: only an explicit approval removes footage.
    const spans = approvedSpans(await loadCandidates(l), l.decisions || {});
    await q(
      `update lectures set status = 'queued', job = 'render', render_cuts = $2, error = null, progress = null,
              worker = null, attempts = 0, updated_at = now()
        where id = $1`,
      [l.id, JSON.stringify(spans)],
    );
    await wakeWorker();
    return NextResponse.json({ ok: true, cuts: spans.length });
  }

  if (action === "reanalyse" && ["review", "done", "failed"].includes(l.status) && l.parts.length) {
    await q(
      `update lectures set status = 'queued', job = 'analyse', decisions = '{}'::jsonb, render_cuts = null,
              error = null, progress = null, worker = null, attempts = 0, updated_at = now()
        where id = $1`,
      [l.id],
    );
    await wakeWorker();
    return NextResponse.json({ ok: true });
  }

  return NextResponse.json({ error: `cannot ${action} a lecture that is ${l.status}` }, { status: 409 });
}
