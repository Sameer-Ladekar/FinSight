---
title: FinSight API
emoji: 📊
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
short_description: Cited answers from Indian IT companies' official filings
---

# FinSight API

The backend of FinSight: a FastAPI + LangGraph service that answers questions about TCS, Infosys, Wipro,
HCLTech and Tech Mahindra from their official quarterly filings, with page citations. Research only,
not investment advice.

- `GET /health`: is it running?
- `POST /ask/stream`: ask a question, get progress steps and the answer as Server-Sent Events
- `GET /filings/<name>`: a filing PDF (opens at a page with `#page=N`)

The website (Next.js) runs on Vercel and calls this API. Source code and setup: see `DEPLOY.md` in the
FinSight GitHub repository.
