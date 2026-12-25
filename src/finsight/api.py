"""
    uv run uvicorn finsight.api:app --reload --port 8000

Then open http://localhost:8000/docs to try it in the browser.
"""

import contextlib
import json
import queue
import threading
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from finsight.agents import format_value, route_question, same_unit, show_crore, to_crore
from finsight.config import Settings, parse_origins
from finsight.graph import REFUSAL, build_graph, find_citations
from finsight.ingest import FILES, RAW_DIR
from finsight.links import filing_url
from finsight import mcp_server, ratelimit, users

@contextlib.asynccontextmanager
async def lifespan(app):
    # Runs once when the API starts (before "yield") and once when it stops (after).
    # The MCP part needs its "session manager" running in the background while the API is up.
    async with mcp_server.server.session_manager.run():
        yield


app = FastAPI(title="FinSight", lifespan=lifespan)

# Let the Next.js website call this API from the browser. Which websites are allowed comes from
# the ALLOWED_ORIGINS setting: "a,b" -> ["a", "b"] (spaces and a trailing "/" are removed, since browsers send neither).
ALLOWED_ORIGINS = parse_origins(Settings().allowed_origins)   # see config.py
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Build the graph once when the server starts, not on every question.
graph = build_graph()


# ---------------------------------------------------------------------------
# Links to the filings
# ---------------------------------------------------------------------------
# filing_url (in links.py) gives the link that opens a filing at the cited page.


def extra_fields(state):
    # The parts of the response the website needs besides the answer itself.

    # Only the pages the answer really CITES (not every page we searched), each once, in order.
    citations = []
    if REFUSAL not in state.get("answer", ""):
        for ticker, quarter, page in dict.fromkeys(find_citations(state["answer"])):
            citations.append({"ticker": ticker, "quarter": quarter, "page": page,
                              "url": filing_url(ticker, quarter, page)})

    # Comparison questions (multi-agent path): one row per company and quarter, found or not.
    facts = None
    if state.get("facts"):
        facts = []
        for f in state["facts"]:
            found = f["verified"]
            value, original = None, None
            if found:
                value = format_value(f["value"], f["unit"])                        # e.g. "₹73,188 crore"
                # Rupee amounts in another unit (₹ million, ₹ billion) are shown in ₹ crore too, so all rows
                # can be compared at a glance; the filing's own number goes in "original" (shown small).
                crore = to_crore(f["value"], f["unit"])
                if crore is not None and same_unit(f["unit"]) != "₹crore":
                    value, original = f"₹{show_crore(crore)} crore", value
            facts.append({
                "ticker": f["ticker"],
                "quarter": f["quarter"],
                "metric": f["metric"],
                "value": value,
                "original": original,          # e.g. "₹247,527 million", or None if no conversion was needed
                "page": f["page"] if found else None,
                "url": filing_url(f["ticker"], f["quarter"], f["page"]) if found else None,
            })
    return {"citations": citations, "facts": facts}


@app.get("/filings/{file_name}")
def filing(file_name: str):
    # Our copy of an official filing PDF, so a link can open it at a page.
    # Only file names from the FILES list are allowed, so nobody can ask for other files on the server.
    if file_name not in {name for name, *_ in FILES} or not (RAW_DIR / file_name).exists():
        raise HTTPException(status_code=404, detail="Filing not found.")
    # "inline" = show it in the browser instead of downloading it
    return FileResponse(RAW_DIR / file_name, media_type="application/pdf", content_disposition_type="inline")

# A friendly message for each step of the graph, shown on the website while that step runs.
STEP_MESSAGES = {
    "find_company": "Finding the companies in your question...",
    "retrieve": "Searching the filings for the right pages...",
    "generate": "Writing the answer with citations...",
    "verify": "Checking every number against its cited page...",
    # multi-agent path (comparisons and growth questions)
    "planner": "Planning: splitting the question into one task per company and quarter...",
    "researcher": "Researching {ticker} {quarter}...",     # filled in per task
    "critic": "Double-checking every number against its page...",
    "writer": "Calculating and writing the comparison...",
    "verify_writer": "Checking every number in the final answer...",
}

# Which step comes after which. The graph tells us about a step only AFTER it has finished,
# so when one step finishes we announce the NEXT one (that's what the user is waiting for).
NEXT_STEP = {"retrieve": "generate", "generate": "verify", "writer": "verify_writer"}


def next_steps(node, state, announced):
    # Returns the messages to show after `node` finished: a list of (next_node, message).
    if node == "find_company":
        # The router decides the path, so ask it which way this question goes.
        path = route_question(state)
        if path == "small_talk":
            return []                     # a fixed answer comes straight away: nothing to announce
        next_node = "planner" if path == "multi" else "retrieve"
        return [(next_node, STEP_MESSAGES[next_node])]
    if node == "planner":
        return [("researcher", STEP_MESSAGES["researcher"].format(**task)) for task in state["tasks"]]
    if node == "researcher":
        # Many researchers run at once; announce the critic only once, when the first one finishes.
        if "critic" in announced:
            return []
        return [("critic", STEP_MESSAGES["critic"])]
    if node == "critic":
        if state.get("retry_tasks"):
            announced.discard("critic")   # the critic will run again after the retries
            return [("researcher", "Taking a second look: " + STEP_MESSAGES["researcher"].format(**task))
                    for task in state["retry_tasks"]]
        return [("writer", STEP_MESSAGES["writer"])]
    if node in NEXT_STEP:
        return [(NEXT_STEP[node], STEP_MESSAGES[NEXT_STEP[node]])]
    return []                             # after verify / verify_writer there's nothing to announce



# ---------------------------------------------------------------------------
# Rate limit for questions (see ratelimit.py)
# ---------------------------------------------------------------------------
def limit_questions(http: Request, user=Depends(users.optional_user)):
    # A "dependency": FastAPI runs this BEFORE the endpoint. If the person asked too often, we stop
    # here with 429 ("Too Many Requests") and the AI is never called. Returns the user (or None).
    if user:
        wait = ratelimit.question_wait_time(email=user["email"])
    else:
        ip = ratelimit.client_ip(http.headers, http.client.host if http.client else None)
        wait = ratelimit.question_wait_time(ip=ip)
    if wait:
        raise HTTPException(
            status_code=429,
            detail=ratelimit.too_many_message(wait),
            headers={"Retry-After": str(wait)},   # the standard header that says how many seconds to wait
        )
    return user


# What the request body must look like: {"question": "..."}
class AskRequest(BaseModel):
    question: str=Field(min_length=5,max_length=300)
    # Logged-in users only: which of their chats this question belongs to, so we can save it there.
    chat_id: str | None = Field(default=None, max_length=40)


class AskResponse(BaseModel):
    question: str=Field(min_length=5,max_length=300)
    companies: list[str]
    answer: str
    pages: list[str]
    tries: int
    model: str | None = None   # which AI wrote the answer (Gemini, or Groq when Gemini was busy)
    seconds: float
    citations: list[dict] = []         # only the pages the answer cites, each with a link to that page
    facts: list[dict] | None = None    # comparison questions only: the table of numbers the agents found


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, user=Depends(limit_questions)):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty.")

    start = time.perf_counter()
    result = graph.invoke({"question": question, "tries": 0})
    seconds = time.perf_counter() - start

    return {
        "question": question,
        "companies": result["companies"],
        "answer": result["answer"],
        "pages": [f"{ticker} {quarter} p{page_number}" for ticker, quarter, page_number, text in result["pages"]],
        "tries": result["tries"],
        "model": result.get("model"),
        "seconds": round(seconds, 2),
        **extra_fields(result),          # citations + facts
    }


def sse(event, data):
    # One Server-Sent Event: an "event:" line, a "data:" line, then a blank line.
    # ensure_ascii=False keeps symbols like ₹ as they are.
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/ask/stream")
def ask_stream(request: AskRequest, user=Depends(limit_questions)):
    # Like /ask, but sends a message after EACH step, so the website can show progress
    # ("Searching the filings...") instead of a blank screen while it waits.
    # Works for everyone. If the user is logged in (user is not None) and sends a chat_id, we also save
    # the question and its answer in their chat in the database.
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty.")

    def save(answer=None, error=None):
        # Logged in + a chat_id: keep this question in the user's chat. A failed save must never
        # break the answer the user already got, so problems are only printed in the server log.
        if user is None or not request.chat_id:
            return
        try:
            users.save_message(user, request.chat_id, question, result=answer, error=error)
        except Exception as problem:
            print(f"  Couldn't save the chat: {type(problem).__name__}")

    def run_graph(send):
        # Runs the graph and hands each event to send(). This runs in its own thread (see events() below).
        start = time.perf_counter()
        state = {"question": question, "tries": 0}
        try:
            # Announce the first step straight away, before anything runs.
            send(sse("step", {"node": "find_company", "message": STEP_MESSAGES["find_company"]}))

            # stream_mode="updates" gives us {node_name: what_that_node_changed} after every step.
            announced = set()
            for update in graph.stream(state, stream_mode="updates"):
                for node, changes in update.items():
                    state.update(changes or {})     # keep track of the full state as we go
                    for next_node, message in next_steps(node, state, announced):
                        announced.add(next_node)
                        send(sse("step", {"node": next_node, "message": message}))

            # All steps done: send the final answer, same fields as /ask.
            answer = {
                "question": question,
                "companies": state["companies"],
                "answer": state["answer"],
                "pages": [f"{ticker} {quarter} p{page_number}" for ticker, quarter, page_number, text in state["pages"]],
                "tries": state["tries"],
                "model": state.get("model"),
                "seconds": round(time.perf_counter() - start, 2),
                **extra_fields(state),       # citations + facts
            }
            send(sse("answer", answer))
            save(answer=answer)
        except Exception:
            # Something went wrong (e.g. Gemini was down). Send a short, safe message, never the details.
            message = "Sorry, something went wrong while answering. Please try again."
            send(sse("error", {"message": message}))
            save(error=message)
        finally:
            send(None)                       # None = "finished"

    def events():
        # If Gemini is slow (or busy and we wait to retry), nothing is sent for a minute or more, and
        # networks often cut a connection that stays silent that long; the website then says
        # "Can't reach the API". So the graph runs in a separate thread, and while we wait for its next
        # event we send a tiny "keep-alive" comment every 10 seconds. Lines starting with ":" are
        # comments in Server-Sent Events: the website ignores them, but the connection stays open.
        events_waiting = queue.Queue()
        threading.Thread(target=run_graph, args=(events_waiting.put,), daemon=True).start()
        while True:
            try:
                event = events_waiting.get(timeout=10)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                break
            yield event

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # send each event right away
    )


# ---------------------------------------------------------------------------
# Saved chats (logged-in users only). users.required_user answers 401 "Please sign in." otherwise,
# and every function in users.py only touches the caller's OWN chats.
# ---------------------------------------------------------------------------
class NewChat(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=100)


@app.get("/chats")
def get_chats(user=Depends(users.required_user)):
    # All my chats, newest first, each with its questions and answers.
    return users.list_chats(user)


@app.post("/chats")
def post_chat(chat: NewChat, user=Depends(users.required_user)):
    # Make an empty chat. (Not needed for asking: /ask/stream makes the chat by itself on the first question.)
    with users.connect() as conn:
        if not users.create_chat(conn, users.user_id(conn, user), chat.id, chat.title):
            raise HTTPException(status_code=409, detail="That chat id is taken.")
    return {"id": chat.id, "title": chat.title}


@app.delete("/chats/{chat_id}")
def delete_one_chat(chat_id: str, user=Depends(users.required_user)):
    if not users.delete_chat(user, chat_id):
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"deleted": 1}


@app.delete("/chats")
def delete_my_chats(user=Depends(users.required_user)):
    # "Delete my chats" on the profile page: removes ALL of my chats and their messages.
    return {"deleted": users.delete_all_chats(user)}


@app.get("/me")
def me(user=Depends(users.required_user)):
    # For the profile page: name, email, member since, how many chats and questions.
    return users.profile(user)


# ---------------------------------------------------------------------------
# TODO (Sameer): write GET /health here.
# It should return {"status": "ok"}, so we can check the server is running.
# Hint: look at how /ask is written above, but use @app.get instead of @app.post.
# ---------------------------------------------------------------------------
@app.get("/client-ip")
def show_client_ip(http: Request):
    # Shows YOU the address the rate limit sees for you, and the raw X-Forwarded-For header it came from.
    # Only the caller's own information, so it's safe to show. Used to check how Cloud Run fills the header.
    return {
        "ip": ratelimit.client_ip(http.headers, http.client.host if http.client else None),
        "x_forwarded_for": http.headers.get("x-forwarded-for"),
    }


@app.get("/health")
def health():
    return {
    "status" : "ok"
    }


# ---------------------------------------------------------------------------
# MCP over HTTP: the same 3 tools as the stdio MCP server, at /mcp (see mcp_server.py).
# Mounted LAST, so every address above is matched first; only what's left reaches the MCP app.
# ---------------------------------------------------------------------------
mcp_http = mcp_server.http_app()   # also creates the session manager that lifespan() starts
app.mount("/", mcp_http)
