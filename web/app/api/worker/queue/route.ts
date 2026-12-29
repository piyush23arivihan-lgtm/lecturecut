import { NextResponse } from "next/server";
import { workerAuthorised } from "@/lib/auth";
import { q } from "@/lib/db";

// Same rule as claim/route.ts: queued, or running with a silent worker.
const STALE_MINUTES = 15;

/** How many lectures a worker could pick up now. Used by the Modal sweep. */
export async function GET(req: Request) {
  if (!workerAuthorised(req)) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const [{ waiting }] = await q<{ waiting: number }>(
    `select count(*)::int as waiting from lectures
      where status = 'queued'
         or (status = 'running' and heartbeat_at < now() - interval '${STALE_MINUTES} minutes')`,
  );
  return NextResponse.json({ waiting });
}
