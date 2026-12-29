/** Subjects the upload form offers. Each id must have a matching
 *  subjects/<id>.yaml next to the Python pipeline; see subjects/README.md. */
export const SUBJECTS = [
  { id: "biology", name: "Biology" },
  { id: "chemistry", name: "Chemistry" },
  { id: "physics", name: "Physics" },
] as const;

export type SubjectId = (typeof SUBJECTS)[number]["id"];

export function isSubject(v: unknown): v is SubjectId {
  return SUBJECTS.some((s) => s.id === v);
}

export function subjectName(id: string | null | undefined): string {
  return SUBJECTS.find((s) => s.id === id)?.name ?? "–";
}
