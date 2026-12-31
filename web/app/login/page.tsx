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
    <div className="auth">
      <div className="card">
        <h1>Sign in</h1>
        <p className="muted small">Use the email and password your admin gave you.</p>
        {error && <div className="notice bad small">{MESSAGES[error] || "Sign-in failed, try again."}</div>}
        <LoginForm callbackUrl={safeCallback} google={googleEnabled()} />
      </div>
      <p className="small muted" style={{ textAlign: "center" }}>No account? Ask an admin of your team to add you.</p>
    </div>
  );
}
