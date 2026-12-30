import { NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { waitingCount } from "@/lib/queue";
import { wakeStatus, wakeWorker } from "@/lib/wake";

/**
 * Vercel Cron (Pro only; add to vercel.json, see README section 5): starts GPU workers if lectures are
 * still waiting, e.g. after a missed wake-up or a crashed worker. Vercel sends
 * "Authorization: Bearer $CRON_SECRET".
 */
export async function GET(req: Request) {
  const secret = process.env.CRON_SECRET;
  const got = Buffer.from(req.headers.get("authorization") || "");
  const want = Buffer.from(`Bearer ${secret}`);
  if (!secret || got.length !== want.length || !timingSafeEqual(got, want)) {
    return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  }
  const waiting = await waitingCount();
  const started = waiting > 0 ? await wakeWorker(waiting) : 0;
  return NextResponse.json({ waiting, started, error: wakeStatus.lastError || undefined });
}
