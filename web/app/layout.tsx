import type { Metadata } from "next";
import Link from "next/link";
import { currentEmail } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = { title: "lecturecut", description: "Automatic first-pass edit for lecture recordings" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const email = await currentEmail().catch(() => null);
  return (
    <html lang="en">
      <body>
        <header className="top">
          <Link href="/" className="brand">lecturecut</Link>
          {email && (
            <div className="row small">
              <Link href="/new" className="btn">New lecture</Link>
              <Link href="/account" className="muted">{email}</Link>
              <a href="/api/auth/signout">Sign out</a>
            </div>
          )}
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
