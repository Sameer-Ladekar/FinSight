// Shows the answer text, turning every citation like [TCS Q2 FY27, page 1] into a small badge.
// If we have a link for that page, the badge is clickable and opens the filing at that page.

// A citation looks like "TCS Q2 FY27, page 1" or "HCLTECH Q2 FY27, pages 6 and 7".
const CITATION = /^([A-Z]+ Q\d FY\d+), pages? (.+)$/;

type Props = {
  text: string;
  links: Record<string, string>; // "TCS Q2 FY27|1" -> link to that page of the filing
};

export default function AnswerText({ text, links }: Props) {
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

        return sources.map((source, j) => {
          // "TCS Q2 FY27, pages 6 and 7" -> doc "TCS Q2 FY27", first page "6"
          const [, doc, pages] = source.match(CITATION)!;
          const firstPage = pages.match(/\d+/)?.[0];
          const url = links[`${doc}|${firstPage}`];
          const style =
            "mx-0.5 inline-block rounded-md border border-sky-200 bg-sky-50 px-1.5 py-0.5 align-middle text-xs font-medium text-sky-800";

          return url ? (
            // target="_blank" opens a new tab, so the answer stays on screen
            <a key={`${i}-${j}`} href={url} target="_blank" rel="noopener noreferrer" className={`${style} hover:bg-sky-100`}>
              {source}
            </a>
          ) : (
            <span key={`${i}-${j}`} className={style}>
              {source}
            </span>
          );
        });
      })}
    </p>
  );
}
