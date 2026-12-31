import { NextResponse } from "next/server";
import { workerAuthorised } from "@/lib/auth";
import { q, type Lecture } from "@/lib/db";
import { appendLog } from "@/lib/joblog";

// A running job whose worker has been silent this long is handed out again.
const STALE_MINUTES = 15;
const MAX_ATTEMPTS = 3;

export async function POST(req: Request) {
  if (!workerAuthorised(req)) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const { worker } = (await req.json().catch(() => ({}))) as { worker?: string };

  // Jobs that keep killing workers stop being retried.
  await q(
    `update lectures set status = 'failed', error = 'worker stopped responding ${MAX_ATTEMPTS} times', updated_at = now()
      where status = 'running' and heartbeat_at < now() - interval '${STALE_MINUTES} minutes' and attempts >= ${MAX_ATTEMPTS}`,
  );

  // One statement, so two workers can never claim the same lecture.
  const rows = await q<Lecture>(
    `update lectures set status = 'running', worker = $1, attempts = attempts + 1,
            claimed_at = now(), heartbeat_at = now(), updated_at = now(), error = null
      where id = (
        select id from lectures
         where status = 'queued'
            or (status = 'running' and heartbeat_at < now() - interval '${STALE_MINUTES} minutes')
         order by created_at
         limit 1
         for update skip locked)
      returning id, name, parts, options, job, render_cuts, outputs`,
    [String(worker || "worker").slice(0, 80)],
  );
  if (!rows.length) return new NextResponse(null, { status: 204 });
  const job = rows[0];
  await appendLog(job.id, [{
    t: new Date().toISOString(), level: "info",
    msg: `${job.job === "render" ? "Making the edited video" : "Analysis started"} on GPU worker ${String(worker || "worker").slice(0, 40)}`,
  }]);
  return NextResponse.json(job);
}
