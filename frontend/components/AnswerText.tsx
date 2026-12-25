// Shows the answer text, turning every citation like [TCS Q2 FY27, page 1] into a small badge.

// A citation looks like "TCS Q2 FY27, page 1" or "HCLTECH Q2 FY27, pages 6 and 7".
const CITATION = /^[A-Z]+ Q\d FY\d+, pages? .+$/;

export default function AnswerText({ text }: { text: string }) {
  // Split the text at every [ ... ]. Because the pattern has ( ), split() KEEPS the bracket contents:
  //   "Revenue ₹73,188 crore [TCS Q2 FY27, page 1]." -> ["Revenue ₹73,188 crore ", "TCS Q2 FY27, page 1", "."]
  // so the odd positions (1, 3, 5...) are the insides of the brackets.
  const parts = text.split(/\[([^\]]+)\]/);

  return (
    <p className="leading-relaxed text-zinc-900">
      {parts.map((part, i) => {
        if (i % 2 === 0) return <span key={i}>{part}</span>; // plain text

        // One bracket can hold several sources: "TCS Q1 FY27, page 1; TCS Q2 FY27, page 1"
        const sources = part.split(";").map((s) => s.trim());
        if (!sources.every((s) => CITATION.test(s))) return <span key={i}>[{part}]</span>; // not a citation

        return sources.map((source, j) => (
          <span
            key={`${i}-${j}`}
            className="mx-0.5 inline-block rounded-md border border-sky-200 bg-sky-50 px-1.5 py-0.5 align-middle text-xs font-medium text-sky-800"
          >
            {source}
          </span>
        ));
      })}
    </p>
  );
}
