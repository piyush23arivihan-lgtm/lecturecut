"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

type Item = [href: string, label: string, icon: React.ReactNode];

const I = {
  list: <svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10" /></svg>,
  plus: <svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>,
  team: <svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.2" /><path d="M3.5 19c.8-3.2 3-5 5.5-5s4.7 1.8 5.5 5" /><path d="M15.5 5.2a3 3 0 0 1 0 5.6M17.5 14.3c1.5.7 2.6 2.4 3 4.7" /></svg>,
  key: <svg viewBox="0 0 24 24"><circle cx="8" cy="15" r="4" /><path d="m11 12 8-8M16 7l2 2" /></svg>,
  out: <svg viewBox="0 0 24 24"><path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 16l-4-4 4-4M6 12h10" /></svg>,
};

/** Dark left rail: brand, the main pages, and the signed-in person at the bottom. */
export function SideNav({ name, email, admin }: { name: string; email: string; admin: boolean }) {
  const path = usePathname() || "/";
  const items: Item[] = [
    ["/", "Lectures", I.list],
    ["/new", "New lecture", I.plus],
    ...(admin ? [["/admin/users", "Team", I.team] as Item] : []),
  ];
  const on = (href: string) => (href === "/" ? path === "/" || path.startsWith("/lectures") : path.startsWith(href));
  return (
    <aside className="sidenav">
      <Link href="/" className="sn-brand">
        <span className="icon-tile">✂</span>
        <span>
          <b>lecturecut</b>
          <small>NEET lecture editing</small>
        </span>
      </Link>
      <nav>
        {items.map(([href, label, icon]) => (
          <Link key={href} href={href} className={on(href) ? "on" : ""}>{icon}{label}</Link>
        ))}
      </nav>
      <span className="grow" />
      <div className="sn-user">
        <span className="avatar">{(name || email)[0].toUpperCase()}</span>
        <span className="sn-who">
          <b>{name || email.split("@")[0]}</b>
          <small>{admin ? "Admin" : "Member"} · {email}</small>
        </span>
      </div>
      <nav className="sn-foot">
        <Link href="/account" className={path.startsWith("/account") ? "on" : ""}>{I.key}Change password</Link>
        <a href="/api/auth/signout">{I.out}Sign out</a>
      </nav>
    </aside>
  );
}
