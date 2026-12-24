import { NextResponse } from "next/server";
import { currentEmail } from "@/lib/auth";
import { q } from "@/lib/db";
import { hashPassword, verifyPassword } from "@/lib/password";

export async function POST(req: Request) {
  const email = await currentEmail();
  if (!email) return NextResponse.json({ error: "unauthorised" }, { status: 401 });
  const { current, next } = (await req.json().catch(() => ({}))) as { current?: string; next?: string };
  if (!next || next.length < 10 || next.length > 200)
    return NextResponse.json({ error: "New password must be at least 10 characters." }, { status: 400 });
  const [u] = await q<{ password_hash: string }>("select password_hash from users where email = $1 and active", [email]);
  if (!u) return NextResponse.json({ error: "This account signs in with Google." }, { status: 400 });
  if (!(await verifyPassword(String(current || ""), u.password_hash)))
    return NextResponse.json({ error: "Current password is wrong." }, { status: 400 });
  await q("update users set password_hash = $2 where email = $1", [email, await hashPassword(next)]);
  return NextResponse.json({ ok: true });
}
