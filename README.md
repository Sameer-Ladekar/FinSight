# FinSight

An AI equity research assistant for Indian listed companies. It answers questions from official filings only, shows the source of every number, and refuses when it can't verify.

> Research tool only. Not investment advice, and it does not make buy or sell recommendations.

**Status:** Phase 0, data feasibility. Nothing is built yet.

- MVP scope: 5 Indian IT companies (TCS, Infosys, Wipro, HCLTech, Tech Mahindra), last 8 quarters.
- Planned second sector: banking (HDFC Bank, ICICI Bank, Axis Bank, Kotak Mahindra Bank, SBI).
- Planned stack: FastAPI, Postgres + pgvector, LangGraph, a custom MCP server, Next.js, Docker, GitHub Actions, Cloud Run.

See [PROJECT_STATE.md](PROJECT_STATE.md) for current progress and [LEARNING_TRACKER.md](LEARNING_TRACKER.md) for what I'm learning along the way.

## Data policy

Raw source documents (PDFs, HTML) are stored privately and are **not** committed to this repo. The repo keeps a manifest (URL, SHA-256, fetch date) and the scripts that fetch and parse them.
