"""
    uv run python eval/retrieval_eval.py

Measures ONLY the search part of FinSight (no Gemini, so it's free and fast).
For each eval question we know which company and page hold the answer, so we can check
whether each search method puts that page near the top.

Two scores:
  hit@3 - is a correct page in the top 3 results? (1 = yes, 0 = no), averaged over questions
  MRR   - "mean reciprocal rank": 1 if the correct page is 1st, 1/2 if 2nd, 1/3 if 3rd ...
          0 if it's missing. Higher = the right page comes earlier.
"""

import csv
import os
from pathlib import Path

# Don't send these test searches to LangSmith (tracing is for real questions).
os.environ["LANGSMITH_TRACING"] = "false"

from finsight.db import connect
from finsight.embed import rerank, semantic_search
from finsight.graph import keyword_search, merge_results

QUESTIONS_FILE = Path(__file__).resolve().parent / "questions.csv"
CANDIDATES = 6          # how many pages to collect before the reranker picks the best 3
SKIP_TYPES = {"refuse", "advice"}   # these have no "correct page"


def page_numbers(pages):
    # [("TCS", 1), ("TCS", 9), ("TCS", 1)] -> [1, 9]   (in order, no repeats)
    result = []
    for ticker, page_number, *rest in pages:
        if page_number not in result:
            result.append(page_number)
    return result


def relevant_pages(conn, ticker, expected):
    # The same number is often printed on more than one page, so every page of that
    # company containing the expected number counts as correct (same rule as eval.py).
    sql = """
        SELECT pages.page_number
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = %s AND position(%s in pages.text) > 0
    """
    return {row[0] for row in conn.execute(sql, (ticker, expected)).fetchall()}


def hit_and_rr(ranked, relevant):
    # hit@3 and reciprocal rank for one question
    hit = any(page in relevant for page in ranked[:3])
    for position, page in enumerate(ranked, start=1):
        if page in relevant:
            return hit, 1 / position
    return hit, 0.0


def load_page_texts(conn, ticker, numbers):
    # (ticker, page_number, text) for each page number, in the same order
    sql = """
        SELECT companies.ticker, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = %s AND pages.page_number = %s
    """
    return [conn.execute(sql, (ticker, n)).fetchone() for n in numbers]


def main():
    rows = [row for row in csv.DictReader(open(QUESTIONS_FILE, encoding="utf-8"))
            if row["type"] not in SKIP_TYPES and row["page"]]
    methods = ["keyword", "semantic", "hybrid", "hybrid+rerank"]
    scores = {name: [] for name in methods}
    rerank_ready = True

    with connect() as conn:
        for row in rows:
            question, ticker = row["question"], row["company"]
            relevant = relevant_pages(conn, ticker, row["expected"]) or {int(row["page"])}

            # (a) and (b): each search on its own, top 3 like the app uses
            keyword = keyword_search(conn, question, ticker)
            meaning = [(t, p) for t, p, text, d in semantic_search(question, [ticker], 3)]
            # (c) what the app does today: keyword first, then meaning, max 4 pages
            hybrid = merge_results(keyword, meaning)

            ranked = {
                "keyword": page_numbers(keyword),
                "semantic": page_numbers(meaning),
                "hybrid": page_numbers(hybrid),
            }

            # (d) collect more candidates, then let the reranker choose the best 3
            if rerank_ready:
                keyword6 = keyword_search(conn, question, ticker, CANDIDATES)
                meaning6 = [(t, p) for t, p, text, d in semantic_search(question, [ticker], CANDIDATES)]
                candidates = page_numbers(merge_results(keyword6, meaning6, limit=CANDIDATES))
                try:
                    best = rerank(question, load_page_texts(conn, ticker, candidates), keep=3)
                    ranked["hybrid+rerank"] = page_numbers(best)
                except NotImplementedError:
                    rerank_ready = False

            for name, pages in ranked.items():
                scores[name].append(hit_and_rr(pages, relevant))

    print(f"Retrieval eval: {len(rows)} questions (refuse/advice skipped), no Gemini\n")
    print(f"{'method':<15} {'hit@3':>6} {'MRR':>6}")
    for name in methods:
        if name == "hybrid+rerank" and not rerank_ready:
            print(f"{name:<15} pending Sameer's rerank")
            continue
        results = scores[name]
        hit3 = sum(hit for hit, rr in results) / len(results)
        mrr = sum(rr for hit, rr in results) / len(results)
        print(f"{name:<15} {hit3:>6.2f} {mrr:>6.2f}")


if __name__ == "__main__":
    main()
