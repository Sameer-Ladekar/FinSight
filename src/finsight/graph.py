"""
    uv run python -m finsight.graph "What was TCS revenue in Q2 FY27?"
"""

import re
import sys
from typing import TypedDict

from google import genai
from langgraph.graph import END, START, StateGraph

from finsight.config import Settings
from finsight.db import connect


RULES = """You are FinSight, a research assistant for Indian listed companies.
1. Answer ONLY from the document pages provided below. Do not use outside knowledge.
2. After every fact or number, cite its source exactly as it is labelled, for example [WIPRO Q2 FY27, page 3].
3. Copy numbers exactly as they appear, with their units (for example ₹ crore or %). Do not round them or calculate new numbers.
4. If the pages do not contain the answer, reply exactly: "I couldn't find that in the documents I have." Do not guess.
5. This is research only. Never give investment advice or say whether to buy, sell or hold any stock.
6. Keep answers short: 1 to 3 sentences."""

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


# What the graph carries from one step to the next.
class State(TypedDict):
    question: str
    company: str | None
    pages: list
    answer: str
    tries: int


def find_company(state):
    # Look for a company name in the question. None means "no company named".
    question = state["question"].lower()
    for name, ticker in COMPANY_NAMES.items():
        if name in question:
            return {"company": ticker}
    return {"company": None}


def retrieve(state):
    # "What was TCS revenue?" -> "what | was | tcs | revenue"   (| means OR)
    words = re.findall(r"\w+", state["question"].lower())
    query = " | ".join(words)

    # Find the 3 pages that match the most words.
    # If a company was named, only look at that company's pages.
    sql = """
        SELECT companies.ticker, documents.quarter, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE to_tsvector('english', pages.text) @@ to_tsquery('english', %s)
          AND (%s::text IS NULL OR companies.ticker = %s)
        ORDER BY ts_rank(to_tsvector('english', pages.text), to_tsquery('english', %s)) DESC
        LIMIT 3
    """
    company = state["company"]
    with connect() as conn:
        pages = conn.execute(sql, (query, company, company, query)).fetchall()

    return {"pages": pages}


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
    response = client.models.generate_content(model=settings.llm_model, contents=prompt)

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
    print("Company:", result["company"] or "(none named, searched all)")
    print("Pages:", [f"{ticker} p{page_number}" for ticker, quarter, page_number, text in result["pages"]])
    print("Tries:", result["tries"])
    print("Answer:", result["answer"])
