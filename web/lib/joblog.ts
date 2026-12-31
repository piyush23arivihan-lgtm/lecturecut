import { q } from "@/lib/db";

/** One line of a lecture's processing log, shown on the lecture page. */
export type LogEntry = {
  t: string;                       // ISO time
  level?: "info" | "warning" | "error";
  msg?: string;                    // a worker log line
  stage?: string;                  // or a stage event
  label?: string;
  status?: string;                 // running | done | cached
};

const KEEP = 300;

/** Append entries, keeping the newest KEEP. One statement, so concurrent posts cannot drop lines. */
export async function appendLog(id: string, entries: LogEntry[]): Promise<void> {
  if (!entries.length) return;
  await q(
    `update lectures set log = (
        select coalesce(jsonb_agg(e order by i), '[]'::jsonb) from (
          select e, i from jsonb_array_elements(coalesce(log, '[]'::jsonb) || $2::jsonb) with ordinality as x(e, i)
           order by i desc limit ${KEEP}) s)
      where id = $1`,
    [id, JSON.stringify(entries)],
  );
}

export function cleanLines(raw: unknown): LogEntry[] {
  if (!Array.isArray(raw)) return [];
  return raw.slice(0, 200).map((r) => {
    const o = (r || {}) as Record<string, unknown>;
    const level = o.level === "warning" || o.level === "error" ? o.level : "info";
    const t = typeof o.t === "string" && !Number.isNaN(Date.parse(o.t)) ? o.t : new Date().toISOString();
    return { t, level, msg: String(o.msg || "").slice(0, 400) } as LogEntry;
  }).filter((e) => e.msg);
}
