import { neon } from "@neondatabase/serverless";

export type Status = "uploading" | "queued" | "running" | "done" | "failed";

export interface Lecture {
  id: string;
  name: string;
  subject: string | null;
  owner_email: string;
  status: Status;
  options: Record<string, unknown>;
  parts: string[];
  progress: { stage?: string; label?: string; status?: string } | null;
  summary: {
    total_seconds: number;
    removed_seconds: number;
    kept_seconds: number;
    removed_pct: number;
    num_cuts: number;
    over_budget?: boolean;
    by_kind: Record<string, { count: number; seconds: number; action: string }>;
  } | null;
  outputs: Record<string, string> | null;
  error: string | null;
  worker: string | null;
  attempts: number;
  created_at: string;
  updated_at: string;
}

let _sql: ReturnType<typeof neon> | null = null;

/** Parameterised query; never interpolate user input into `text`. */
export async function q<T = Record<string, unknown>>(text: string, params: unknown[] = []): Promise<T[]> {
  if (!_sql) {
    const url = process.env.DATABASE_URL;
    if (!url) throw new Error("DATABASE_URL is not set");
    _sql = neon(url);
  }
  return (await _sql.query(text, params)) as T[];
}

export async function getLecture(id: string): Promise<Lecture | null> {
  if (!isUuid(id)) return null;
  const rows = await q<Lecture>("select * from lectures where id = $1", [id]);
  return rows[0] ?? null;
}

export function isUuid(s: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(s);
}
