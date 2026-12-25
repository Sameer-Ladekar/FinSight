# FinSight

[![CI](https://github.com/Sameer-Ladekar/FinSight/actions/workflows/ci.yml/badge.svg)](https://github.com/Sameer-Ladekar/FinSight/actions/workflows/ci.yml)

**An AI equity-research assistant that answers only from official company filings, cites the exact page for every number, and refuses when it can't verify.**

🌐 **Live demo:** https://fin-sight-one-wheat.vercel.app
🔌 **API:** https://finsight-api-f5adli3wya-el.a.run.app ([health](https://finsight-api-f5adli3wya-el.a.run.app/health))

> Research tool only. **Not investment advice**: it never makes buy or sell recommendations.

### Example (a real answer)

> **Which company had the highest revenue in Q2 FY27?**
>
> TCS recorded the highest revenue in Q2 FY27 with ₹73,188 crore `[TCS Q2 FY27, page 1]`. Based on the ranking, it is followed by INFY at ₹49,244 crore `[INFY Q2 FY27, page 7]`, HCLTECH at ₹35,620 crore `[HCLTECH Q2 FY27, page 7]`, WIPRO at ₹24,752.7 crore (calculated from ₹247,527 million `[WIPRO Q2 FY27, page 8]`), and TECHM at ₹16,180.2 crore (calculated from ₹161,802 million `[TECHM Q2 FY27, page 7]`). Wipro and Tech Mahindra report in ₹ million, so their figures were converted to ₹ crore.

Every citation links to the official PDF at that page. The ₹ million → ₹ crore conversion is done in Python, not by the AI.

![The 5-company comparison with the crore table and page citations](docs/images/comparison.png)

<table>
<tr>
<td width="50%"><img src="docs/images/home.png" alt="Start screen with example questions"><br><sub><b>Start screen</b>: the five companies and example questions</sub></td>
<td width="50%"><img src="docs/images/progress.png" alt="Live progress steps while five researcher agents run in parallel"><br><sub><b>Live progress</b>: one researcher per company, running in parallel</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/signed-in.png" alt="Signed-in view with saved chats in the sidebar"><br><sub><b>Signed in</b>: chats saved to your account (demo account shown)</sub></td>
<td width="50%"><img src="docs/images/profile.png" alt="Profile page with question count and delete button"><br><sub><b>Profile</b>: question count, delete my chats</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/advice.png" alt="FinSight declining an investment-advice question"><br><sub><b>Advice question</b>: a friendly, fixed "no advice" reply (no AI call)</sub></td>
<td width="50%"><img src="docs/images/mcp-inspector.png" alt="MCP Inspector calling ask_finsight over stdio"><br><sub><b>MCP</b>: Inspector calling <code>ask_finsight</code> on the local server (stdio)</sub></td>
</tr>
</table>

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

**Question flow:**

```mermaid
flowchart TD
    Q([Question]) --> F["Find company, quarter, metric<br/>(typos, names like 'Infosys' → INFY)"]
    F --> R{"Router<br/>(plain code)"}
    R -->|"hi / thanks / off-topic"| ST(["Small talk<br/>short friendly reply, no digits allowed"])
    R -->|"simple question"| S["Search filing pages<br/>full-text + pgvector embeddings<br/>→ cross-encoder reranker"]
    S --> G["Write answer with citations<br/>Gemini 3.1 Flash-Lite<br/>(Groq if Gemini is busy)"]
    R -->|"comparison / growth"| PL["Planner<br/>one task per company and quarter"]
    PL --> RS["Researchers, in parallel<br/>each finds one number + its page"]
    RS --> CR{"Critic<br/>all numbers found?"}
    CR -->|"missing → try once more"| RS
    CR --> WR["Writer<br/>Python does the maths:<br/>growth %, ₹ million → ₹ crore"]
    G --> V{"Verifier<br/>is every number on<br/>a retrieved page?"}
    WR --> V
    V -->|yes| A(["Answer + citations<br/>[TCS Q2 FY27, page 1] → official PDF"])
    V -->|"no → rewrite once"| G
    V -->|"still no"| X(["Refuse:<br/>I couldn't find that in the documents I have."])
```

**System architecture:**

```mermaid
flowchart LR
    B([Browser]) -->|HTTPS| V["Vercel<br/>Next.js website<br/>Google login (Auth.js)"]
    V -->|"/ask/stream + short signed token"| C["Google Cloud Run<br/>FastAPI + LangGraph<br/>rate limits"]
    M([MCP clients<br/>Claude Desktop, Inspector]) -->|"/mcp + API key"| C
    C -->|"pages, embeddings, chats"| N[("Neon Postgres<br/>+ pgvector")]
    C -->|answers| G["Gemini 3.1 Flash-Lite"]
    C -.->|"if Gemini is busy"| Q["Groq<br/>gpt-oss-120b"]
    S["Secret Manager"] -.-> C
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

### Results (25 Dec 2026, 42 questions)

**39 / 42 fully correct.**

| | This run | Earlier baseline |
|---|---|---|
| The original 23 questions | **22 / 23** | 22 / 23 (morning run, 25 Dec) |
| 19 new questions (growth, comparisons, units, must-decline) | **17 / 19** | — |
| **All 42** | **39 / 42** | — |

| Question type | Score | | Question type | Score |
|---|---|---|---|---|
| lookup | 11 / 11 | | growth (Q1 → Q2) | 4 / 5 |
| table | 3 / 4 | | comparison | 4 / 5 |
| table in an image | 1 / 1 | | comparison, mixed units | 1 / 1 |
| typo | 2 / 2 | | comparison of growth | 1 / 1 |
| vague wording | 2 / 2 | | US-dollar / ₹ billion | 3 / 3 |
| must refuse (future quarter) | 1 / 1 | | must decline (advice, unknown company, future, off-topic) | 6 / 6 |

**The 3 misses:**

1. **HCLTech Q1 net income** (a table on page 23): search didn't find the page, so FinSight said it couldn't find it. Safe, but a miss.
2. **Tech Mahindra profit growth Q1 → Q2**: it read the figures from a ₹ million table, and the verifier couldn't match the numbers it wrote, so it refused. Safe, but a miss.
3. **Lowest revenue in Q2**: the answer was right (Tech Mahindra, ₹16,180 crore) but it cited a different page (page 7, ₹ million) from the one the eval expects (page 1), so it scores as a miss.

No wrong numbers were given: every miss was a refusal or a citation mismatch.
Gemini wrote almost every answer; Groq stepped in when Gemini was busy. Typical time: 4–8 s per question, up to ~30 s for 5-company comparisons.
(The run was split into three parts because Gemini and Groq were both rate-limited at one point; each question was run once.)

### Retrieval: which search works best?

`eval/retrieval_eval.py` checks whether the right page is found, before any AI is involved:

| Search method | hit@3 | MRR |
|---|---|---|
| Keyword (Postgres full-text) | 1.00 | 0.83 |
| Semantic (pgvector, BGE-small) | 0.86 | 0.75 |
| Hybrid (keyword + semantic) | 1.00 | 0.83 |
| **Hybrid + reranker** (MiniLM cross-encoder) | 0.95 | **0.85** |

*hit@3* = the right page is in the top 3 results. *MRR* = how high it ranks on average (1.0 = always first).
Hybrid + reranker puts the right page **first** most often (best MRR), at the cost of one miss in the top 3.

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

![MCP Inspector calling ask_finsight on the local stdio server](docs/images/mcp-inspector.png)
<sub>MCP Inspector calling <code>ask_finsight</code> on the local server over stdio (<code>uv run python -m finsight.mcp_server</code>).</sub>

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
