"""
    uv run python -m finsight.graph "What was TCS revenue in Q2 FY27?"
"""

import re
import sys
import time
from typing import TypedDict

from google import genai
from google.genai import errors
from langgraph.graph import END, START, StateGraph

from finsight.config import Settings
from finsight.db import connect
from finsight.embed import semantic_search


RULES = """You are FinSight, a research assistant for Indian listed companies.
1. Answer ONLY from the document pages provided below. Do not use outside knowledge.
2. After every fact or number, cite its source exactly as it is labelled, for example [WIPRO Q2 FY27, page 3].
3. Copy numbers exactly as they appear, with their units (for example ₹ crore or %). Do not round them or calculate new numbers.
4. If the pages do not contain the answer, reply exactly: "I couldn't find that in the documents I have." Do not guess.
5. This is research only. Never give investment advice or say whether to buy, sell or hold any stock.
6. Keep answers short: 1 to 3 sentences.
7. When comparing companies, only name a winner if you found the number for EVERY company. If one is missing, say which one is missing instead of picking a winner."""

REFUSAL = "I couldn't find that in the documents I have."
MAX_TRIES = 2

# Words people might use for each company -> its ticker in our database.
COMPANY_NAMES = {
    "tcs": "TCS",
    "tata consultancy": "TCS",
    "infosys": "INFY",
    "infy": "INFY",
    "wipro": "WIPRO",
    "hcl": "HCLTECH",
    "hcltech": "HCLTECH",
    "tech mahindra": "TECHM",
    "techm": "TECHM",
}
ALL_COMPANIES = ["TCS", "INFY", "WIPRO", "HCLTECH", "TECHM"]


# What the graph carries from one step to the next.
class State(TypedDict):
    question: str
    companies: list
    pages: list
    answer: str
    tries: int


def find_company(state):
    # Collect EVERY company named in the question, e.g. "Infosys or Wipro" -> ["INFY", "WIPRO"].
    # If none is named ("Which company had the highest revenue?"), use all 5.
    question = state["question"].lower()
    companies = []
    for name, ticker in COMPANY_NAMES.items():
        if name in question and ticker not in companies:  # "hcl" and "hcltech" are the same company
            companies.append(ticker)
    if not companies:
        companies = ALL_COMPANIES
    return {"companies": companies}


def retrieve(state):
    # "What was TCS revenue?" -> "what | was | tcs | revenue"   (| means OR)
    words = re.findall(r"\w+", state["question"].lower())
    query = " | ".join(words)

    # Keyword search: the pages of ONE company that match the most words.
    keyword_sql = """
        SELECT companies.ticker, pages.page_number
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE to_tsvector('english', pages.text) @@ to_tsquery('english', %s)
          AND companies.ticker = %s
        ORDER BY ts_rank(to_tsvector('english', pages.text), to_tsquery('english', %s)) DESC
        LIMIT 3
    """
    # Once we know which pages we want, load their text (and quarter, for the citation label).
    page_sql = """
        SELECT companies.ticker, documents.quarter, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = %s AND pages.page_number = %s
    """

    # Search each company separately, so every company in a comparison gets a fair chance.
    # For each company we search two ways and merge the results ("hybrid search"):
    #   keyword search -> good at exact words ("EBITDA", "35,620")
    #   meaning search -> good at different words with the same meaning ("sales" = "revenue")
    # Both give a list of (ticker, page_number), best first.
    pages = []
    with connect() as conn:
        for ticker in state["companies"]:
            keyword_pages = conn.execute(keyword_sql, (query, ticker, query)).fetchall()
            meaning_pages = [(t, page) for t, page, text, distance in semantic_search(state["question"], [ticker], 3)]

            for page_ticker, page_number in merge_results(keyword_pages, meaning_pages):
                pages.append(conn.execute(page_sql, (page_ticker, page_number)).fetchone())

    return {"pages": pages}


def merge_results(keyword_pages, meaning_pages, limit=4):
    """
    Combine the two search results into one list: keyword pages first, then meaning pages,
    with no page twice, and at most `limit` pages.

    Example:
        keyword_pages = [("HCLTECH", 3), ("HCLTECH", 7)]
        meaning_pages = [("HCLTECH", 5), ("HCLTECH", 3)]
        merge_results(keyword_pages, meaning_pages)
        -> [("HCLTECH", 3), ("HCLTECH", 7), ("HCLTECH", 5)]
    """
    result = []

    for page in keyword_pages:
        if page not in result:
            result.append(page)

    for page in meaning_pages:
        if page not in result:
            result.append(page)

    return result[:limit]


def generate(state):
    # Rules + pages + question, all in one piece of text.
    # Each page is labelled with its company and quarter, e.g. [WIPRO Q2 FY27, page 3]
    prompt = RULES + "\n\n"
    for ticker, quarter, page_number, text in state["pages"]:
        prompt += f"[{ticker} {quarter}, page {page_number}]\n{text}\n\n"
    prompt += "Question: " + state["question"]

    # Send it to Gemini.
    settings = Settings()
    client = genai.Client(api_key=settings.google_api_key.get_secret_value())
    # Gemini is sometimes overloaded (error 503), so try up to 3 times, waiting a bit in between.
    for attempt in range(3):
        try:
            response = client.models.generate_content(model=settings.llm_model, contents=prompt)
            break
        except errors.ServerError:
            if attempt == 2:
                raise
            print("  Gemini is busy, trying again in 20 seconds...")
            time.sleep(20)

    return {"answer": response.text.strip(), "tries": state["tries"] + 1}


def is_answer_ok(state):
    answer = state["answer"]
    if REFUSAL in answer or ", page " in answer:
        return "yes"
    if state["tries"] < MAX_TRIES:
        return "try again"
    return "no"


def refuse(state):
    # An answer without a page number can't be checked, so we don't show it.
    return {"answer": REFUSAL}


def build_graph():
    graph = StateGraph(State)

    graph.add_node("find_company", find_company)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_node("refuse", refuse)

    graph.add_edge(START, "find_company")
    graph.add_edge("find_company", "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_conditional_edges(
        "generate",
        is_answer_ok,
        {"yes": END, "try again": "generate", "no": "refuse"},
    )
    graph.add_edge("refuse", END)

    return graph.compile()


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What was TCS revenue in Q2 FY27?"

    result = build_graph().invoke({"question": question, "tries": 0})

    print("Question:", question)
    print("Companies:", result["companies"])
    print("Pages:", [f"{ticker} p{page_number}" for ticker, quarter, page_number, text in result["pages"]])
    print("Tries:", result["tries"])
    print("Answer:", result["answer"])
