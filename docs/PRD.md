# ProblemRadar: Product Requirements

## Problem
Builders find problems by reading many blogs and news sites one by one. It's slow and repetitive, and it's biased toward whatever they happened to read. Company blogs mostly announce wins; the real pain sits in complaints, reviews, regulator notices, postmortems and job posts. Global signals (YC, AI labs) and local pain (Lagos users) are never seen side by side.

## Users
1. **Primary:** Martins and his team. Student builders in Lagos choosing what to build for hackathons, startups and the portfolio.
2. **Secondary:** subscribers to the weekly public report. Student builders and early founders across Africa.

## Jobs to be done
- "Each morning, show me the few problems worth my attention, with proof."
- "Tell me which global trends have an unsolved local version."
- "Give me enough to start validating today: who to talk to, what to ask, what to build first."

## Requirements

| # | Requirement | Status |
|---|---|---|
| R1 | Ingest ≥ 40 sources across 10 tiers daily, with health tracking | ✅ 48 sources |
| R2 | Extract structured problems with an LLM; validate the output | ✅ |
| R3 | Group duplicates; stable ids across runs | ✅ |
| R4 | Explainable 0–100 score | ✅ six components |
| R5 | Detect global-signal × local-gap bridges, including via related clusters | ✅ |
| R6 | One-page brief with MVP and validation questions | ✅ |
| R7 | Daily Telegram digest (top 5) | ✅ |
| R8 | Dashboard: board, filters, brief pages, graph, source health, evals, cost | ✅ |
| R9 | Eval harness with precision/recall per prompt × model | ✅ (needs real labels) |
| R10 | Pipeline board: spotted → validated → building → shipped/killed | ✅ |
| R11 | Weekly public report draft | ✅ |
| R12 | Runs free on GitHub Actions + Pages; LLM spend capped daily | ✅ |

## Success metrics
- **Quality:** extraction precision ≥ 85% on ≥ 200 real labels.
- **Usefulness:** ≥ 1 problem moved to *validated* within 2 weeks of launch; ≥ 1 to *building* within 6 weeks.
- **Reach:** 100 weekly-report subscribers within 8 weeks.
- **Reliability:** ≥ 90% of sources healthy on any given day.

## Non-goals (v1)
Multi-user accounts, real-time ingestion, X/Twitter (the API is paid), paywalled sources.

## Roadmap
- **v1.1:** Label 200 real items; run v1 vs v2 prompts across 3 models; publish the numbers.
- **v1.2:** "Send to IdeaBox" button; email digest as an alternative to Telegram.
- **v1.3:** Weekly report subscriber list (Buttondown/Substack) + public archive page.
- **v2:** Incremental clustering, Postgres + pgvector, open the board to other student teams.
