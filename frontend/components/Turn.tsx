// One question and its answer: the question bubble, the progress steps, then the answer card
// (with the comparison table and the sources).

import AnswerText from "@/components/AnswerText";
import Steps from "@/components/Steps";
import { fullUrl, type Turn as TurnType } from "@/lib/types";

export default function Turn({ turn }: { turn: TurnType }) {
  const result = turn.result;

  // For the citation badges: "TCS Q2 FY27|1" -> full link to page 1 of that filing
  const links: Record<string, string> = {};
  for (const c of result?.citations ?? []) {
    if (c.url) links[`${c.ticker} ${c.quarter}|${c.page}`] = fullUrl(c.url);
  }

  return (
    <div className="space-y-4">
      {/* The question, on the right like a chat message */}
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl bg-zinc-900 px-4 py-2 text-sm text-white">{turn.question}</p>
      </div>

      {/* Progress steps: shown while it works; folded away once the answer is there */}
      {turn.steps.length > 0 && !result && <Steps steps={turn.steps} />}

      {/* A friendly error message */}
      {turn.error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{turn.error}</div>
      )}

      {/* The answer */}
      {result && (
        <section className="rounded-xl border border-zinc-200 bg-white p-5 shadow-sm">
          <AnswerText text={result.answer} links={links} />

          {/* Comparison questions: the numbers each agent found, in a small table */}
          {/* (Only if at least one number was found: a table of nothing but "not found" doesn't help.) */}
          {result.facts && result.facts.some((fact) => fact.value) && (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-zinc-500">
                  <tr>
                    <th className="py-1.5 pr-3 font-semibold">Company</th>
                    <th className="py-1.5 pr-3 font-semibold">Quarter</th>
                    <th className="py-1.5 pr-3 font-semibold">Value</th>
                    <th className="py-1.5 font-semibold">Source</th>
                  </tr>
                </thead>
                <tbody>
                  {result.facts.map((fact) => (
                    <tr key={`${fact.ticker}-${fact.quarter}`} className="border-t border-zinc-100">
                      <td className="py-1.5 pr-3 font-medium text-zinc-900">{fact.ticker}</td>
                      <td className="py-1.5 pr-3 text-zinc-700">{fact.quarter}</td>
                      <td className="py-1.5 pr-3 text-zinc-900">
                        {fact.value ?? <span className="italic text-zinc-400">not found</span>}
                        {/* If we converted it to ₹ crore, show the filing's own number underneath, small and grey */}
                        {fact.original && (
                          <div className="text-xs text-zinc-400">reported as {fact.original}</div>
                        )}
                      </td>
                      <td className="py-1.5">
                        {fact.url ? (
                          <a href={fullUrl(fact.url)} target="_blank" rel="noopener noreferrer" className="text-sky-700 hover:underline">
                            page {fact.page}
                          </a>
                        ) : (
                          <span className="text-zinc-400">-</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Only the pages the answer cites, each opening the filing at that page */}
          {result.citations.length > 0 && (
            <div className="mt-4">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Sources</h2>
              <ul className="mt-1 list-inside list-disc text-sm text-zinc-700">
                {result.citations.map((c) => (
                  <li key={`${c.ticker}-${c.quarter}-${c.page}`}>
                    {c.url ? (
                      <a href={fullUrl(c.url)} target="_blank" rel="noopener noreferrer" className="text-sky-700 hover:underline">
                        {c.ticker} {c.quarter}, page {c.page} ↗
                      </a>
                    ) : (
                      `${c.ticker} ${c.quarter}, page ${c.page}`
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <p className="mt-4 text-xs text-zinc-500">
            Answered in {result.seconds.toFixed(1)} s{result.model ? ` by ${result.model}` : ""}
          </p>
        </section>
      )}
    </div>
  );
}
