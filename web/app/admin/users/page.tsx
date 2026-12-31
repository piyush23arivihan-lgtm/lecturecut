import { currentAdmin } from "@/lib/auth";
import { q } from "@/lib/db";
import type { UserRow } from "@/lib/users";
import { Users } from "./users";

export const dynamic = "force-dynamic";

export default async function UsersPage() {
  const admin = await currentAdmin();
  if (!admin) {
    return (
      <div className="card narrow">
        <h1>Team</h1>
        <p className="muted">Only admins can manage accounts. Ask an admin if you need someone added.</p>
      </div>
    );
  }
  const users = await q<UserRow>(
    `select email, name, role, active, coalesce(locked_until > now(), false) as locked,
            last_login_at, created_at, created_by
       from users order by role = 'admin' desc, created_at`,
  );
  return <Users me={admin.email} initial={users} />;
}
