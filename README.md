# 🛰 ProblemRadar

**Global signal. Local gaps. Real problems worth building for.**

ProblemRadar reads ~50 sources every morning, including YC's Requests for Startups, Anthropic, OpenAI, big-tech engineering blogs, African tech press, Nigerian regulators, Reddit, app-store reviews and job boards. It pulls out the *problems* (not the news), groups duplicates, scores each problem with a formula that shows its working, writes a one-page brief, and sends the top 5 to Telegram.

Its edge is the **bridge detector**. It flags problems that global investors or AI labs are pointing at *and* that African sources show are still unsolved locally.

```
 50 sources ──▶ ingest ──▶ LLM extract ──▶ embed ──▶ cluster ──▶ score ──▶ brief ──▶ export ──▶ dashboard + Telegram
 (RSS, HTML,    (dedupe,    (structured     (bge-    (avg-link,   (6 explainable  (LLM, only     (static    (GitHub Pages,
  Play reviews)  health)     JSON, evals)    small)   stable ids)   components)     on change)     JSON)      daily digest)
```

---

## Try it in 60 seconds (no API key)

```bash
pip install -e ".[dev]"
radar demo                      # builds a fictional demo dataset through the real pipeline
cd web && npm install && npm run dev
# open http://localhost:3000
```

The demo uses **fictional sources and items** (labelled "Demo data" in the UI), so you can explore every screen before connecting anything.

## Run it for real

```bash
cp .env.example .env            # add ANTHROPIC_API_KEY or OPENROUTER_API_KEY (+ Telegram for the digest)
export $(grep -v '^#' .env | xargs)
radar sources                   # validate the source registry
radar run --no-digest           # ingest -> extract -> cluster -> brief -> export
radar health                    # which sources work, which need fixing
cd web && npm run dev
```

The LLM provider is picked automatically: **Anthropic** (Claude Haiku 5.5) when `ANTHROPIC_API_KEY` is set, otherwise **OpenRouter**. Models per provider live in `config/settings.yaml`. Daily cost with the default models is a few cents. A hard **daily budget guard** (`llm.daily_budget_usd`) stops LLM calls when it's reached, and every response is cached, so the same item never costs twice.

## Deploy (free)

1. Push to GitHub. In **Settings → Pages**, set the source to **GitHub Actions**.
2. Add the secret `ANTHROPIC_API_KEY` (or `OPENROUTER_API_KEY`), plus `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, and the variable `SITE_URL` (`https://<you>.github.io/problemradar`).
3. Run **Actions → Daily radar → Run workflow** once. After that it runs every morning at 06:17 Lagos time.

With no `DATABASE_URL`, the SQLite database is kept on an orphan `radar-data` branch. To use Postgres (Supabase/Neon), set `DATABASE_URL=postgresql+psycopg://…`. The code is the same, through SQLAlchemy Core.

**Telegram bot:** message [@BotFather](https://t.me/BotFather) → `/newbot` → copy the token. Send your bot any message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your chat id.

---

## How it works

| Stage | What it does | Engineering detail |
|---|---|---|
| **Ingest** | RSS, HTML index pages (blogs without feeds), single pages that change (YC RFS, Economic Index), Play Store 1–3★ reviews | Conditional GET (ETag/Last-Modified), retries with backoff, URL canonicalisation and dedupe, per-source health tracking. One bad source never stops the run |
| **Extract** | LLM turns each item into `{has_problem, problem_statement, pattern, who_suffers, sector, region, evidence_quote, why_now, severity, buildability, confidence}` | Versioned prompts, Pydantic validation, invariant enforcement, response cache, daily budget guard, cost log |
| **Embed** | `BAAI/bge-small-en-v1.5` via fastembed, local CPU, free | Only new problems are embedded |
| **Cluster** | Average-linkage clustering on brand-free problem patterns groups the same problem across companies; related clusters get graph edges | **Stable cluster ids** across runs (Jaccard membership matching), so your board status and score history survive re-clustering |
| **Score** | 0–100 from six components | Each component is stored with its explanation, so the UI shows *why* a problem ranks where it does |
| **Brief** | One-page brief: problem, who, why now, global signal, local gap, 4-week MVP, 3 validation questions, risks | Regenerated only when a cluster's members change |
| **Deliver** | Static JSON → Next.js dashboard on GitHub Pages; Telegram digest; weekly report draft | Zero servers |

### The score

```
score = 100 × Σ(weight_k × component_k) / Σ weight_k

severity       avg 1–5 from extraction
frequency      independent sources (log-scaled) × source trust
trend          mentions in the last 7 days vs the 30 days before
global_signal  1.0 direct (global VC / AI lab) · 0.7 via a linked cluster · 0.3 if a "why now" exists
local_gap      1.0 seen in African/Nigerian sources with no local solution named · 0.55 if one is named
buildability   avg 1–5: can 2–4 students ship an MVP in 4 weeks
```

Weights live in `config/settings.yaml`.

## Evals: measuring the LLM, not trusting it

```bash
radar label -n 50        # label real items y/n in your terminal (sector + severity optional)
radar eval               # precision / recall / F1 / sector accuracy / severity MAE / cost
radar eval --prompt v1   # compare prompt versions
radar eval --model claude-sonnet-5-5
```

Results are saved to `evals/results/` and shown on the dashboard's **Evals** page, including every false alarm and missed problem.

`evals/labels.jsonl` ships with **24 synthetic seed examples** so the harness runs on day one. **Replace them with 200+ real labelled items** (`radar label`) before you quote any number. The Evals page warns you while synthetic labels are present.

## Your board

Problems move through `spotted → validated → building → shipped | killed`.

```bash
radar status 37446eb5d5 validated --note "Talked to 3 POS agents in Yaba; all lost income to KYC freezes"
```

Statuses live in `config/status.yaml` (commit it). "Validated" means **you talked to a real person who has the problem**.

## Project layout

```
config/          sources.yaml (50 sources), settings.yaml, status.yaml
radar/           pipeline package (ingest/, extract, embed, cluster, score, briefs, export, digest, evals, cli)
radar/prompts/   versioned prompts (extract_v1, extract_v2, brief_v1)
evals/           labels.jsonl + results/
tests/           unit + end-to-end tests (offline: fake LLM, hash embeddings, mocked HTTP)
web/             Next.js static dashboard: board, brief pages, graph, source health, evals
.github/         CI, daily pipeline + Pages deploy, weekly report
docs/            ARCHITECTURE.md, PRD.md, INTERVIEW.md
```

## Adding a source

Add one line to `config/sources.yaml`, run `radar sources` to validate it, then `radar ingest --only <id>` and `radar health`. Sources marked `verify: true` haven't been confirmed yet. The health page tells you within one run whether they work.

## Testing

```bash
pytest -q            # 17 tests, fully offline
ruff check radar tests
cd web && npx tsc --noEmit && npm run build
```

## License

MIT © Martins Oyedele
