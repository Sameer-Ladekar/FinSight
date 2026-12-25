// Types and small helpers shared by the page and its components.

import type { Step } from "@/components/Steps";

// Where our FastAPI backend runs, from the NEXT_PUBLIC_API_URL setting (NEXT_PUBLIC_ = allowed in the browser):
//   on this laptop: frontend/.env.local         on Vercel: Project Settings -> Environment Variables
// It's built into the page by `npm run build`, so after changing it on Vercel you must redeploy.
// A trailing "/" is removed, so "https://x.run.app/" and "https://x.run.app" both work.
export const API = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/+$/, "");

// A page the answer cites, with a link that opens the filing at that page
export type Citation = { ticker: string; quarter: string; page: number; url: string | null };

// One row of the comparison table (multi-agent questions only). value is null if it wasn't found.
export type Fact = {
  ticker: string;
  quarter: string;
  metric: string;
  value: string | null;
  original?: string | null; // the filing's own number if we converted it to ₹ crore, e.g. "₹247,527 million"
  page: number | null;
  url: string | null;
};

// The final "answer" event from /ask/stream (the same fields as /ask)
export type Result = {
  question: string;
  companies: string[];
  answer: string;
  pages: string[];        // every page that was searched, e.g. ["TCS Q2 FY27 p1", ...]
  tries: number;
  model: string | null;
  seconds: number;
  citations: Citation[];  // only the pages the answer cites
  facts: Fact[] | null;   // comparison questions only
};

// One question and its answer inside a chat
export type Turn = {
  id: string;
  question: string;
  steps: Step[];
  result: Result | null;
  error: string;
  loading: boolean;
};

// A whole conversation, as shown in the sidebar
export type Chat = {
  id: string;
  title: string;      // the first question, shortened
  updatedAt: number;  // when it last changed (milliseconds), so the newest chat is on top
  turns: Turn[];
};

// Links to our own copy of a filing start with "/" (e.g. "/filings/tcs.pdf#page=1"): they live on the API.
export function fullUrl(url: string) {
  return url.startsWith("/") ? API + url : url;
}

// A random id for a new chat or turn, e.g. "k3j9x2ab"
export function newId() {
  return Math.random().toString(36).slice(2, 10);
}
