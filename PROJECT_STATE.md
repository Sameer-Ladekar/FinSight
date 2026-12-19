# Project state

_Last updated: 2026-12-19_

## Current phase
Thin end-to-end slice built (question → retrieval → Gemini → cited answer), now measuring and improving it.
Phase 0 (data feasibility) is partly done; the rest continues alongside.

## What works today
- Python project with uv; settings from `.env` via pydantic-settings (secrets never committed)
- Neon Postgres (free plan, Singapore) with tables `companies`, `documents`, `pages`
- 5 IT companies seeded: TCS, INFY, WIPRO, HCLTECH, TECHM
- Q2 FY27 press release for all 5 loaded page by page (68 pages), each with its source URL
- `src/finsight/ingest.py`: PDF → pages (pypdf) → database, in one transaction, safe to re-run
- `src/finsight/graph.py`: LangGraph flow `find_company → retrieve → generate → check (retry once) → refuse`
  - retrieval: Postgres full-text search, filtered by company when one is named
  - answers: Gemini (`gemini-3.1-flash-lite`), must cite `[COMPANY QUARTER, page N]` or refuse
- `src/finsight/ask.py`: plain baseline without LangGraph or the citation check
- `src/finsight/eval.py` + `eval/questions.csv`: 23 hand-verified questions and a scorecard

## Decisions so far
| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-12 | Project: FinSight, Indian stocks first | Finance domain, resume value, public data, multimodal (decks) |
| 2026-12-12 | MVP = 5 IT companies, 8 quarters (Q3 FY25 to Q2 FY27) | Comparable metrics; Infosys and Wipro also file with SEC for cross-checks |
| 2026-12-12 | Banking is the planned second sector | Tests whether the metric registry generalises |
| 2026-12-12 | Single-agent baseline before multi-agent | Multi-agent must beat a measured baseline to be justified |
| 2026-12-12 | Screener and backtest deferred to V4 | Regulatory and scope risk |
| 2026-12-19 | Build one thin end-to-end slice before finishing Phase 0 | See real failure modes early; Phase 0 checks continue in parallel |
| 2026-12-19 | Neon for Postgres | Managed, free tier, pgvector available later |
| 2026-12-19 | Gemini (`gemini-3.1-flash-lite`) as the LLM; Groq parked | ~1–2 s answers vs ~35 s on the overloaded `gemini-3.8-flash`; all AI calls in one place so switching is easy |
| 2026-12-19 | Keyword (full-text) search first, embeddings later | Simple baseline, exact finance terms, easy to debug; add hybrid search when the eval shows it helps |
| 2026-12-19 | Every answer must cite a page or refuse | Numbers must be checkable; a confident wrong answer is the worst outcome |
| 2026-12-19 | Exact-match eval checks before Ragas/DeepEval | Answers are numbers, so exact checks are free and reliable; add LLM-judge metrics for explanation questions later |

## Phase 0 checklist
- [ ] 1. Folder and manifest.csv (folder exists; manifest not yet filled for the 5 new PDFs)
- [ ] 2. Source map (sources.md)
- [ ] 3. Exchange coverage grid (coverage_grid.csv)
- [~] 4. Download Pass A and Pass B samples (Q2 FY27 press release for all 5 companies; other quarters not yet)
- [~] 5. Parse PDFs (pypdf done; Docling and iXBRL not yet)
- [~] 6. Gold sheet of 100 numbers and accuracy scores (23 questions so far, scored by eval.py)
- [ ] 7. SEC cross-check for Infosys
- [ ] 8. Rights table
- [ ] 9. data_feasibility.md with go, adjust or fallback decision

## Measured results
| Date | What | Result |
| --- | --- | --- |
| 2026-12-19 | eval.py, 23 questions (keyword search, Gemini 3.1 flash-lite) | 19/23 fully correct; retrieved 18/21, correct 17/21, cited 17/21, refusals right 19/23; ~1.9 s per question |
| | by type | lookup 10/10, table 4/4, vague 2/2, refuse 1/1, advice 1/1, typo 1/2, table-image 0/1, comparison 0/2 |

## Known gaps
- **Comparisons** (0/2): `find_company` stops at the first company named, and with no company named search returns only 3 pages in total.
- **Tables that are images** (0/1): Tech Mahindra's P&L (page 7) is a picture, so pypdf extracts no text from it.
- **Table structure** is lost in plain text (column headers split from numbers); works for now, risky for wide tables.
- **Chart labels** (e.g. HCLTech pages 6–7) come out in scrambled order.
- **Typos and synonyms** depend on luck with keyword search.
- Only one quarter loaded, so quarter filtering isn't needed yet.
- Infosys blocks automated downloads (403); its PDF was downloaded by hand.

## Blockers and open questions
- Does NSE iXBRL cover all 8 quarters?
- Is BSE XBRL available in bulk?
- Gemini free tier: 15 requests per minute (eval.py pauses 5 s between questions).

## Next step
1. Fix comparisons: `find_company` returns all companies named (or all 5), retrieve the best page per company. Re-run eval.
2. Load more quarters (towards 8 per company).
3. Better table extraction (Docling, including OCR for image tables), then embeddings / hybrid search. Measure each with eval.py.

## Reference docs
- Architecture: https://claude.ai/artifact/3i2WijDhejtgxsqyZPp6RS
- Phase 0 PRD and data plan: https://claude.ai/artifact/RLohSsNBRfFjGudeftkHun
