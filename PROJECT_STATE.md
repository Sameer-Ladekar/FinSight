# Project state

_Last updated: 2026-12-12_

## Current phase
Phase 0: PRD and data feasibility (about 12 h)

## Decisions so far
| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-12 | Project: FinSight, Indian stocks first | Finance domain, resume value, public data, multimodal (decks) |
| 2026-12-12 | MVP = 5 IT companies, 8 quarters (Q3 FY25 to Q2 FY27) | Comparable metrics; Infosys and Wipro also file with SEC for cross-checks |
| 2026-12-12 | Banking is the planned second sector | Tests whether the metric registry generalises |
| 2026-12-12 | Single-agent baseline before multi-agent | Multi-agent must beat a measured baseline to be justified |
| 2026-12-12 | Screener and backtest deferred to V4 | Regulatory and scope risk |

## Phase 0 checklist
- [ ] 1. Folder and manifest.csv
- [ ] 2. Source map (sources.md)
- [ ] 3. Exchange coverage grid (coverage_grid.csv)
- [ ] 4. Download Pass A and Pass B samples
- [ ] 5. Parse PDFs (Docling) and iXBRL (parse.py)
- [ ] 6. Gold sheet of 100 numbers and accuracy scores
- [ ] 7. SEC cross-check for Infosys
- [ ] 8. Rights table
- [ ] 9. data_feasibility.md with go, adjust or fallback decision

## Measured results
None yet. Only numbers actually measured go here.

## Blockers and open questions
- Does NSE iXBRL cover all 8 quarters?
- Is BSE XBRL available in bulk?

## Next step
Task 1 and 2 of Phase 0.

## Reference docs
- Architecture: https://claude.ai/artifact/3i2WijDhejtgxsqyZPp6RS
- Phase 0 PRD and data plan: https://claude.ai/artifact/RLohSsNBRfFjGudeftkHun
