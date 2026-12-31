import type { Metadata } from "next";
import { Inter, Noto_Sans_Devanagari } from "next/font/google";
import { SideNav } from "@/components/nav";
import { currentUser } from "@/lib/auth";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-ui", display: "swap" });
// Transcripts are mostly Hindi in Devanagari: a matching face keeps them even and readable.
const deva = Noto_Sans_Devanagari({ subsets: ["devanagari"], weight: ["400", "500", "600"], variable: "--font-deva", display: "swap" });

export const metadata: Metadata = { title: "lecturecut", description: "First-pass edit for lecture recordings" };

const today = () =>
  new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const user = await currentUser().catch(() => null);
  return (
    <html lang="en" className={`${inter.variable} ${deva.variable}`}>
      <body>
        {user ? (
          <div className="shell">
            <SideNav name={user.name || ""} email={user.email} admin={user.role === "admin"} />
            <div className="main-col">
              <div className="topline small muted">{today()}</div>
              <main className="page-in">{children}</main>
            </div>
          </div>
        ) : (
          <main className="bare page-in">{children}</main>
        )}
      </body>
    </html>
  );
}
