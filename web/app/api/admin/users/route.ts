import { NextResponse } from "next/server";
import { currentAdmin } from "@/lib/auth";
import { q } from "@/lib/db";
import { hashPassword } from "@/lib/password";
import { EMAIL_RE, newPassword, type UserRow } from "@/lib/users";

const LIST = `select email, name, role, active, coalesce(locked_until > now(), false) as locked,
                    last_login_at, created_at, created_by
               from users order by role = 'admin' desc, created_at`;

const bad = (error: string, status = 400) => NextResponse.json({ error }, { status });

export async function GET() {
  if (!(await currentAdmin())) return bad("Admins only.", 403);
  return NextResponse.json({ users: await q<UserRow>(LIST) });
}

type Body = { action?: string; email?: string; name?: string; role?: string };

/** action: add | reset | disable | enable | role. Add and reset return a one-time password. */
export async function POST(req: Request) {
  const admin = await currentAdmin();
  if (!admin) return bad("Admins only.", 403);
  const b = (await req.json().catch(() => ({}))) as Body;
  const email = String(b.email || "").trim().toLowerCase().slice(0, 200);
  if (!EMAIL_RE.test(email)) return bad("Enter a valid email.");
  const role = b.role === "admin" ? "admin" : "user";

  const lastAdmin = async () => {
    const [{ n }] = await q<{ n: number }>("select count(*)::int as n from users where role = 'admin' and active");
    return n <= 1;
  };

  switch (b.action) {
    case "add": {
      const pw = newPassword();
      const name = String(b.name || "").trim().slice(0, 120) || null;
      const rows = await q(
        `insert into users (email, name, password_hash, role, created_by) values ($1, $2, $3, $4, $5)
         on conflict (email) do nothing returning email`,
        [email, name, await hashPassword(pw), role, admin.email],
      );
      if (!rows.length) return bad("This email already has an account. Use Reset password instead.", 409);
      return NextResponse.json({ ok: true, password: pw });
    }
    case "reset": {
      const pw = newPassword();
      const rows = await q(
        "update users set password_hash = $2, failed_attempts = 0, locked_until = null where email = $1 returning email",
        [email, await hashPassword(pw)],
      );
      if (!rows.length) return bad("No such user.", 404);
      return NextResponse.json({ ok: true, password: pw });
    }
    case "disable":
    case "enable": {
      if (email === admin.email) return bad("You cannot disable your own account.");
      const rows = await q("update users set active = $2 where email = $1 returning email", [email, b.action === "enable"]);
      if (!rows.length) return bad("No such user.", 404);
      return NextResponse.json({ ok: true });
    }
    case "role": {
      if (email === admin.email && role !== "admin") return bad("You cannot remove your own admin rights.");
      const [u] = await q<{ role: string }>("select role from users where email = $1", [email]);
      if (!u) return bad("No such user.", 404);
      if (u.role === "admin" && role !== "admin" && (await lastAdmin())) return bad("At least one admin must remain.");
      await q("update users set role = $2 where email = $1", [email, role]);
      return NextResponse.json({ ok: true });
    }
    default:
      return bad("Unknown action.");
  }
}
