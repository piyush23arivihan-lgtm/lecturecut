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
