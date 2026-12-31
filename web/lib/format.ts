export function hms(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(r).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
}

// Kept in step with KIND_LABEL / KIND_COLOR in lecturecut/report.py.
const KIND_LABEL: Record<string, string> = {
  silence: "Long pause",
  sneeze: "Sneeze / sniff",
  cough: "Cough / throat-clear",
  drink: "Drinking / sipping",
  filler: "Filler word",
  profanity: "Inappropriate word",
  offscreen: "Off screen",
  retake: "Retake (said again)",
};
const KIND_COLOR: Record<string, string> = {
  silence: "#6b7fd7",
  sneeze: "#d77a6b",
  cough: "#d7a76b",
  drink: "#6bb0d7",
  filler: "#9a9aa8",
  profanity: "#c9545f",
  offscreen: "#7bb87b",
  retake: "#b07bd7",
};

export const kindLabel = (k: string) => KIND_LABEL[k] || k.replace(/_/g, " ");
export const kindColour = (k: string) => KIND_COLOR[k] || "#888";

/** "31 Dec 2026, 5:30 pm" in Indian time, the team's clock. */
export function when(iso: string | Date): string {
  return new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
}

/** Human status for a lecture, from its status and which step it is in. */
export function statusText(status: string, job?: string): string {
  if (status === "queued") return job === "render" ? "Waiting to render" : "Waiting";
  if (status === "running") return job === "render" ? "Rendering" : "Analysing";
  if (status === "review") return "Needs review";
  if (status === "done") return "Edited";
  if (status === "failed") return "Failed";
  if (status === "uploading") return "Uploading";
  return status;
}

/** What each content-check kind means for the expert. */
export const CLAIM_KINDS: Record<string, { label: string; ask: string }> = {
  number: { label: "Number", ask: "Is the figure and its unit right?" },
  count: { label: "Count", ask: "Is the count right?" },
  definition: { label: "Definition", ask: "Does it match the NCERT definition?" },
  absolute: { label: "Always / never", ask: "Is it really without exceptions?" },
  exception: { label: "Exception", ask: "Are the exceptions correct and complete?" },
  formula: { label: "Formula / ratio", ask: "Is the formula or ratio right?" },
  "exam-claim": { label: "Exam point", ask: "Is this exam advice accurate?" },
  "mix-up": { label: "Mixed-up terms", ask: "Was each term used the right way round?" },
};
export const claimKind = (k: string) => CLAIM_KINDS[k] || { label: k, ask: "Worth a check." };

/** Decisions hold both cuts (c001..) and content-check statements (f001..). */
export const claimId = (i: number) => `f${String(i + 1).padStart(3, "0")}`;
export const cutDecisionCount = (d: Record<string, string> | null | undefined) =>
  Object.keys(d || {}).filter((k) => k.startsWith("c")).length;
