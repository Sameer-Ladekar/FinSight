// The live progress list: "Finding the companies...", "Searching the filings...", ...
// Each step shows a spinner while it runs and a ✓ once it's done.

export type Step = {
  node: string;     // which step of the graph, e.g. "retrieve" (sent by the API)
  message: string;  // the friendly text to show
  done: boolean;    // finished yet?
};

export default function Steps({ steps }: { steps: Step[] }) {
  if (steps.length === 0) return null;

  return (
    <ul className="space-y-1.5 text-sm">
      {steps.map((step, i) => (
        <li key={i} className="flex items-center gap-2">
          {step.done ? (
            <span className="w-4 text-center text-emerald-600">✓</span>
          ) : (
            // A small spinning circle (Tailwind's animate-spin) while the step is running
            <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-zinc-300 border-t-zinc-700" />
          )}
          <span className={step.done ? "text-zinc-500" : "text-zinc-800"}>{step.message}</span>
        </li>
      ))}
    </ul>
  );
}
