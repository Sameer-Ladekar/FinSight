"""
    uv run python -m finsight.graph "What was TCS revenue in Q2 FY27?"
"""

import operator
import re
import sys
import time
from typing import Annotated, TypedDict

import httpx
import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from langgraph.graph import END, START, StateGraph
from langsmith import traceable

from finsight.config import Settings
from finsight.db import connect
from finsight.embed import rerank, semantic_search

# LangSmith (tracing) reads LANGSMITH_* straight from the environment, and our Settings class
# doesn't put them there, so copy everything in .env into the environment first.
load_dotenv()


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

# Give up on a Gemini call after 20 seconds (the number is in milliseconds). A normal answer takes
# 1-10 s, so 20 s means it's stuck; then we ask Groq instead of keeping the user waiting.
GEMINI_TIMEOUT_MS = 20_000
GROQ_TIMEOUT_S = 60      # Groq is our last option, so give it more time

# Errors that mean "Gemini is busy or slow right now, try again later" (not a bug in our code):
#   ServerError    - Gemini said 503 "overloaded" or 500
#   TransportError - a network problem: no answer within GEMINI_TIMEOUT_MS, or the connection dropped
# (The Gemini library uses "httpx2" for its internet calls, so its network errors come from there.)
GEMINI_BUSY_ERRORS = (errors.ServerError, httpx2.TransportError)

# Search settings. We search each (company, quarter) pair separately; we call one pair a "slot",
# e.g. ("TCS", "Q1 FY27"). "Did TCS grow from Q1 to Q2?" has 2 slots.
CANDIDATES = 6           # how many pages each search (keyword, meaning) brings back
PAGES_PER_SLOT = 4       # how many pages per slot we finally send to Gemini
# Rerank only when the question needs 1–2 slots; big comparisons stay fast.
# Measured: +1.4 s per slot, MRR 0.85 -> 0.87.
RERANK_MAX_SLOTS = 2

# The quarters we have documents for, oldest first.
ALL_QUARTERS = ["Q1 FY27", "Q2 FY27"]
# "What is TCS revenue?" means the latest results.
LATEST_QUARTER = "Q2 FY27"

# Words that point to one quarter. (FY27's Q1 ended 30 June 2026, Q2 ended 30 September 2026.)
QUARTER_WORDS = {
    "Q1 FY27": ["q1", "first quarter", "june quarter", "quarter ended june", "june 30", "30 june"],
    "Q2 FY27": ["q2", "second quarter", "september quarter", "quarter ended september", "september 30", "30 september"],
}
# Words that mean "compare quarters", so we need both.
GROWTH_WORDS = ["grow", "growth", "qoq", "quarter-on-quarter", "last quarter", "previous quarter"]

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
    quarters: list
    pages: list
    answer: str
    tries: int
    unverified_numbers: list
    model: str                                    # which AI model wrote the answer (Gemini, or Groq as backup)
    # Used only by the multi-agent path (see agents.py):
    metric: str                                   # what to look up, e.g. "revenue"
    tasks: list                                   # one task per (company, quarter)
    findings: Annotated[list, operator.add]       # researchers ADD their results to this list
    facts: list                                   # the final result per task, after the critic
    retry_tasks: list                             # tasks the critic sends back for one more try
    computed_numbers: list                        # numbers our code calculated (growth %, etc.)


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
    return {"companies": companies, "quarters": find_quarter(state["question"])}


def find_quarter(question):
    # Which quarter(s) is the question about?
    #   "TCS revenue in Q1 FY27"            -> ["Q1 FY27"]
    #   "Did TCS revenue grow from Q1 to Q2?" -> ["Q1 FY27", "Q2 FY27"]   (a comparison needs both)
    #   "What is TCS revenue?"              -> ["Q2 FY27"], the latest, because no quarter is named
    question = question.lower()
    if any(word in question for word in GROWTH_WORDS):
        return ALL_QUARTERS

    quarters = []
    for quarter, words in QUARTER_WORDS.items():
        # \b = word edge, so "q1" matches "Q1 FY27" but not "aq12"
        if any(re.search(r"\b" + re.escape(word) + r"\b", question) for word in words):
            quarters.append(quarter)
    return quarters or [LATEST_QUARTER]


@traceable(run_type="retriever", name="keyword_search")   # shows up in LangSmith with its inputs and results
def keyword_search(conn, question, ticker, quarter, limit=3):
    # Keyword search: the pages of ONE company in ONE quarter that match the most words.
    # "What was TCS revenue?" -> "what | was | tcs | revenue"   (| means OR)
    # Returns a list of (ticker, quarter, page_number), best first.
    words = re.findall(r"\w+", question.lower())
    query = " | ".join(words)

    keyword_sql = """
        SELECT companies.ticker, documents.quarter, pages.page_number
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE to_tsvector('english', pages.text) @@ to_tsquery('english', %s)
          AND companies.ticker = %s
          AND documents.quarter = %s
        ORDER BY ts_rank(to_tsvector('english', pages.text), to_tsquery('english', %s)) DESC
        LIMIT %s
    """
    return conn.execute(keyword_sql, (query, ticker, quarter, query, limit)).fetchall()


def retrieve(state):
    # Once we know which pages we want, load their text (the quarter is needed for the citation label).
    page_sql = """
        SELECT companies.ticker, documents.quarter, pages.page_number, pages.text
        FROM pages
        JOIN documents ON documents.id = pages.document_id
        JOIN companies ON companies.id = documents.company_id
        WHERE companies.ticker = %s AND documents.quarter = %s AND pages.page_number = %s
    """

    # Search each slot (company + quarter) separately, so every company and quarter in a
    # comparison gets a fair chance. For each slot, search two ways ("hybrid search") and merge:
    #   keyword search -> good at exact words ("EBITDA", "35,620")
    #   meaning search -> good at different words with the same meaning ("sales" = "revenue")
    # If there are only 1-2 slots, we also rerank: collect more pages (6 per search),
    # and let the reranker read the question + each page together and keep the best 4.
    slots = [(ticker, quarter) for ticker in state["companies"] for quarter in state["quarters"]]
    use_rerank = len(slots) <= RERANK_MAX_SLOTS
    per_search = CANDIDATES if use_rerank else 3

    pages = []
    with connect() as conn:
        for ticker, quarter in slots:
            keyword_pages = keyword_search(conn, state["question"], ticker, quarter, per_search)
            meaning_pages = [(t, q, page) for t, q, page, text, distance
                             in semantic_search(state["question"], [ticker], per_search, quarter)]

            if not use_rerank:
                # Fast way: just the first 4 pages of the merged list.
                for t, q, page in merge_results(keyword_pages, meaning_pages, limit=PAGES_PER_SLOT):
                    pages.append(conn.execute(page_sql, (t, q, page)).fetchone())
                continue

            # Load each candidate page: (ticker, quarter, page_number, text), then keep the best 4.
            candidates = merge_results(keyword_pages, meaning_pages, limit=2 * CANDIDATES)
            rows = [conn.execute(page_sql, (t, q, page)).fetchone() for t, q, page in candidates]
            pages.extend(rerank(state["question"], rows, keep=PAGES_PER_SLOT))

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

    answer, model = ask_llm(prompt)
    return {"answer": answer, "tries": state["tries"] + 1, "model": model}


@traceable(run_type="llm", name="llm")   # LangSmith shows the full prompt, the answer and the time taken
def ask_llm(prompt, json_output=False):
    """
    Ask an AI model and return (answer_text, name_of_the_model_that_answered).

    Normally Gemini answers. Gemini is sometimes overloaded (503) or too slow (no answer in 20 s):
      - with a Groq key:    ask Groq straight away (no waiting, no second try)
      - without a Groq key: try Gemini up to 3 times, 20 seconds apart (the old way)

    json_output=True asks for a JSON-only reply (used by the multi-agent path in agents.py).
    """
    settings = Settings()
    has_groq = settings.groq_api_key is not None

    tries, wait = (1, 0) if has_groq else (3, 20)
    for attempt in range(tries):
        try:
            return ask_gemini_once(prompt, json_output, settings), settings.llm_model
        except GEMINI_BUSY_ERRORS:
            if attempt == tries - 1:
                if not has_groq:
                    raise
                break                        # Gemini is still busy: go to Groq below
            print(f"  Gemini is busy, trying again in {wait} seconds...")
            time.sleep(wait)

    print(f"  Gemini is busy or slow, asking Groq ({settings.groq_model}) instead...")
    return ask_groq_once(prompt, json_output, settings), settings.groq_model


def ask_gemini(prompt, json_output=False):
    # The same as ask_llm, but returns only the text (for code that doesn't care which model answered).
    return ask_llm(prompt, json_output)[0]


def ask_gemini_once(prompt, json_output, settings):
    client = genai.Client(
        api_key=settings.google_api_key.get_secret_value(),
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )
    config = types.GenerateContentConfig(response_mime_type="application/json") if json_output else None
    response = client.models.generate_content(model=settings.llm_model, contents=prompt, config=config)
    return response.text.strip()


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def ask_groq_once(prompt, json_output, settings):
    # Groq speaks the same "language" (API) as OpenAI: we send a list of messages, it sends back a "choice".
    body = {
        "model": settings.groq_model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,          # 0 = no creativity: the same question gets the same answer
    }
    if json_output:
        body["response_format"] = {"type": "json_object"}   # JSON-only reply, like Gemini's json mode
    response = httpx.post(
        GROQ_URL,
        json=body,
        headers={"Authorization": "Bearer " + settings.groq_api_key.get_secret_value()},
        timeout=GROQ_TIMEOUT_S,
    )
    response.raise_for_status()         # stop with an error on 4xx/5xx (e.g. a wrong key or model name)
    return response.json()["choices"][0]["message"]["content"].strip()


def find_citations(answer):
    # Pull the sources out of the answer: (ticker, quarter, page).
    # "[TCS Q2 FY27, page 1]"                      -> [("TCS", "Q2 FY27", 1)]
    # "[TCS Q1 FY27, page 1; TCS Q2 FY27, page 9]" -> [("TCS", "Q1 FY27", 1), ("TCS", "Q2 FY27", 9)]
    # "[HCLTECH Q2 FY27, pages 6 and 7]"           -> [("HCLTECH", "Q2 FY27", 6), ("HCLTECH", "Q2 FY27", 7)]
    citations = []
    for bracket in re.findall(r"\[([^\]]*)\]", answer):          # the text inside each [ ... ]
        for part in bracket.split(";"):                          # several sources in one bracket
            match = re.search(r"([A-Z]+)\s+(Q\d)\s+(FY\d+),\s*pages?\s+(.+)", part.strip())
            if match:
                ticker = match.group(1)
                quarter = match.group(2) + " " + match.group(3)  # "Q1" + " " + "FY27"
                for page in re.findall(r"\d+", match.group(4)):  # "6 and 7" -> 6, 7
                    citations.append((ticker, quarter, int(page)))
    return citations


def find_numbers(answer):
    # Pull the numbers out of the answer, e.g. "₹35,620 crore ... 24.5%" -> ["35,620", "24.5"]
    # First remove the parts that contain numbers we DON'T want to check:
    text = re.sub(r"\[[^\]]*\]", " ", answer)          # the citations, e.g. [TCS Q2 FY27, page 1]
    text = re.sub(r"\b(Q[1-4]|FY\d{2,4})\b", " ", text)  # quarter names like Q2 and FY27
    # A number = digits, maybe with commas inside (35,620 or 1,58,020), maybe with decimals (24.5)
    return re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", text)


def is_number_on_page(number, page_text):
    """
    Return True if the number appears in the page text, otherwise False.

    Remove the commas from BOTH the number and the page text first, because the same
    number can be written in different ways: "35,620" in the answer, "35620" on the page.

    Examples:
        is_number_on_page("35,620", "Revenue ₹35,620Cr")  -> True
        is_number_on_page("35620", "Revenue ₹35,620Cr")   -> True
        is_number_on_page("99,999", "Revenue ₹35,620Cr")  -> False
    """
    clean_number = number.replace(",", "")
    clean_page = page_text.replace(",", "")
    return clean_number in clean_page


def verify(state):
    # Check every number in the answer against the pages it cites.
    # A number counts as verified if it appears on at least one of the cited pages.
    answer = state["answer"]
    if REFUSAL in answer:
        return {"unverified_numbers": []}

    # The text of every page the answer cites.
    cited = find_citations(answer)
    cited_texts = [text for ticker, quarter, page_number, text in state["pages"] if (ticker, quarter, page_number) in cited]

    # Numbers our own code calculated (e.g. "1.3" for growth in the multi-agent path) are not
    # printed on any page, so they are trusted without a page check.
    computed = state.get("computed_numbers") or []

    unverified = []
    for number in find_numbers(answer):
        if number in computed:
            continue
        found = False
        for text in cited_texts:
            if is_number_on_page(number, text):
                found = True
        if not found:
            unverified.append(number)

    return {"unverified_numbers": unverified}


def is_answer_ok(state):
    answer = state["answer"]
    if REFUSAL in answer:
        return "yes"
    # OK only if it cites a page AND every number in it was found on a cited page.
    if ", page " in answer and not state["unverified_numbers"]:
        return "yes"
    if state["tries"] < MAX_TRIES:
        return "try again"
    return "no"


def refuse(state):
    # An answer without a page number, or with a number we couldn't find on its page,
    # can't be trusted, so we don't show it.
    return {"answer": REFUSAL}


def build_graph():
    # agents.py uses helpers from this file, so we import it here (inside the function),
    # after this file has finished loading. Importing it at the top would be a circle.
    from finsight.agents import (
        critic,
        next_after_critic,
        planner,
        researcher,
        route_question,
        send_researchers,
        small_talk,
        writer,
    )

    graph = StateGraph(State)

    graph.add_node("find_company", find_company)

    # Single-agent path (simple questions): retrieve -> generate -> verify
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_node("verify", verify)

    # Multi-agent path (comparisons and growth): planner -> researchers -> critic -> writer -> verify
    graph.add_node("planner", planner)
    graph.add_node("researcher", researcher)
    graph.add_node("critic", critic)
    graph.add_node("writer", writer)
    graph.add_node("verify_writer", verify)   # the same number check, for the writer's answer

    graph.add_node("refuse", refuse)
    graph.add_node("small_talk", small_talk)   # greetings and off-topic questions: a fixed friendly answer

    graph.add_edge(START, "find_company")
    # The router: plain code decides which path the question takes.
    graph.add_conditional_edges(
        "find_company",
        route_question,
        {"single": "retrieve", "multi": "planner", "small_talk": "small_talk"},
    )
    graph.add_edge("small_talk", END)

    # Single-agent path
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", "verify")      # check the numbers before deciding
    graph.add_conditional_edges(
        "verify",
        is_answer_ok,
        {"yes": END, "try again": "generate", "no": "refuse"},
    )

    # Multi-agent path. send_researchers starts one researcher per task, all at the same time.
    graph.add_conditional_edges("planner", send_researchers, ["researcher"])
    graph.add_edge("researcher", "critic")   # the critic waits until every researcher is done
    # The critic either sends some researchers back for one more try, or moves on to the writer.
    graph.add_conditional_edges("critic", next_after_critic, ["researcher", "writer"])
    graph.add_edge("writer", "verify_writer")
    graph.add_conditional_edges(
        "verify_writer",
        is_answer_ok,
        {"yes": END, "try again": "writer", "no": "refuse"},
    )

    graph.add_edge("refuse", END)

    return graph.compile()


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What was TCS revenue in Q2 FY27?"

    result = build_graph().invoke({"question": question, "tries": 0})

    print("Question:", question)
    print("Companies:", result["companies"])
    print("Pages:", [f"{ticker} {quarter} p{page_number}" for ticker, quarter, page_number, text in result["pages"]])
    print("Tries:", result["tries"])
    print("Model:", result.get("model"))
    print("Unverified numbers:", result["unverified_numbers"])
    print("Answer:", result["answer"])
