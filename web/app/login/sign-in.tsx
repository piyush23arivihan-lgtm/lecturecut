"use client";
import { signIn } from "next-auth/react";
import { useState } from "react";

export function LoginForm({ callbackUrl, google }: { callbackUrl: string; google: boolean }) {
  const [busy, setBusy] = useState(false);
  return (
    <>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const f = new FormData(e.currentTarget);
          // redirect: true -> on failure next-auth sends us back with ?error=...
          await signIn("credentials", { email: f.get("email"), password: f.get("password"), callbackUrl });
          setBusy(false);
        }}
        style={{ display: "flex", flexDirection: "column", gap: 10 }}
      >
        <label className="field">Email<input type="text" name="email" autoComplete="username" required /></label>
        <label className="field">Password<input type="password" name="password" autoComplete="current-password" required /></label>
        <button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      {google && (
        <>
          <p className="small muted" style={{ textAlign: "center" }}>or</p>
          <button className="secondary" style={{ width: "100%" }} onClick={() => signIn("google", { callbackUrl })}>
            Continue with Google
          </button>
        </>
      )}
    </>
  );
}
