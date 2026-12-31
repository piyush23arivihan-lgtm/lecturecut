import type { Lecture } from "@/lib/db";
import { getJson, getText } from "@/lib/s3";

export type Line = [number, number, string];
export type Claim = { t: number; end?: number; kind: string; text: string; match?: [number, number] | null };

function srtTime(s: string): number {
  const m = /(\d+):(\d+):(\d+)[,.](\d+)/.exec(s);
  return m ? +m[1] * 3600 + +m[2] * 60 + +m[3] + +m[4] / 1000 : 0;
}

/** Timed transcript lines: the compact JSON when the analysis wrote one, else the SRT. */
export async function loadTranscript(l: Pick<Lecture, "outputs">): Promise<Line[]> {
  const out = l.outputs || {};
  if (out.transcript) {
    const rows = await getJson<Line[]>(out.transcript);
    if (Array.isArray(rows)) return rows.map(([a, b, t]) => [a, b, t.replace(/\uFFFD/g, "")] as Line);
  }
  if (!out.srt) return [];
  const text = (await getText(out.srt)) || "";
  const lines: Line[] = [];
  for (const block of text.replace(/\r/g, "").split(/\n\n+/)) {
    const rows = block.split("\n");
    const i = rows.findIndex((r) => r.includes("-->"));
    if (i < 0) continue;
    const [a, b] = rows[i].split("-->");
    const t = rows.slice(i + 1).join(" ").trim();
    if (t) lines.push([srtTime(a), srtTime(b), t.replace(/\uFFFD/g, "")]);
  }
  return lines;
}

/** Statements for the expert: the claims JSON (short sentences, matched words)
 *  when the analysis wrote one, else the "Statements to verify" of the sheet. */
export async function loadClaims(l: Pick<Lecture, "outputs">): Promise<Claim[]> {
  if (l.outputs?.claims) {
    const rows = await getJson<Claim[]>(l.outputs.claims);
    if (Array.isArray(rows)) return rows;
  }
  const key = l.outputs?.concepts;
  if (!key) return [];
  const md = (await getText(key)) || "";
  const claims: Claim[] = [];
  const claim = /^- \[ \] \*\*(\d+):(\d+):(\d+)\*\* · `([^`]+)` — (.*)$/;
  const mixup = /^- \[ \] \*\*(\d+):(\d+):(\d+)\*\* — (.*)$/;
  for (const row of md.split(/\r?\n/)) {
    const r = row.trim();
    const m = claim.exec(r);
    if (m) { claims.push({ t: +m[1] * 3600 + +m[2] * 60 + +m[3], kind: m[4], text: m[5].replace(/\uFFFD/g, "").trim() }); continue; }
    const x = mixup.exec(r);
    if (x) claims.push({ t: +x[1] * 3600 + +x[2] * 60 + +x[3], kind: "mix-up", text: x[4].replace(/\*/g, "").trim() });
  }
  return claims;
}
