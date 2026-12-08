# Architecture

## Goals and constraints

| Constraint | Consequence |
|---|---|
| Student budget: ~$0/month infra | Batch pipeline on GitHub Actions, static site on GitHub Pages, SQLite on a git branch, local embeddings |
| LLM calls cost money | Cache every response by `sha256(model, system, user)`, a daily budget guard, briefs regenerated only on membership change |
| Sources break constantly | Per-source health, failures isolated, a `verify` flag, a health page and `radar health --strict` |
| LLM output can be wrong | Pydantic validation, invariants, a confidence floor, and an eval harness with real labels |
| Re-clustering daily must not lose state | Stable cluster ids via Jaccard matching of members |

## Data model

```
items ─┬─< extractions (one per prompt_version) ─── embeddings (per model)
       │                        │
       │                        └──< cluster_members >── clusters ──< score_history
       │                                                   │  └── briefs
source_health (per source)                       cluster_edges (centroid similarity)
llm_cache · llm_spend · runs
```

- `items.url_hash` is unique (after canonicalisation), so re-ingesting is idempotent.
- `extractions` is unique on `(item_id, prompt_version)`. Switching prompts re-extracts and keeps the history, which is what makes A/B comparisons possible.
- Only the active prompt version is clustered, so an item is never counted twice.

## Stage contracts

Each stage reads from the DB, writes to the DB and is idempotent. Run any stage alone (`radar extract`, `radar cluster`, …) or the whole thing (`radar run`). Every stage run is logged in `runs`, with stats.

## Clustering

1. Each problem carries a brand-free `pattern` (≤12 words, no company or country names), so "Kuda locked my account" and "PalmPay froze my account" read the same.
2. Embed `pattern | who_suffers | sector` with bge-small (384-d, L2-normalised).
3. **Average-linkage agglomerative clustering** on cosine distance: groups merge while the average similarity between their members stays ≥ `cluster.similarity` (0.75).
4. Problems that stay alone still surface when severity ≥ 4. One severe complaint is worth seeing.
5. **Identity:** each new group takes the id of the previous cluster with the highest Jaccard overlap (≥ 0.3); otherwise it gets a new content-hash id.
6. **Edges:** cosine between centroids ≥ `edge_similarity`. A local cluster linked to a global-tier cluster inherits a 0.7 global signal and can become a bridge.

### Why not HDBSCAN (what the first live runs showed)

The first version used HDBSCAN. On the first real run (78 problems) it either labelled almost everything as noise (74/78) or, with a looser radius, merged 28 unrelated AI problems into one blob, and at some settings it crashed inside scikit-learn. Average linkage was tested at thresholds 0.72 / 0.75 / 0.78 on the same data: 0.75 produced 15 coherent groups (e.g. six "account locked without explanation, support never responds" complaints across different banking apps) with no mixed groups worth worrying about, so it became the default.

## LLM call design (lessons from the first live runs)

- Claude Haiku 5.5 thinks by default and thinking counts toward `max_tokens`. With a 700-token cap, 53 of 300 answers were cut off mid-JSON. Now: `output_config.effort = "low"`, a generous `max_tokens`, and **structured outputs** (`output_config.format` with a JSON schema). Broken answers dropped from 53/300 to 1/300 and problems found rose from 26 to 78 on the same items, at ~$0.12 per 300 items.
- Current Claude models reject `temperature`; a 400 like that is treated as fatal so the run stops after one call instead of failing 300 times, and the workflow goes red.
- Unparseable answers are stored with the raw text for debugging, then retried on the next run.
- The response cache key includes the schema and a request revision, so changing the request shape never replays stale answers.

## Failure modes and handling

| Failure | Handling |
|---|---|
| Feed 404 / layout change | Recorded in `source_health`; after 3 failures the state is "failing"; the run continues |
| JS-rendered page returns no text | `page` fetcher errors on very short text; switch the source to RSS or `html_index` |
| LLM returns invalid JSON | `parse_json` recovers fenced or partial JSON; on failure it stores `has_problem=false` plus the raw text for debugging |
| Budget reached | `BudgetExceeded` stops extraction cleanly; the remaining items are processed tomorrow |
| Rate limits (429) | Exponential backoff in both the HTTP and LLM clients |

## Scaling path

- **More sources (500+):** move fetch to async httpx, and shard by tier across matrix jobs.
- **More items:** Postgres + pgvector, then incremental clustering (assign new points to the nearest centroid daily, full HDBSCAN weekly).
- **Multi-user:** add auth plus per-user boards; the static export becomes a small API (FastAPI) reading the same tables.
