"use client"; // this page reacts to typing and clicks, so it runs in the browser

import { useState } from "react";

import AnswerText from "@/components/AnswerText";
import Steps, { type Step } from "@/components/Steps";

// Where our FastAPI backend runs. Set in frontend/.env.local (NEXT_PUBLIC_ = allowed in the browser).
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const EXAMPLES = [
  "What was TCS revenue in Q2 FY27?",
  "Did TCS revenue grow from Q1 to Q2 FY27?",
  "Which company had the highest revenue in Q2 FY27?",
];

// The final "answer" event from /ask/stream (the same fields as /ask)
type Result = {
  question: string;
  companies: string[];
  answer: string;
  pages: string[];   // e.g. ["TCS Q2 FY27 p1", "TCS Q2 FY27 p9"]
  tries: number;
  model: string | null;
  seconds: number;
};

export default function Home() {
  const [question, setQuestion] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // Called once for every event the API sends. `data` is the parsed JSON; its shape depends on the event.
  function handleEvent(event: string, data: { node: string; message: string } & Result) {
    if (event === "step") {
      setSteps((old) => {
        // A step of a NEW kind means everything before it has finished.
        // (Several "researcher" steps run at the same time, so they stay open together.)
        const last = old[old.length - 1];
        const updated = last && last.node !== data.node ? old.map((s) => ({ ...s, done: true })) : old;
        return [...updated, { node: data.node, message: data.message, done: false }];
      });
    } else if (event === "answer") {
      setSteps((old) => old.map((s) => ({ ...s, done: true })));
      setResult(data);
    } else if (event === "error") {
      setError(data.message);
    }
  }

  async function ask(text: string) {
    const q = text.trim();
    if (!q || loading) return;

    // Start fresh for the new question
    setQuestion(q);
    setSteps([]);
    setResult(null);
    setError("");
    setLoading(true);

    try {
      // EventSource can only do GET, and our endpoint needs a POST with the question,
      // so we use fetch() and read the response bit by bit as it arrives.
      const response = await fetch(`${API}/ask/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });

      // 422 = FastAPI rejected the request, e.g. the question is too short (min 5) or too long (max 300)
      if (response.status === 422) {
        const body = await response.json();
        setError("Please check your question: " + (body.detail?.[0]?.msg ?? "it isn't valid."));
        return;
      }
      if (!response.ok || !response.body) {
        setError(`Something went wrong (error ${response.status}). Please try again.`);
        return;
      }

      // Read the stream. Each event is a block of lines ending with a blank line:
      //   event: step
      //   data: {"node": "retrieve", "message": "Searching the filings..."}
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // Cut off every COMPLETE block; keep any half-received block in the buffer for next time.
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";

        for (const block of blocks) {
          let event = "message";
          let data = "";
          for (const line of block.split("\n")) {
            if (line.startsWith("event:")) event = line.slice(6).trim();
            if (line.startsWith("data:")) data += line.slice(5).trim();
          }
          if (data) handleEvent(event, JSON.parse(data));
        }
      }
    } catch {
      setError(`Can't reach the FinSight API at ${API}. Is it running?`);
    } finally {
      setLoading(false);
    }
  }

  // Each page once, in order: "TCS Q2 FY27 p1" -> "TCS Q2 FY27, page 1"
  const sources = result ? [...new Set(result.pages)].map((p) => p.replace(/ p(\d+)$/, ", page $1")) : [];

  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-10 sm:py-16">
      {/* Title */}
      <h1 className="text-3xl font-semibold tracking-tight text-zinc-900">FinSight</h1>
      <p className="mt-2 text-sm text-zinc-600">
        Cited answers from official filings of TCS, Infosys, Wipro, HCLTech and Tech Mahindra. Research only,
        not investment advice.
      </p>

      {/* Question box. A <form> means pressing Enter also asks. */}
      <form
        className="mt-6 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault(); // stop the browser from reloading the page
          ask(question);
        }}
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about revenue, profit, margins..."
          className="min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-3 py-2 text-zinc-900 outline-none focus:border-zinc-500"
        />
        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-zinc-900 px-4 py-2 font-medium text-white hover:bg-zinc-700 disabled:opacity-50"
        >
          {loading ? "Asking..." : "Ask"}
        </button>
      </form>

      {/* Example questions: one click asks them */}
      <div className="mt-3 flex flex-wrap gap-2">
        {EXAMPLES.map((example) => (
          <button
            key={example}
            onClick={() => ask(example)}
            disabled={loading}
            className="rounded-full border border-zinc-200 bg-zinc-50 px-3 py-1 text-xs text-zinc-700 hover:bg-zinc-100 disabled:opacity-50"
          >
            {example}
          </button>
        ))}
      </div>

      {/* Progress steps */}
      {steps.length > 0 && (
        <div className="mt-8">
          <Steps steps={steps} />
        </div>
      )}

      {/* A friendly error message */}
      {error && (
        <div className="mt-6 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      {/* The answer */}
      {result && (
        <section className="mt-6 rounded-xl border border-zinc-200 bg-white p-5 shadow-sm">
          <AnswerText text={result.answer} />

          {sources.length > 0 && (
            <div className="mt-4">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Sources</h2>
              <ul className="mt-1 list-inside list-disc text-sm text-zinc-700">
                {sources.map((source) => (
                  <li key={source}>{source}</li>
                ))}
              </ul>
            </div>
          )}

          <p className="mt-4 text-xs text-zinc-500">
            Answered in {result.seconds.toFixed(1)} s{result.model ? ` by ${result.model}` : ""}
          </p>
        </section>
      )}
    </main>
  );
}
