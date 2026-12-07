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

1. Embed `problem_statement | who_suffers | sector` with bge-small (384-d, L2-normalised).
2. HDBSCAN (euclidean on unit vectors ≈ cosine), `min_cluster_size=2`, `cluster_selection_epsilon` set in config. No k to guess.
3. Noise points with severity ≥ 4 still surface as singletons. One severe complaint is worth seeing.
4. **Identity:** each new group takes the id of the previous cluster with the highest Jaccard overlap (≥ 0.3); otherwise it gets a new content-hash id.
5. **Edges:** cosine between centroids ≥ `edge_similarity`. A local cluster linked to a global-tier cluster inherits a 0.7 global signal and can become a bridge.

Tuning: real bge cosine values run high (0.6–0.9). Start with `epsilon: 0.35` and `edge_similarity: 0.80`, then adjust after looking at a week of real clusters.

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
