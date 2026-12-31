// Manage sign-in accounts (reads DATABASE_URL from env or .env.local).
//
//   node scripts/user.mjs add <email> [name...]   create; prints a one-time password
//   node scripts/user.mjs reset <email>           new password, unlocks the account
//   node scripts/user.mjs disable <email>         blocks sign-in at once
//   node scripts/user.mjs enable <email>
//   node scripts/user.mjs list
//   node scripts/user.mjs admin <email>           make an admin (manages the team in the app)
//   node scripts/user.mjs member <email>          back to a normal member
import { existsSync, readFileSync } from "node:fs";
import { randomBytes, scryptSync } from "node:crypto";
import { neon } from "@neondatabase/serverless";

const envFile = new URL("../.env.local", import.meta.url);
if (existsSync(envFile)) {
  for (const line of readFileSync(envFile, "utf8").split(/\r?\n/)) {
    const m = /^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/.exec(line);
    if (m && !process.env[m[1]]) process.env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
}
if (!process.env.DATABASE_URL || process.env.DATABASE_URL.includes("<")) {
  console.error("DATABASE_URL is not set (web/.env.local)");
  process.exit(1);
}
const sql = neon(process.env.DATABASE_URL);

// Must match lib/password.ts
function hash(pw) {
  const N = 16384, r = 8, p = 1;
  const salt = randomBytes(16);
  const key = scryptSync(pw, salt, 64, { N, r, p, maxmem: 64 * 1024 * 1024 });
  return `scrypt$${N}$${r}$${p}$${salt.toString("base64")}$${key.toString("base64")}`;
}
function newPassword() {
  // 14 chars, no look-alikes (0/O, 1/l/I)
  const abc = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  return Array.from(randomBytes(14), (b) => abc[b % abc.length]).join("");
}

const [cmd, emailArg, ...rest] = process.argv.slice(2);
const email = (emailArg || "").trim().toLowerCase();
const needEmail = () => {
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    console.error("give a valid email");
    process.exit(1);
  }
};

switch (cmd) {
  case "add": {
    needEmail();
    const pw = newPassword();
    const r = await sql.query(
      "insert into users (email, name, password_hash) values ($1, $2, $3) on conflict (email) do nothing returning email",
      [email, rest.join(" ") || null, hash(pw)],
    );
    if (!r.length) { console.error(`${email} already exists - use: reset ${email}`); process.exit(1); }
    console.log(`added ${email}\npassword: ${pw}\n(share it privately; they can change it under "Account")`);
    break;
  }
  case "reset": {
    needEmail();
    const pw = newPassword();
    const r = await sql.query(
      "update users set password_hash = $2, failed_attempts = 0, locked_until = null, active = true where email = $1 returning email",
      [email, hash(pw)],
    );
    if (!r.length) { console.error(`no user ${email}`); process.exit(1); }
    console.log(`reset ${email}\npassword: ${pw}`);
    break;
  }
  case "disable":
  case "enable": {
    needEmail();
    const r = await sql.query("update users set active = $2 where email = $1 returning email", [email, cmd === "enable"]);
    console.log(r.length ? `${cmd}d ${email}` : `no user ${email}`);
    break;
  }
  case "admin":
  case "member": {
    needEmail();
    const r = await sql.query("update users set role = $2 where email = $1 returning email", [email, cmd === "admin" ? "admin" : "user"]);
    console.log(r.length ? `${email} is now ${cmd === "admin" ? "an admin" : "a member"}` : `no user ${email} - add them first`);
    break;
  }
  case "list": {
    const rows = await sql.query(
      "select email, name, role, active, locked_until > now() as locked, last_login_at from users order by created_at",
    );
    if (!rows.length) console.log("no users yet - add one: node scripts/user.mjs add you@company.com Your Name");
    for (const u of rows)
      console.log(`${u.active ? (u.locked ? "LOCKED " : "active ") : "off    "} ${u.email.padEnd(36)} ${(u.name || "").padEnd(20)} ${u.role === "admin" ? "admin " : "member"} last login: ${u.last_login_at ? new Date(u.last_login_at).toISOString().slice(0, 16) : "never"}`);
    break;
  }
  default:
    console.log("usage: node scripts/user.mjs add|reset|disable|enable|admin|member|list [email] [name]");
}
