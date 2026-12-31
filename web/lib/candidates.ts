import type { Candidate, Decision, Lecture } from "@/lib/db";
import { getJson } from "@/lib/s3";

type PlanJson = {
  candidates?: Candidate[];
  cuts?: { start: number; end: number }[];
  detections?: { start: number; end: number; kind: string; label: string; confidence: number; text: string; action: string }[];
};

/** The cut candidates a lecture's analysis proposed. Lectures analysed before
 *  the review step existed have no list in their plan: it is rebuilt the same
 *  way (each planned cut suggested, each review-only flag offered). */
export async function loadCandidates(l: Pick<Lecture, "outputs">): Promise<Candidate[]> {
  const key = l.outputs?.plan;
  if (!key) return [];
  const plan = await getJson<PlanJson>(key);
  if (!plan) return [];
  if (Array.isArray(plan.candidates)) return plan.candidates;

  const dets = (plan.detections || []).slice().sort((a, b) => a.start - b.start);
  const rows: Omit<Candidate, "id">[] = [];
  for (const c of plan.cuts || []) {
    const why = dets.filter((d) => d.action === "cut" && d.start < c.end && d.end > c.start);
    rows.push({
      start: c.start, end: c.end, suggested: true,
      kinds: [...new Set(why.map((d) => d.kind))].sort().concat(why.length ? [] : ["other"]),
      label: [...new Set(why.map((d) => d.label).filter(Boolean))].join(", ").slice(0, 200),
      confidence: Math.max(0, ...why.map((d) => d.confidence)),
      text: (why.find((d) => d.text)?.text || "").slice(0, 300),
    });
  }
  for (const d of dets) {
    if (d.action === "review") {
      rows.push({ start: d.start, end: d.end, suggested: false, kinds: [d.kind], label: d.label, confidence: d.confidence, text: d.text || "" });
    }
  }
  rows.sort((a, b) => a.start - b.start || a.end - b.end);
  return rows.map((r, i) => ({ ...r, id: `c${String(i + 1).padStart(3, "0")}` }));
}

/** Spans to cut: only candidates someone approved. */
export function approvedSpans(cands: Candidate[], decisions: Record<string, Decision>): [number, number][] {
  return cands
    .filter((c) => decisions[c.id] === "approve")
    .map((c) => [c.start, c.end] as [number, number])
    .sort((a, b) => a[0] - b[0]);
}
