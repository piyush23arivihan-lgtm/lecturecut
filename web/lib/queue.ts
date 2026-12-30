import { q } from "@/lib/db";

// Same rule as worker/claim: queued, or running with a silent worker.
export const STALE_MINUTES = 15;

/** How many lectures a worker could pick up now. */
export async function waitingCount(): Promise<number> {
  const [{ waiting }] = await q<{ waiting: number }>(
    `select count(*)::int as waiting from lectures
      where status = 'queued'
         or (status = 'running' and heartbeat_at < now() - interval '${STALE_MINUTES} minutes')`,
  );
  return waiting;
}
