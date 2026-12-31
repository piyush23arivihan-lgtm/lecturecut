import type { NextAuthOptions } from "next-auth";
import type { Provider } from "next-auth/providers/index";
import { getServerSession } from "next-auth";
import CredentialsProvider from "next-auth/providers/credentials";
import GoogleProvider from "next-auth/providers/google";
import { q } from "@/lib/db";
import { DUMMY_HASH, verifyPassword } from "@/lib/password";

const MAX_FAILS = 5;
const LOCK_MINUTES = 15;

export const googleEnabled = () => !!(process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET);

/** Google sign-in (optional): only addresses in ALLOWED_EMAIL_DOMAINS / ALLOWED_EMAILS. */
function googleAllowed(email: string | null | undefined): boolean {
  if (!email) return false;
  const e = email.toLowerCase();
  const list = (v?: string) => (v || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  return list(process.env.ALLOWED_EMAILS).includes(e) || list(process.env.ALLOWED_EMAIL_DOMAINS).some((d) => e.endsWith("@" + d));
}

type UserRow = { email: string; name: string | null; password_hash: string; active: boolean; failed_attempts: number; locked: boolean };

const providers: Provider[] = [
  CredentialsProvider({
    name: "Email",
    credentials: { email: { label: "Email", type: "email" }, password: { label: "Password", type: "password" } },
    async authorize(creds) {
      const email = String(creds?.email || "").trim().toLowerCase().slice(0, 200);
      const password = String(creds?.password || "").slice(0, 200);
      if (!email || !password) return null;
      const [u] = await q<UserRow>(
        "select email, name, password_hash, active, failed_attempts, coalesce(locked_until > now(), false) as locked from users where email = $1",
        [email],
      );
      const good = await verifyPassword(password, u?.password_hash || DUMMY_HASH);
      if (!u || !u.active) return null;
      if (u.locked) throw new Error("locked");
      if (!good) {
        await q(
          `update users set failed_attempts = failed_attempts + 1,
                  locked_until = case when failed_attempts + 1 >= ${MAX_FAILS} then now() + interval '${LOCK_MINUTES} minutes' else locked_until end
            where email = $1`,
          [email],
        );
        return null;
      }
      await q("update users set failed_attempts = 0, locked_until = null, last_login_at = now() where email = $1", [email]);
      return { id: u.email, email: u.email, name: u.name || u.email.split("@")[0] };
    },
  }),
];
if (googleEnabled()) {
  providers.push(GoogleProvider({ clientId: process.env.GOOGLE_CLIENT_ID!, clientSecret: process.env.GOOGLE_CLIENT_SECRET! }));
}

export const authOptions: NextAuthOptions = {
  providers,
  session: { strategy: "jwt", maxAge: 7 * 24 * 3600 },
  pages: { signIn: "/login", error: "/login" },
  callbacks: {
    async signIn({ user, account, profile }) {
      if (account?.provider === "google") {
        const verified = (profile as { email_verified?: boolean } | undefined)?.email_verified !== false;
        return verified && googleAllowed(user.email);
      }
      return true; // credentials: authorize() already decided
    },
    async jwt({ token, account }) {
      if (account) token.provider = account.provider;
      return token;
    },
  },
};

/** The signed-in user's email, or null. Password users are re-checked against the
 *  users table, so disabling someone takes effect immediately, not when their session expires. */
export async function currentEmail(): Promise<string | null> {
  const s = await getServerSession(authOptions);
  const email = s?.user?.email?.toLowerCase();
  if (!email) return null;
  if (googleAllowed(email)) return email;
  const rows = await q("select 1 from users where email = $1 and active", [email]);
  return rows.length ? email : null;
}

export type Role = "user" | "admin";
export interface CurrentUser { email: string; name: string | null; role: Role }

/** The signed-in user with their role. Google sign-ins without a users row are plain users. */
export async function currentUser(): Promise<CurrentUser | null> {
  const email = await currentEmail();
  if (!email) return null;
  const [u] = await q<{ name: string | null; role: Role }>("select name, role from users where email = $1 and active", [email]);
  return { email, name: u?.name ?? null, role: u?.role === "admin" ? "admin" : "user" };
}

/** The signed-in admin, or null. Checked on every admin request, not cached in the session. */
export async function currentAdmin(): Promise<CurrentUser | null> {
  const u = await currentUser();
  return u?.role === "admin" ? u : null;
}

/** Bearer check for the GPU worker routes. */
export function workerAuthorised(req: Request): boolean {
  const token = process.env.WORKER_TOKEN;
  if (!token || token.length < 16) return false;
  const got = req.headers.get("authorization") || "";
  const expected = `Bearer ${token}`;
  if (got.length !== expected.length) return false;
  let diff = 0;
  for (let i = 0; i < got.length; i++) diff |= got.charCodeAt(i) ^ expected.charCodeAt(i);
  return diff === 0;
}
