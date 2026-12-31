import type { Metadata } from "next";
import { Inter, Noto_Sans_Devanagari } from "next/font/google";
import Link from "next/link";
import { currentUser } from "@/lib/auth";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-ui", display: "swap" });
// Transcripts are mostly Hindi in Devanagari: a matching face keeps them even and readable.
const deva = Noto_Sans_Devanagari({ subsets: ["devanagari"], weight: ["400", "500", "600"], variable: "--font-deva", display: "swap" });

export const metadata: Metadata = { title: "lecturecut", description: "First-pass edit for lecture recordings" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const user = await currentUser().catch(() => null);
  return (
    <html lang="en" className={`${inter.variable} ${deva.variable}`}>
      <body>
        <header className="top">
          <div className="top-in">
            <Link href="/" className="brand"><span className="logo">✂</span>lecturecut</Link>
            {user && (
              <nav>
                <Link href="/">Lectures</Link>
                {user.role === "admin" && <Link href="/admin/users">Team</Link>}
              </nav>
            )}
            <span className="grow" />
            {user && (
              <div className="row gap-s">
                <Link href="/new" className="btn">+ New lecture</Link>
                <details className="menu">
                  <summary aria-label="Account">
                    <span className="avatar">{(user.name || user.email)[0].toUpperCase()}</span>
                  </summary>
                  <div className="menu-pop">
                    <div className="menu-who">
                      <div className="strong">{user.name || user.email.split("@")[0]}</div>
                      <div className="small muted">{user.email}</div>
                      <div className="small muted">{user.role === "admin" ? "Admin" : "Member"}</div>
                    </div>
                    <Link href="/account">Change password</Link>
                    <a href="/api/auth/signout">Sign out</a>
                  </div>
                </details>
              </div>
            )}
          </div>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
