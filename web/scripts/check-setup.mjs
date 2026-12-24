// Verifies .env.local step by step without printing any secret.
// Usage (from web/):  node scripts/check-setup.mjs
import { readFileSync, existsSync } from "node:fs";
import { neon } from "@neondatabase/serverless";
import { S3Client, PutObjectCommand, HeadObjectCommand, DeleteObjectCommand } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";

const envFile = new URL("../.env.local", import.meta.url);
if (existsSync(envFile)) {
  for (const line of readFileSync(envFile, "utf8").split(/\r?\n/)) {
    const m = /^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/.exec(line);
    if (m && !process.env[m[1]]) process.env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
}
const E = process.env;
const ok = (s) => console.log("  OK    " + s);
const bad = (s) => console.log("  FAIL  " + s);
const todo = (s) => console.log("  TODO  " + s);
const set = (k) => !!(E[k] && !E[k].includes("<") && E[k].trim());

console.log("\n[1] Secrets");
set("NEXTAUTH_SECRET") && E.NEXTAUTH_SECRET.length >= 32 ? ok("NEXTAUTH_SECRET") : bad("NEXTAUTH_SECRET missing/short");
set("WORKER_TOKEN") && E.WORKER_TOKEN.length >= 32 ? ok("WORKER_TOKEN") : bad("WORKER_TOKEN missing/short");

console.log("\n[2] Bucket (R2 / S3)");
if (!["S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"].every(set)) {
  todo("fill S3_BUCKET, S3_ENDPOINT, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY");
} else {
  const s3 = new S3Client({
    region: E.S3_REGION || "auto",
    endpoint: E.S3_ENDPOINT || undefined,
    credentials: { accessKeyId: E.S3_ACCESS_KEY_ID, secretAccessKey: E.S3_SECRET_ACCESS_KEY },
  });
  const Key = "setup-check/ping.txt";
  try {
    await s3.send(new PutObjectCommand({ Bucket: E.S3_BUCKET, Key, Body: "ok" }));
    await s3.send(new HeadObjectCommand({ Bucket: E.S3_BUCKET, Key }));
    await s3.send(new DeleteObjectCommand({ Bucket: E.S3_BUCKET, Key }));
    ok(`write/read/delete in bucket "${E.S3_BUCKET}"`);
  } catch (e) {
    bad(`bucket access: ${e.name}: ${e.message}`);
  }
  // Test CORS the way a browser uses it: a presigned PUT with an Origin header.
  // (An object-only R2 token may not read the bucket's CORS config directly.)
  const origins = (E.CHECK_ORIGINS || "http://localhost:3000").split(",").map((s) => s.trim()).filter(Boolean);
  for (const origin of origins) {
    try {
      const url = await getSignedUrl(s3, new PutObjectCommand({ Bucket: E.S3_BUCKET, Key }), { expiresIn: 300 });
      const r = await fetch(url, { method: "PUT", body: "ok", headers: { Origin: origin } });
      const allow = r.headers.get("access-control-allow-origin");
      const expose = (r.headers.get("access-control-expose-headers") || "").toLowerCase();
      if (allow !== origin && allow !== "*") bad(`CORS: origin ${origin} not allowed (README step 1)`);
      else if (!expose.includes("etag")) bad(`CORS: ETag not exposed for ${origin} (README step 1)`);
      else ok(`CORS OK for ${origin}`);
    } catch (e) {
      bad(`CORS test for ${origin}: ${e.message}`);
    }
  }
  await s3.send(new DeleteObjectCommand({ Bucket: E.S3_BUCKET, Key })).catch(() => {});
}

console.log("\n[3] Database (Neon)");
if (!set("DATABASE_URL")) {
  todo("fill DATABASE_URL");
} else {
  try {
    const sql = neon(E.DATABASE_URL);
    const r = await sql.query("select to_regclass('public.lectures') as l, to_regclass('public.users') as u");
    if (!r[0].l || !r[0].u) {
      todo("connected; now run: npm run db:schema");
    } else {
      ok("connected, tables exist");
      const [{ n }] = await sql.query("select count(*)::int as n from users where active");
      n ? ok(`${n} active user(s) can sign in`) : todo("no users yet: npm run user -- add you@company.com Your Name");
    }
  } catch (e) {
    bad(`database: ${e.message}`);
  }
}

console.log("\n[4] Google login (optional)");
if (set("GOOGLE_CLIENT_ID") && set("GOOGLE_CLIENT_SECRET")) {
  ok("enabled");
  set("ALLOWED_EMAIL_DOMAINS") || set("ALLOWED_EMAILS") ? ok(`allowed: ${[E.ALLOWED_EMAIL_DOMAINS, E.ALLOWED_EMAILS].filter(Boolean).join(" | ")}`) : bad("set ALLOWED_EMAIL_DOMAINS or ALLOWED_EMAILS");
} else {
  console.log("  --    off (email + password only)");
}
console.log("");
