# FinSight

**An AI equity-research assistant that answers only from official company filings, cites the exact page for every number, and refuses when it can't verify.**

🌐 **Live demo:** https://fin-sight-one-wheat.vercel.app
🔌 **API:** https://finsight-api-f5adli3wya-el.a.run.app ([health](https://finsight-api-f5adli3wya-el.a.run.app/health))

> Research tool only. **Not investment advice**: it never makes buy or sell recommendations.

```
You:      What was TCS revenue in Q2 FY27?
FinSight: TCS revenue in Q2 FY27 was ₹73,188 crore [TCS Q2 FY27, page 1]
                                                   └── click to open the official PDF at that page
You:      Should I buy HCLTech shares?
FinSight: I can't give investment advice. I can tell you what the filings say ...
```

---

## What it can do

| | |
|---|---|
| 📄 **Answers from filings only** | Quarterly results of **TCS, Infosys, Wipro, HCLTech and Tech Mahindra** (Q1 and Q2 FY27) |
| 🔗 **Page-level citations** | Every number links to the official PDF, opened at the right page |
| ✅ **Number verifier** | Every number in an answer is checked against the retrieved pages; unverified numbers are sent back to be fixed, or the answer is refused |
| 🧮 **Calculations** | Growth (Q1 → Q2), comparisons across companies, unit conversion (₹ million / billion → ₹ crore) done in Python, not by the AI |
| 🙅 **Honest refusals** | Unknown companies, future quarters, advice and off-topic questions get a polite "I can't" instead of a made-up answer |
| 💬 **Chat website** | Streaming answers, chat history, Google login (chats saved per user), profile page |
| 🔌 **MCP server** | The same tools for AI assistants (Claude Desktop, MCP Inspector), over stdio or HTTP with an API key |
| 🚦 **Rate limits** | 10 questions / 10 min per visitor, 30 per signed-in user, 300 per day in total, to protect the free AI quota |

## How it works

```
 question
    │
    ▼
 router ──► small talk ("hi") ──► short AI reply, checked: no digits ──► friendly reply
    │
    ▼
 find company + quarter + metric
    │
    ▼
 retrieve pages      Postgres full-text search + pgvector embeddings (BGE-small),
    │                reranked by a cross-encoder (MiniLM)
    ▼
 write answer        Gemini 3.1 Flash-Lite (Groq gpt-oss-120b if Gemini is busy)
    │                one company → single path; several → one agent per company, then combine
    ▼
 verify numbers      every number must appear on a retrieved page (or be a Python calculation)
    │      └── not verified → rewrite once → still not → refuse
    ▼
 answer + citations [COMPANY QUARTER, page N]
```

Built with **LangGraph** (the flow above), **FastAPI** (API with streaming), **Neon Postgres + pgvector**, **fastembed**, **Next.js 16 + Auth.js** (website), and the official **MCP Python SDK**.

## Evaluation

FinSight is measured with a hand-checked question set (`eval/questions.csv`). Every expected number was read from the filing page itself, and the `check` column says where.

Each question is scored on:

- **retrieved**: did search find a page with the answer?
- **correct**: is the expected number in the answer?
- **cited**: does the answer cite that page?
- **refused / declined**: did it refuse exactly when it should?

Question types: lookups, tables, image tables, typos, vague wording, growth, comparisons (including mixed units), US-dollar figures, and must-decline questions (advice, unknown company, future quarter, off-topic).

<!-- EVAL-RESULTS -->

Run it yourself: `uv run python -m finsight.eval` (uses real AI calls, ~15 min).

## Run it locally

**Needs:** Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22, a Postgres database with pgvector (e.g. free [Neon](https://neon.tech)), and a [Gemini API key](https://aistudio.google.com) (a Groq key is optional, used as a fallback).

**1. Backend**
```powershell
uv sync
# create .env with DATABASE_URL=..., GOOGLE_API_KEY=..., GROQ_API_KEY=... (optional)
uv run python -m finsight.ingest        # read the filing PDFs into the database (once)
uv run python -m finsight.embed         # add embeddings for search (once)
uv run uvicorn finsight.api:app --reload --port 8000
```

**2. Website**
```powershell
cd frontend
npm install
# create frontend/.env.local with NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                              # open http://localhost:3000
```
Google login is optional locally. Setup is in [DEPLOY.md §5](DEPLOY.md).

**3. Try it without the website**
```powershell
uv run python -m finsight.ask "What was TCS revenue in Q2 FY27?"
npx -y @modelcontextprotocol/inspector uv run python -m finsight.mcp_server    # MCP tools
```

**Tests** (offline: no AI, no database): `uv run pytest`. They run on every push in GitHub Actions, together with the website's lint and build.

## API

| Endpoint | What it does |
|---|---|
| `POST /ask/stream` | Ask a question; the answer streams back (Server-Sent Events) |
| `POST /ask` | Same, as one JSON reply |
| `GET /filings/{file}` | The filing PDF (for citation links) |
| `GET/POST/DELETE /chats` | Saved chats (signed-in users only, own chats only) |
| `GET /me` | Profile: name, email, question count |
| `POST /mcp` | MCP over HTTP (needs `Authorization: Bearer <MCP_API_KEY>`) |
| `GET /health` | Is the API up? |

## MCP tools

| Tool | What it does |
|---|---|
| `list_filings` | Which companies and quarters are available |
| `search_filings` | The most relevant filing pages for a question (text + PDF link) |
| `ask_finsight` | A full verified answer with citations |

## Project layout

```
src/finsight/   api.py (FastAPI) · graph.py + agents.py (LangGraph flow) · ingest.py + embed.py (load PDFs)
                mcp_server.py · users.py (login, chats) · ratelimit.py · eval.py · links.py · config.py
frontend/       Next.js website (app/, components/, lib/)
tests/          offline pytest tests
eval/           questions.csv (hand-checked) · retrieval_eval.py
migrations/     database tables for users and chats
```

## Deployment

The API runs on **Google Cloud Run** (Mumbai, scales to zero, secrets in Secret Manager). The website runs on **Vercel**. Step-by-step guide: [DEPLOY.md](DEPLOY.md).

## Limitations

- Only 5 companies and 2 quarters so far. Adding one means loading its PDFs (data work, not new code).
- Rate-limit counts are kept in memory per server instance (Cloud Run runs up to 2), so the real limit can be up to 2× and resets on restart.
- Runs on free AI tiers: when Gemini is busy, answers come from Groq or take longer.

## Data policy

Raw source documents (PDFs) are **not** committed to this repo. The repo keeps the official source URLs and the scripts that fetch and parse them.

---

More: [PROJECT_STATE.md](PROJECT_STATE.md) (progress and decisions) · [LEARNING_TRACKER.md](LEARNING_TRACKER.md) (what I learned building this)
