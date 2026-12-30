import { NextResponse } from "next/server";
import { workerAuthorised } from "@/lib/auth";
import { waitingCount } from "@/lib/queue";

/** How many lectures a worker could pick up now. Used by the Modal sweep. */
export async function GET(req: Request) {
  if (!workerAuthorised(req)) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  return NextResponse.json({ waiting: await waitingCount() });
}
