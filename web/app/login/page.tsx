import { googleEnabled } from "@/lib/auth";
import { LoginForm } from "./sign-in";

const MESSAGES: Record<string, string> = {
  CredentialsSignin: "Wrong email or password.",
  locked: "Too many wrong attempts. Try again in 15 minutes.",
  AccessDenied: "This account is not allowed.",
  Configuration: "Server setup incomplete: NEXTAUTH_SECRET is missing on the server.",
  "DATABASE_URL is not set": "Server setup incomplete: DATABASE_URL is missing on the server.",
};

export default async function Login({ searchParams }: { searchParams: Promise<{ error?: string; callbackUrl?: string }> }) {
  const { error, callbackUrl } = await searchParams;
  const safeCallback = callbackUrl && callbackUrl.startsWith("/") && !callbackUrl.startsWith("//") ? callbackUrl : "/";
  return (
    <div className="card" style={{ maxWidth: 380, margin: "60px auto" }}>
      <h2 style={{ marginTop: 0 }}>Sign in</h2>
      {error && <p className="error">{MESSAGES[error] || "Sign-in failed, try again."}</p>}
      <LoginForm callbackUrl={safeCallback} google={googleEnabled()} />
      <p className="small muted">No account? Ask the admin to add you.</p>
    </div>
  );
}
