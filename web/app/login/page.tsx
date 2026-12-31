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
      <section className="auth-art">
        <span className="ring a" /><span className="ring b" />
        <div className="sn-brand">
          <span className="icon-tile light">✂</span>
          <span><b>lecturecut</b><small>NEET · Biology, Chemistry, Physics</small></span>
        </div>
        <div>
          <h2>Raw lecture se clean edit, ek jagah.</h2>
          <ul>
            <li>Silence, khaasi, paani, retakes apne aap pakde jaate hain</li>
            <li>Har cut aap approve karte ho, tabhi lagta hai</li>
            <li>Transcript aur content check saath mein</li>
          </ul>
        </div>
        <p className="small">Account admin banata hai. Login nahi ho raha to admin se baat karo.</p>
      </section>
      <section className="auth-form">
        <h1>Sign in</h1>
        <p className="muted small">Use the email and password your admin gave you.</p>
        {error && <div className="notice bad small">{MESSAGES[error] || "Sign-in failed, try again."}</div>}
        <LoginForm callbackUrl={safeCallback} google={googleEnabled()} />
      </section>
    </div>
  );
}
