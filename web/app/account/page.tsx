"use client";
import { useState } from "react";

export default function Account() {
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="card" style={{ maxWidth: 420 }}>
      <h2 style={{ marginTop: 0 }}>Change password</h2>
      <form
        style={{ display: "flex", flexDirection: "column", gap: 10 }}
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = new FormData(form);
          if (f.get("next") !== f.get("again")) return setMsg({ ok: false, text: "New passwords do not match." });
          setBusy(true);
          const r = await fetch("/api/account/password", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ current: f.get("current"), next: f.get("next") }),
          });
          const j = await r.json().catch(() => ({}));
          setBusy(false);
          if (r.ok) form.reset();
          setMsg(r.ok ? { ok: true, text: "Password changed." } : { ok: false, text: j.error || "Failed." });
        }}
      >
        <label className="field">Current password<input type="password" name="current" autoComplete="current-password" required /></label>
        <label className="field">New password (10+ characters)<input type="password" name="next" autoComplete="new-password" minLength={10} required /></label>
        <label className="field">New password again<input type="password" name="again" autoComplete="new-password" minLength={10} required /></label>
        <button disabled={busy}>Save</button>
      </form>
      {msg && <p className={msg.ok ? "" : "error"} style={msg.ok ? { color: "var(--ok)" } : undefined}>{msg.text}</p>}
    </div>
  );
}
