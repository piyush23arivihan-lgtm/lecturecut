import { randomBytes } from "node:crypto";

export const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** 14 characters without look-alikes (0/O, 1/l/I); same alphabet as scripts/user.mjs. */
export function newPassword(): string {
  const abc = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  return Array.from(randomBytes(14), (b) => abc[b % abc.length]).join("");
}

export interface UserRow {
  email: string;
  name: string | null;
  role: "user" | "admin";
  active: boolean;
  locked: boolean;
  last_login_at: string | null;
  created_at: string;
  created_by: string | null;
}
