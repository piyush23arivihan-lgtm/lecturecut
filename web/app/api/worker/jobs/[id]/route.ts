import { NextResponse, after } from "next/server";
import { workerAuthorised } from "@/lib/auth";
import { isUuid, q } from "@/lib/db";
import { appendLog, cleanLines } from "@/lib/joblog";
import { waitingCount } from "@/lib/queue";
import { wakeWorker } from "@/lib/wake";

type Ctx = { params: Promise<{ id: string }> };

/** Worker -> app: { type: "heartbeat" | "progress" | "log" | "done" | "failed", ... } */
export async function POST(req: Request, { params }: Ctx) {
  if (!workerAuthorised(req)) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const id = (await params).id;
  if (!isUuid(id)) return NextResponse.json({ error: "bad id" }, { status: 400 });
  const b = (await req.json().catch(() => null)) as {
    type: string;
    event?: Record<string, unknown>;
    summary?: Record<string, unknown>;
    outputs?: Record<string, string>;
    final?: Record<string, unknown>;
    job?: string;
    lines?: unknown;
    error?: string;
  } | null;
  if (!b) return NextResponse.json({ error: "bad body" }, { status: 400 });

  const prefix = `lectures/${id}/out/`;
  switch (b.type) {
    case "heartbeat":
      await q("update lectures set heartbeat_at = now() where id = $1 and status = 'running'", [id]);
      break;
    case "progress": {
      const e = b.event || {};
      const ev = { stage: String(e.stage || ""), label: String(e.label || ""), status: String(e.status || "") };
      await q(
        "update lectures set progress = $2, heartbeat_at = now(), updated_at = now() where id = $1 and status = 'running'",
        [id, JSON.stringify(ev)],
      );
      if (ev.stage) {
        await appendLog(id, [{ t: new Date().toISOString(), stage: ev.stage, label: ev.label, status: ev.status }]);
      }
      break;
    }
    case "log":
      await appendLog(id, cleanLines(b.lines));
      break;
    case "done": {
      const outputs = Object.fromEntries(
        Object.entries(b.outputs || {}).filter(([, k]) => typeof k === "string" && k.startsWith(prefix)),
      );
      if (b.job === "render") {
        // Edited video made from the approved cuts: add its files, keep the analysis.
        await q(
          `update lectures set status = 'done', outputs = coalesce(outputs, '{}'::jsonb) || $2::jsonb,
                  summary = jsonb_set(coalesce(summary, '{}'::jsonb), '{final}', $3::jsonb),
                  progress = null, error = null, updated_at = now()
            where id = $1 and status = 'running' and job = 'render'`,
          [id, JSON.stringify(outputs), JSON.stringify(b.final || {})],
        );
      } else {
        // Analysis done: nothing is cut until someone approves the cuts.
        await q(
          `update lectures set status = 'review', summary = $2, outputs = $3, decisions = '{}'::jsonb,
                  render_cuts = null, progress = null, error = null, updated_at = now()
            where id = $1 and status = 'running' and job = 'analyse'`,
          [id, JSON.stringify(b.summary || {}), JSON.stringify(outputs)],
        );
      }
      break;
    }
    case "failed":
      await appendLog(id, [{ t: new Date().toISOString(), level: "error", msg: `Stopped: ${String(b.error || "unknown error").slice(0, 300)}` }]);
      await q(
        "update lectures set status = 'failed', error = $2, updated_at = now() where id = $1 and status = 'running'",
        [id, String(b.error || "unknown error").slice(0, 2000)],
      );
      break;
    default:
      return NextResponse.json({ error: "unknown type" }, { status: 400 });
  }
  if (b.type === "done" || b.type === "failed") {
    // This execution is about to exit (one lecture each): start the next one now
    // instead of waiting for the cron sweep. slack=1: the finishing execution
    // still counts as running for a moment.
    after(async () => {
      const waiting = await waitingCount();
      if (waiting > 0) await wakeWorker(waiting, 1);
    });
  }
  return NextResponse.json({ ok: true });
}
