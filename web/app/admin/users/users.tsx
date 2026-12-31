"use client";
import { useState } from "react";
import { when } from "@/lib/format";
import type { UserRow } from "@/lib/users";

type Notice = { ok: boolean; text: string; password?: string; email?: string };

async function call(body: Record<string, string>) {
  const r = await fetch("/api/admin/users", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || "Something went wrong.");
  return j as { password?: string };
}

export function Users({ me, initial }: { me: string; initial: UserRow[] }) {
  const [users, setUsers] = useState(initial);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState(false);

  const reload = async () => {
    const r = await fetch("/api/admin/users", { cache: "no-store" });
    if (r.ok) setUsers((await r.json()).users);
  };

  const act = async (key: string, body: Record<string, string>, done: string) => {
    setBusy(key);
    setNotice(null);
    try {
      const j = await call(body);
      setNotice({ ok: true, text: done, password: j.password, email: body.email });
      await reload();
      return true;
    } catch (e) {
      setNotice({ ok: false, text: e instanceof Error ? e.message : String(e) });
      return false;
    } finally {
      setBusy("");
    }
  };

  const admins = users.filter((u) => u.role === "admin" && u.active).length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Team</h1>
          <p className="muted">{users.length} accounts · {admins} admin{admins === 1 ? "" : "s"}</p>
        </div>
        <button onClick={() => setOpen(!open)}>{open ? "Close" : "Add person"}</button>
      </div>

      {notice && (
        <div className={`notice ${notice.ok ? "ok" : "bad"}`}>
          <div>{notice.text}</div>
          {notice.password && (
            <div className="secret">
              <span className="small muted">One-time password for {notice.email}. Share it privately; it is shown only once.</span>
              <div className="row">
                <code>{notice.password}</code>
                <button className="ghost small" onClick={() => navigator.clipboard?.writeText(notice.password!)}>Copy</button>
              </div>
            </div>
          )}
        </div>
      )}

      {open && (
        <form
          className="card form-grid"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const f = new FormData(form);
            const email = String(f.get("email") || "");
            const ok = await act("add", { action: "add", email, name: String(f.get("name") || ""), role: String(f.get("role")) },
              `Account created for ${email}.`);
            if (ok) { form.reset(); setOpen(false); }
          }}
        >
          <label className="field">Email<input type="email" name="email" required placeholder="name@company.com" /></label>
          <label className="field">Name<input type="text" name="name" placeholder="Optional" /></label>
          <label className="field">Role
            <select name="role" defaultValue="user">
              <option value="user">Member: uploads and reviews lectures</option>
              <option value="admin">Admin: also manages the team</option>
            </select>
          </label>
          <div className="form-actions"><button disabled={busy === "add"}>{busy === "add" ? "Creating…" : "Create account"}</button></div>
        </form>
      )}

      <div className="card flush">
        <table className="list">
          <thead><tr><th>Person</th><th>Role</th><th>Status</th><th>Last sign-in</th><th></th></tr></thead>
          <tbody>
            {users.map((u) => {
              const self = u.email === me;
              return (
                <tr key={u.email} className={u.active ? "" : "dim"}>
                  <td>
                    <div className="strong">{u.name || u.email.split("@")[0]}{self && <span className="muted small"> (you)</span>}</div>
                    <div className="small muted">{u.email}</div>
                  </td>
                  <td><span className={`tag ${u.role}`}>{u.role === "admin" ? "Admin" : "Member"}</span></td>
                  <td className="small">{!u.active ? "Disabled" : u.locked ? "Locked (wrong passwords)" : "Active"}</td>
                  <td className="small muted">{u.last_login_at ? when(u.last_login_at) : "Never"}</td>
                  <td className="actions">
                    {!self && (
                      <button className="ghost small" disabled={!!busy}
                        onClick={() => act(u.email + "r", { action: "role", email: u.email, role: u.role === "admin" ? "user" : "admin" },
                          u.role === "admin" ? `${u.email} is now a member.` : `${u.email} is now an admin.`)}>
                        {u.role === "admin" ? "Make member" : "Make admin"}
                      </button>
                    )}
                    <button className="ghost small" disabled={!!busy}
                      onClick={() => act(u.email + "p", { action: "reset", email: u.email }, `New password for ${u.email}.`)}>
                      Reset password
                    </button>
                    {!self && (
                      <button className={`ghost small ${u.active ? "danger" : ""}`} disabled={!!busy}
                        onClick={() => {
                          if (u.active && !confirm(`Disable ${u.email}? They are signed out at once.`)) return;
                          act(u.email + "a", { action: u.active ? "disable" : "enable", email: u.email },
                            u.active ? `${u.email} disabled.` : `${u.email} enabled.`);
                        }}>
                        {u.active ? "Disable" : "Enable"}
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
