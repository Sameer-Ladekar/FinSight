"""
FinSight as an MCP server, so AI apps (Claude Desktop, Claude Code, Cursor...) can use it as a tool.

What is MCP? The "Model Context Protocol": one standard way for an AI app to discover and call tools.
Our server says "I have these 3 tools, here's what each one needs", and the AI app decides when to call them.

    list_filings     which filings FinSight has (no AI, no database: instant)
    search_filings   find the filing pages that best match a question (database search, no AI)
    ask_finsight     the full FinSight answer, with page citations (uses Gemini/Groq, takes 5-60 s)

"stdio" transport: the AI app starts this file as a program and talks to it through its
standard input/output (stdin/stdout). So NOTHING else may be printed to stdout, or the messages break.
Our older code prints a few progress lines, so we send those to stderr instead (see quiet_prints).

"streamable HTTP" transport (phase 2): the same 3 tools over the internet, at /mcp on our API
(api.py mounts http_app() below). Anyone could reach that address, so every request must carry
our secret key:  Authorization: Bearer <MCP_API_KEY>   (see RequireApiKey).

Run it:
    uv run python -m finsight.mcp_server                       (stdio: waits for an AI app to talk to it)
    npx @modelcontextprotocol/inspector uv run python -m finsight.mcp_server    (test it in a web page)
    uv run uvicorn finsight.api:app --port 8000                (HTTP: then use http://localhost:8000/mcp)
"""

import contextlib
import hmac
import json
import sys
from typing import TypedDict

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from finsight import ratelimit
from finsight.config import Settings
from finsight.graph import ALL_COMPANIES, ALL_QUARTERS, COMPANY_NAMES, REFUSAL, find_citations, retrieve
from finsight.ingest import FILES
from finsight.links import filing_url

server = MCPServer(
    name="finsight",
    instructions=(
        "FinSight answers questions about the quarterly results (Q1 and Q2 FY27) of five Indian IT companies: "
        "TCS, Infosys, Wipro, HCLTech and Tech Mahindra, using only their official filings, with page citations. "
        "Research only, never investment advice."
    ),
)

MAX_QUESTION_LENGTH = 500   # same limit as the website's API
MAX_RESULTS = 10            # search_filings never returns more pages than this
SNIPPET_LENGTH = 600        # characters of each page's text that search_filings shows


# ---------------------------------------------------------------------------
# Input checks: give the AI a clear message it can fix, instead of a crash.
# (ToolError = "a problem we expected": the AI app sees our message and can try again.)
# ---------------------------------------------------------------------------
def check_question(question):
    question = (question or "").strip()
    if len(question) < 3:
        raise ToolError("Please give a question of at least 3 characters.")
    if len(question) > MAX_QUESTION_LENGTH:
        raise ToolError(f"The question is too long (max {MAX_QUESTION_LENGTH} characters).")
    return question


def check_company(company):
    # Accepts a ticker ("INFY") or a name ("Infosys", "tech mahindra"). Returns the ticker.
    text = (company or "").strip()
    if text.upper() in ALL_COMPANIES:
        return text.upper()
    if text.lower() in COMPANY_NAMES:
        return COMPANY_NAMES[text.lower()]
    raise ToolError(f"Unknown company '{company}'. Use one of: {', '.join(ALL_COMPANIES)}.")


def check_quarter(quarter):
    # "Q2 FY27", "q2 fy27" and "Q2FY27" all mean the same quarter.
    text = " ".join((quarter or "").upper().replace("FY", " FY").split())
    if text in ALL_QUARTERS:
        return text
    raise ToolError(f"Unknown quarter '{quarter}'. Use one of: {', '.join(ALL_QUARTERS)}.")


@contextlib.contextmanager
def quiet_prints():
    # Inside this block, print() goes to stderr, so it can't break the stdio messages on stdout.
    with contextlib.redirect_stdout(sys.stderr):
        yield


# What each tool returns. Writing it down as a TypedDict lets MCP tell the AI app the exact shape
# of the result (an "output schema"), and the AI gets it as structured data, not just text.
class Filing(TypedDict):
    company: str
    quarter: str
    source: str            # the company's official page for this filing
    pdf: str | None        # a link to the PDF itself


class Page(TypedDict):
    citation: str
    text: str
    url: str | None        # opens the PDF at this page (the same link the website uses)


class Source(TypedDict):
    citation: str
    url: str | None        # opens the PDF at the cited page


class Answer(TypedDict):
    answer: str
    refused: bool          # True = FinSight couldn't verify an answer, so it said so instead
    sources: list[Source]
    model: str | None      # which AI wrote the sentences (Gemini, or Groq as backup)


def pdf_link(ticker, quarter, page):
    # The same link the website shows, but always a full address (an MCP answer is read outside our website).
    return filing_url(ticker, quarter, page, api_url=Settings().public_api_url.rstrip("/"))


# ---------------------------------------------------------------------------
# The 3 tools. @server.tool() registers a function as a tool: MCP reads its name, its
# docstring (shown to the AI as the description) and its parameters (with their types).
# ---------------------------------------------------------------------------
@server.tool()
def list_filings() -> list[Filing]:
    """List the official filings FinSight can answer from: company ticker, quarter, official source and PDF link."""
    return [
        {"company": ticker, "quarter": quarter, "source": url, "pdf": pdf_link(ticker, quarter, 1)}
        for file_name, ticker, quarter, url in FILES
    ]


@server.tool()
def search_filings(question: str, company: str, quarter: str = "Q2 FY27", limit: int = 4) -> list[Page]:
    """Find the filing pages that best match a question, for ONE company and ONE quarter.

    Returns each page's citation and the start of its text. No AI is used, so it's fast and free.
    company: TCS, INFY, WIPRO, HCLTECH or TECHM (names like "Infosys" also work).
    quarter: "Q1 FY27" or "Q2 FY27".
    limit: how many pages, 1 to 10.
    """
    question = check_question(question)
    ticker = check_company(company)
    quarter = check_quarter(quarter)
    if not 1 <= limit <= MAX_RESULTS:
        raise ToolError(f"limit must be between 1 and {MAX_RESULTS}.")

    # Reuse the website's search (keyword + meaning search, then rerank), for this one company and quarter.
    with quiet_prints():
        pages = retrieve({"question": question, "companies": [ticker], "quarters": [quarter]})["pages"]

    return [
        {
            "citation": f"[{t} {q}, page {page_number}]",
            "text": text[:SNIPPET_LENGTH],
            "url": pdf_link(t, q, page_number),
        }
        for t, q, page_number, text in pages[:limit]
    ]


@server.tool()
def ask_finsight(question: str) -> Answer:
    """Ask FinSight a question about these companies' quarterly results (Q1/Q2 FY27).

    Returns a short answer in which every number is checked against the cited filing page,
    or a refusal if FinSight can't verify it. Takes 5-60 seconds (it uses an AI model).
    Research only, not investment advice.
    """
    question = check_question(question)
    # MCP users count as one signed-in "user" (they share one API key): 30 per 10 min, plus the daily cap.
    wait = ratelimit.question_wait_time(email="mcp-api-key")
    if wait:
        raise ToolError(ratelimit.too_many_message(wait) + f" (Retry after {wait} seconds.)")

    with quiet_prints():
        result = get_graph().invoke({"question": question, "tries": 0})

    answer = result["answer"]
    citations = sorted(set(find_citations(answer)), key=lambda c: (c[0], c[1], c[2]))
    return {
        "answer": answer,
        "refused": REFUSAL in answer,
        "sources": [
            {"citation": f"[{t} {q}, page {p}]", "url": pdf_link(t, q, p)} for t, q, p in citations
        ],
        "model": result.get("model"),
    }


# The graph (all FinSight steps) is built once, the first time ask_finsight is used.
_graph = None


def get_graph():
    global _graph
    if _graph is None:
        from finsight.graph import build_graph
        _graph = build_graph()
    return _graph


# ---------------------------------------------------------------------------
# Phase 2: MCP over HTTP, protected by an API key
# ---------------------------------------------------------------------------
class RequireApiKey:
    """
    A "gatekeeper" in front of /mcp: it lets a request through only if it carries our key.

    It's plain ASGI (the way Python web servers pass requests around): `scope` describes the request,
    `receive`/`send` read the body and write the reply. Requests for other addresses pass straight through.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/mcp"):
            return await self.app(scope, receive, send)

        key = Settings().mcp_api_key
        if key is None:
            return await reply(send, 503, "MCP over HTTP is switched off (no MCP_API_KEY is set).")

        # The "Authorization" header, e.g. "Bearer abc123". Headers arrive as (name, value) bytes.
        headers = dict(scope["headers"])
        given = headers.get(b"authorization", b"").decode("latin-1")
        expected = f"Bearer {key.get_secret_value()}"
        # compare_digest takes the same time whether the first or the last letter is wrong,
        # so nobody can guess the key letter by letter by timing our answers.
        if not hmac.compare_digest(given.encode(), expected.encode()):
            return await reply(send, 401, "Missing or wrong API key. Send: Authorization: Bearer <your key>",
                               extra_headers=[(b"www-authenticate", b"Bearer")])
        # Also limit how often one internet address may call /mcp at all (searches use our database).
        headers_text = {name.decode("latin-1"): value.decode("latin-1") for name, value in scope["headers"]}
        ip = ratelimit.client_ip(headers_text, (scope.get("client") or [None])[0])
        wait = mcp_http_limiter.wait_time(ip)
        if wait:
            return await reply(send, 429, f"Too many requests. Please wait {wait} seconds.",
                               extra_headers=[(b"retry-after", str(wait).encode())])
        return await self.app(scope, receive, send)


# Max MCP-over-HTTP requests per minute from one internet address (tools/list, searches, questions...).
mcp_http_limiter = ratelimit.RateLimiter(60, 60)


async def reply(send, status, message, extra_headers=()):
    # Send a small JSON error reply, without passing the request on.
    body = json.dumps({"detail": message}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), *extra_headers]})
    await send({"type": "http.response.body", "body": body})


def http_app():
    """
    The MCP server as a web app that answers at /mcp, wrapped in the key check.

    stateless_http=True: every request stands on its own (no "session" kept in memory). Cloud Run may run
    2 copies of our API or restart it at any time, so remembering sessions in one copy wouldn't work.
    json_response=True: answer with plain JSON instead of a stream (simpler, and our tools reply once).
    host="0.0.0.0": we run on the internet, not only on this laptop (the API key does the protecting).
    """
    app = server.streamable_http_app(streamable_http_path="/mcp", stateless_http=True,
                                     json_response=True, host="0.0.0.0")
    return RequireApiKey(app)


if __name__ == "__main__":
    server.run("stdio")
