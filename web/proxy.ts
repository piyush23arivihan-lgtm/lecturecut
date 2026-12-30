import { withAuth } from "next-auth/middleware";

// Next.js 16 "proxy" (formerly middleware). Every page and API route needs a signed-in user, except login, the auth
// endpoints themselves, the worker routes (WORKER_TOKEN) and the cron route (CRON_SECRET).
export default withAuth({ pages: { signIn: "/login" } });

export const config = {
  matcher: ["/((?!login|api/auth|api/worker|api/cron|_next/static|_next/image|favicon.ico).*)"],
};
