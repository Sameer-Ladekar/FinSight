"""
    uv run python -m finsight.eval

Runs every question in eval/questions.csv through the graph and prints a scorecard.

What we measure for each question:
  retrieved  - did search find a page that contains the expected number?
  correct    - does the answer contain the expected number?
  cited      - does the answer cite a page that really contains that number?
  refused    - did it refuse when it should (and NOT refuse when it shouldn't)?
  declined   - for advice / unknown company / future quarter / off-topic (expected = DECLINE):
               it must refuse, OR reply without any figures (a friendly "I can only help with..." is fine)

Questions whose expected number is CALCULATED by FinSight (growth %, a value converted to ₹ crore) have
no page in the CSV: that number isn't printed anywhere, so only "correct" and "refused" are checked.
The "check" column says how each expected number was verified against the filings.
"""

import csv
import statistics
import time
from pathlib import Path

import httpx    # the library our Groq code uses
import httpx2   # the library Gemini uses for internet calls
from google.genai import errors

from finsight.graph import REFUSAL, build_graph, find_numbers

QUESTIONS_FILE = Path(__file__).resolve().parents[2] / "eval" / "questions.csv"

# Gemini's free tier allows 15 requests per minute, so we wait a little
# between questions to stay under that limit.
PAUSE_SECONDS = 5

# If Gemini is overloaded, the graph gives up after its own 3 quick retries.
# The eval is patient: it waits a full minute and asks the same question again,
# up to 5 times. If it still fails, that question becomes an "error" row and we move on.
BUSY_WAIT_SECONDS = 60
BUSY_TRIES = 5


def is_gemini_busy(error):
    # 503 = "overloaded / high demand", 500 = server hiccup, 429 = "too many requests".
    # A network problem (Gemini didn't answer in time, or the connection dropped) counts as busy too.
    if isinstance(error, httpx2.TransportError):
        return True
    # Groq (the backup AI) can be busy at the same moment: its "429 Too Many Requests" counts as busy too.
    if isinstance(error, httpx.HTTPStatusError) and error.response.status_code in (429, 500, 503):
        return True
    return isinstance(error, errors.APIError) and error.code in (429, 500, 503)


def run_question(graph, question):
    """Run one question through the graph. Returns the result, or None if Gemini stayed busy."""
    for attempt in range(1, BUSY_TRIES + 1):
        try:
            return graph.invoke({"question": question, "tries": 0})
        except Exception as error:
            if not is_gemini_busy(error):
                raise                               # a real bug: stop and show it
            print(f"  Gemini busy (attempt {attempt}/{BUSY_TRIES}), waiting {BUSY_WAIT_SECONDS}s...")
            time.sleep(BUSY_WAIT_SECONDS)
    return None


def score(row, result):
    answer = result["answer"]
    refused = REFUSAL in answer

    # Questions FinSight must refuse: the only thing that matters is that it refused.
    if row["expected"] == "REFUSE":
        return {"refused_ok": refused}

    # Questions FinSight must not answer with figures: a refusal, or a reply with no numbers in it.
    # (find_numbers ignores quarter names like "Q4 FY27", so "I have no data for Q4 FY27" still counts.)
    if row["expected"] == "DECLINE":
        return {"declined": refused or not find_numbers(answer)}

    # A calculated number (growth %, converted value) isn't printed on any page: check only the answer.
    if not row["page"]:
        return {"correct": row["expected"] in answer, "refused_ok": not refused}

    # The same number is often printed on more than one page (e.g. a headline AND
    # a table), so any page that really contains the number counts.
    retrieved = False
    cited = False
    for ticker, quarter, page, text in result["pages"]:
        if ticker == row["company"] and row["expected"] in text:
            retrieved = True                        # search found a page with the answer
            # No brackets in the check, so a combined citation like
            # "[TCS Q2 FY27, page 1; TCS Q2 FY27, page 9]" also counts.
            if f"{ticker} {quarter}, page {page}" in answer:
                cited = True                        # and the answer cites that page

    return {
        "retrieved": retrieved,
        "correct": row["expected"] in answer,
        "cited": cited,
        "refused_ok": not refused,  # it should have answered, not refused
    }


def main():
    rows = list(csv.DictReader(open(QUESTIONS_FILE, encoding="utf-8")))
    graph = build_graph()
    results = []
    error_rows = []                                 # questions Gemini never answered
    models = {}                                     # model name -> how many answers it wrote

    for row in rows:
        time.sleep(PAUSE_SECONDS)
        start = time.perf_counter()
        result = run_question(graph, row["question"])
        seconds = time.perf_counter() - start

        if result is None:
            error_rows.append(row)
            print(f"{row['type']:<12} {row['company']:<8} {'ERROR: Gemini busy, skipped':<52} {seconds:4.1f}s  {row['question']}")
            continue

        checks = score(row, result)
        results.append((row, checks, seconds))

        # tries = how many times the graph had to write the answer (2 = the verifier sent it back once)
        tries = result.get("tries", "-")
        unverified = result.get("unverified_numbers") or []
        marks = "  ".join(f"{name}={'Y' if ok else 'N'}" for name, ok in checks.items())
        # Which AI wrote the answer: Gemini normally, Groq when Gemini was busy (None = refused without asking AI)
        model = result.get("model")
        models[model] = models.get(model, 0) + 1
        print(f"{row['type']:<12} {row['company']:<8} {marks:<52} {seconds:4.1f}s  tries={tries}  model={model}  {row['question']}")
        if unverified:
            print(f"{'':12} unverified numbers: {unverified}")
        if not all(checks.values()):
            print(f"{'':12} expected {row['expected']} (page {row['page'] or '-'}), got: {result['answer'][:120]}")

    # --- Scorecard ---------------------------------------------------------
    print("\nSCORECARD")
    for metric in ["retrieved", "correct", "cited", "refused_ok", "declined"]:
        scored = [checks[metric] for row, checks, s in results if metric in checks]
        print(f"  {metric:<11} {sum(scored):>2}/{len(scored)}")

    print("\nBy question type (all checks passed):")
    for qtype in sorted({row["type"] for row in rows}):
        group = [all(checks.values()) for row, checks, s in results if row["type"] == qtype]
        print(f"  {qtype:<12} {sum(group)}/{len(group)}")

    # Error rows count as failures in the total, so the score is always out of every question.
    total = sum(all(checks.values()) for row, checks, s in results)
    times = [s for row, checks, s in results]
    print(f"\nTOTAL: {total}/{len(rows)} fully correct   ({len(error_rows)} error rows: Gemini busy)")
    if times:
        print(f"Time per question: average {sum(times) / len(times):.1f}s   median (p50) {statistics.median(times):.1f}s")
    for row in error_rows:
        print(f"  error: {row['question']}")
    print("Answers written by:", ", ".join(f"{name}: {count}" for name, count in models.items()))


if __name__ == "__main__":
    main()
