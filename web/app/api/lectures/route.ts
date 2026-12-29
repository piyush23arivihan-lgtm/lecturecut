import { NextResponse } from "next/server";
import { currentEmail } from "@/lib/auth";
import { q, type Lecture } from "@/lib/db";
import { safeFileName } from "@/lib/s3";
import { isSubject } from "@/lib/subjects";

const VIDEO = /\.(mp4|mov|mkv|mts|m2ts|ts|avi|m4v|webm)$/i;
const MAX_PARTS = 20;
const MAX_BYTES = 50 * 1024 ** 3; // per part

export async function GET() {
  const email = await currentEmail();
  if (!email) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const rows = await q<Lecture>(
    "select id, name, subject, owner_email, status, progress, summary, error, created_at, updated_at from lectures order by created_at desc limit 200",
  );
  return NextResponse.json(rows);
}

/** Create a lecture and reserve one S3 key per raw part (in play order). */
export async function POST(req: Request) {
  const email = await currentEmail();
  if (!email) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const body = (await req.json().catch(() => null)) as {
    name?: string;
    subject?: string;
    parts?: { name: string; size: number }[];
    options?: Record<string, unknown>;
  } | null;
  const name = (body?.name || "").trim().slice(0, 120);
  const parts = body?.parts || [];
  if (!name) return NextResponse.json({ error: "name is required" }, { status: 400 });
  const subject = body?.subject;
  if (!isSubject(subject)) return NextResponse.json({ error: "choose a subject" }, { status: 400 });
  if (!parts.length || parts.length > MAX_PARTS)
    return NextResponse.json({ error: `1 to ${MAX_PARTS} video parts` }, { status: 400 });
  for (const p of parts) {
    if (!VIDEO.test(p.name)) return NextResponse.json({ error: `not a video file: ${p.name}` }, { status: 400 });
    if (!(p.size > 0 && p.size <= MAX_BYTES)) return NextResponse.json({ error: `bad size: ${p.name}` }, { status: 400 });
  }
  const o = body?.options || {};
  const num = (v: unknown, lo: number, hi: number) =>
    typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi ? v : undefined;
  const options = {
    subject,
    pause: num(o.pause, 0.5, 60),
    noiseDb: num(o.noiseDb, -70, -10),
    maxRemoved: num(o.maxRemoved, 1, 90),
    cutFillers: o.cutFillers === true,
    retakes: o.retakes !== false,
    language: typeof o.language === "string" && /^[a-z]{2}$/.test(o.language) ? o.language : undefined,
    model: ["small", "medium", "large-v3"].includes(String(o.model)) ? String(o.model) : undefined,
  };

  const [row] = await q<{ id: string }>(
    "insert into lectures (name, subject, owner_email, options) values ($1, $2, $3, $4) returning id",
    [name, subject, email, JSON.stringify(options)],
  );
  const keys = parts.map((p, i) => `lectures/${row.id}/src/${String(i).padStart(2, "0")}_${safeFileName(p.name)}`);
  await q("update lectures set parts = $2, updated_at = now() where id = $1", [row.id, JSON.stringify(keys)]);
  return NextResponse.json({ id: row.id, keys });
}
