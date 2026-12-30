import { NextResponse } from "next/server";
import { currentEmail } from "@/lib/auth";
import { getLecture, q } from "@/lib/db";
import { wakeWorker } from "@/lib/wake";

type Ctx = { params: Promise<{ id: string }> };

export async function GET(_req: Request, { params }: Ctx) {
  if (!(await currentEmail())) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const l = await getLecture((await params).id);
  if (!l) return NextResponse.json({ error: "not found" }, { status: 404 });
  return NextResponse.json({ id: l.id, status: l.status, progress: l.progress, error: l.error, updated_at: l.updated_at });
}

/** action: "start" (all parts uploaded -> queue it) or "retry" (failed -> queue again). */
export async function POST(req: Request, { params }: Ctx) {
  const email = await currentEmail();
  if (!email) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const l = await getLecture((await params).id);
  if (!l) return NextResponse.json({ error: "not found" }, { status: 404 });
  const { action } = (await req.json().catch(() => ({}))) as { action?: string };
  if (action === "start" && l.status === "uploading" && l.owner_email === email) {
    await q("update lectures set status = 'queued', updated_at = now() where id = $1 and status = 'uploading'", [l.id]);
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
  return NextResponse.json({ error: `cannot ${action} a lecture that is ${l.status}` }, { status: 409 });
}
