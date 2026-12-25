// Talking to the FinSight API as a logged-in user.
//
// The browser asks OUR Next.js server (/api/token) for a short pass, then sends it to the API in the
// "Authorization: Bearer <pass>" header. The pass lasts 5 minutes, so we keep it and get a new one
// shortly before it runs out.

import { API, type Chat } from "@/lib/types";

export type User = { name: string | null; email: string; image: string | null };
type Login = { user: User | null; token?: string; expiresAt?: number };

let saved: Login | null = null;

// Who is logged in (or null), plus a fresh pass. Asks the server again when the pass is almost expired.
export async function getLogin(): Promise<Login> {
  if (saved?.token && saved.expiresAt && saved.expiresAt - Date.now() > 30_000) return saved;
  try {
    const response = await fetch("/api/token", { cache: "no-store" });
    saved = await response.json();
  } catch {
    saved = { user: null }; // can't tell: behave as logged out
  }
  return saved!;
}

// The headers for an API call: the pass if logged in, nothing if not.
export async function authHeaders(): Promise<Record<string, string>> {
  const login = await getLogin();
  return login.token ? { Authorization: `Bearer ${login.token}` } : {};
}

// fetch() to our API with the pass attached. Throws if the API says no (e.g. 401).
async function apiFetch(path: string, options: RequestInit = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: { ...(options.headers ?? {}), ...(await authHeaders()) },
  });
  if (!response.ok) throw new Error(`API error ${response.status}`);
  return response.json();
}

// The logged-in user's chats from the database, in the same shape as the browser's saved chats.
export async function loadServerChats(): Promise<Chat[]> {
  const chats: { id: string; title: string; updatedAt: number; turns: Chat["turns"] }[] = await apiFetch("/chats");
  return chats.map((chat) => ({
    ...chat,
    // Saved answers are finished: no spinner, and every step is done.
    turns: chat.turns.map((turn) => ({ ...turn, steps: [], loading: false })),
  }));
}

export function deleteServerChat(id: string) {
  return apiFetch(`/chats/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function deleteAllServerChats(): Promise<{ deleted: number }> {
  return apiFetch("/chats", { method: "DELETE" });
}

export type Profile = { name: string | null; email: string; member_since: string; chats: number; questions: number };

export function getProfile(): Promise<Profile> {
  return apiFetch("/me");
}
