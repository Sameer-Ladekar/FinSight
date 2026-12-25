"""
    uv run uvicorn finsight.api:app --reload --port 8000

Then open http://localhost:8000/docs to try it in the browser.
"""

import json
import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from finsight.agents import route_question
from finsight.graph import build_graph

app = FastAPI(title="FinSight")

# Let the Next.js page (which will run on localhost:3000) call this API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Build the graph once when the server starts, not on every question.
graph = build_graph()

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
        next_node = "planner" if route_question(state) == "multi" else "retrieve"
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



# What the request body must look like: {"question": "..."}
class AskRequest(BaseModel):
    question: str=Field(min_length=5,max_length=300)


class AskResponse(BaseModel):
    question: str=Field(min_length=5,max_length=300)
    companies: list[str]
    answer: str
    pages: list[str]
    tries: int
    model: str | None = None   # which AI wrote the answer (Gemini, or Groq when Gemini was busy)
    seconds: float


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest):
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
    }


def sse(event, data):
    # One Server-Sent Event: an "event:" line, a "data:" line, then a blank line.
    # ensure_ascii=False keeps symbols like ₹ as they are.
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/ask/stream")
def ask_stream(request: AskRequest):
    # Like /ask, but sends a message after EACH step, so the website can show progress
    # ("Searching the filings...") instead of a blank screen while it waits.
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty.")

    def events():
        start = time.perf_counter()
        state = {"question": question, "tries": 0}
        try:
            # Announce the first step straight away, before anything runs.
            yield sse("step", {"node": "find_company", "message": STEP_MESSAGES["find_company"]})

            # stream_mode="updates" gives us {node_name: what_that_node_changed} after every step.
            announced = set()
            for update in graph.stream(state, stream_mode="updates"):
                for node, changes in update.items():
                    state.update(changes or {})     # keep track of the full state as we go
                    for next_node, message in next_steps(node, state, announced):
                        announced.add(next_node)
                        yield sse("step", {"node": next_node, "message": message})

            # All steps done: send the final answer, same fields as /ask.
            yield sse("answer", {
                "question": question,
                "companies": state["companies"],
                "answer": state["answer"],
                "pages": [f"{ticker} {quarter} p{page_number}" for ticker, quarter, page_number, text in state["pages"]],
                "tries": state["tries"],
                "model": state.get("model"),
                "seconds": round(time.perf_counter() - start, 2),
            })
        except Exception:
            # Something went wrong (e.g. Gemini was down). Send a short, safe message, never the details.
            yield sse("error", {"message": "Sorry, something went wrong while answering. Please try again."})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # send each event right away
    )


# ---------------------------------------------------------------------------
# TODO (Sameer): write GET /health here.
# It should return {"status": "ok"}, so we can check the server is running.
# Hint: look at how /ask is written above, but use @app.get instead of @app.post.
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    return {
    "status" : "ok"
    }