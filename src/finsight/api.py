"""
    uv run uvicorn finsight.api:app --reload --port 8000

Then open http://localhost:8000/docs to try it in the browser.
"""

import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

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



# What the request body must look like: {"question": "..."}
class AskRequest(BaseModel):
    question: str=Field(min_length=5,max_length=300)


class AskResponse(BaseModel):
    question: str=Field(min_length=5,max_length=300)
    companies: list[str]
    answer: str
    pages: list[str]
    tries: int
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
        "pages": [f"{ticker} p{page_number}" for ticker, quarter, page_number, text in result["pages"]],
        "tries": result["tries"],
        "seconds": round(seconds, 2),
    }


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