"""
    uv run python eval/retrieval_eval.py

Measures ONLY the search part of FinSight (no Gemini, so it's free and fast).
For each eval question we know which company holds the answer and what the number is,
so we can check whether each search method puts a page with that number near the top.

Two scores:
  hit@3 - is a correct page in the top 3 results? (1 = yes, 0 = no), averaged over questions
  MRR   - "mean reciprocal rank": 1 if the correct page is 1st, 1/2 if 2nd, 1/3 if 3rd ...
          0 if it's missing. Higher = the right page comes earlier.

A "page" here is (quarter, page_number), because page 7 of Q1 and page 7 of Q2 are different pages.
"""

import csv
import os
from pathlib import Path

# Don't send these test searches to LangSmith (tracing is for real questions).
os.environ["LANGSMITH_TRACING"] = "false"

from finsight.db import connect
from finsight.embed import rerank, semantic_search
from finsight.graph import find_quarter, keyword_search, merge_results

QUESTIONS_FILE = Path(__file__).resolve().parent / "questions.csv"
CANDIDATES = 6          # how many pages to collect before the reranker picks the best 3
SKIP_TYPES = {"refuse", "advice"}   # these have no "correct page"


def page_keys(pages):
    # [("TCS", "Q2 FY27", 1), ("TCS", "Q2 FY27", 9), ...] -> [("Q2 FY27", 1), ("Q2 FY27", 9)]
    # (in order, no repeats; works for any tuple that starts with ticker, quarter, page_number)
    result = []
    for ticker, quarter, page_number, *rest in pages:
        if (quarter, page_number) not in result:
            result.append((quarter, page_number))
    return result


def relevant_pages(conn, ticker, expected):
    # The same number is often printed on more than one page (and in both quarters' reports,
    # as last quarter's comparison column), so every page of that company containing the
    # expected number counts as correct (same rule as eval.py).
    sql = """
        SELECT documents.quarter, pages.page_number
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = %s AND position(%s in pages.text) > 0
    """
    return {tuple(row) for row in conn.execute(sql, (ticker, expected)).fetchall()}


def hit_and_rr(ranked, relevant):
    # hit@3 and reciprocal rank for one question
    hit = any(page in relevant for page in ranked[:3])
    for position, page in enumerate(ranked, start=1):
        if page in relevant:
            return hit, 1 / position
    return hit, 0.0


def load_pages(conn, pages):
    # (ticker, quarter, page_number, text) for each (ticker, quarter, page_number), in the same order
    sql = """
        SELECT companies.ticker, documents.quarter, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = %s AND documents.quarter = %s AND pages.page_number = %s
    """
    return [conn.execute(sql, page).fetchone() for page in pages]


def main():
    rows = [row for row in csv.DictReader(open(QUESTIONS_FILE, encoding="utf-8"))
            if row["type"] not in SKIP_TYPES and row["page"]]
    methods = ["keyword", "semantic", "hybrid", "hybrid+rerank"]
    scores = {name: [] for name in methods}

    with connect() as conn:
        for row in rows:
            question, ticker = row["question"], row["company"]
            relevant = relevant_pages(conn, ticker, row["expected"])
            ranked = {name: [] for name in methods}

            # Same as the app: search each quarter the question is about, one after another.
            for quarter in find_quarter(question):
                # (a) and (b): each search on its own, top 3 like the app uses
                keyword = keyword_search(conn, question, ticker, quarter)
                meaning = [(t, q, p) for t, q, p, text, d in semantic_search(question, [ticker], 3, quarter)]
                # (c) keyword first, then meaning, max 4 pages
                hybrid = merge_results(keyword, meaning)

                # (d) collect more candidates, then let the reranker choose the best 3
                keyword6 = keyword_search(conn, question, ticker, quarter, CANDIDATES)
                meaning6 = [(t, q, p) for t, q, p, text, d in semantic_search(question, [ticker], CANDIDATES, quarter)]
                candidates = merge_results(keyword6, meaning6, limit=2 * CANDIDATES)
                best = rerank(question, load_pages(conn, candidates), keep=3)

                ranked["keyword"] += page_keys(keyword)
                ranked["semantic"] += page_keys(meaning)
                ranked["hybrid"] += page_keys(hybrid)
                ranked["hybrid+rerank"] += page_keys(best)

            for name in methods:
                scores[name].append(hit_and_rr(ranked[name], relevant))

    print(f"Retrieval eval: {len(rows)} questions (refuse/advice skipped), no Gemini\n")
    print(f"{'method':<15} {'hit@3':>6} {'MRR':>6}")
    for name in methods:
        results = scores[name]
        hit3 = sum(hit for hit, rr in results) / len(results)
        mrr = sum(rr for hit, rr in results) / len(results)
        print(f"{name:<15} {hit3:>6.2f} {mrr:>6.2f}")


if __name__ == "__main__":
    main()
