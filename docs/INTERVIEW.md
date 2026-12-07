# Talking about ProblemRadar (resume + interviews)

Fill in the brackets with **your real numbers** once the system has run for a few weeks. Never quote the demo or synthetic-label numbers.

## Resume bullet (pick one)

- Built **ProblemRadar**, a daily pipeline that ingests [N] items/day from 48 sources (YC, AI labs, big-tech engineering blogs, African regulators, app reviews), extracts problems with LLMs at **[X]% precision on [N] hand-labelled items**, and clusters them with embeddings + HDBSCAN. Runs on $0 infrastructure with a $0.50/day LLM budget cap.
- Designed an LLM evaluation harness (precision/recall/F1 per prompt × model) that raised problem-extraction precision from [A]% to [B]% by moving to structured output with few-shot examples.

## The 2-minute story (STAR)

- **Situation:** I was finding startup problems by reading blogs one by one. It was slow, and I only saw what I happened to read.
- **Task:** Automate it across global and African sources, and make the output trustworthy enough to act on.
- **Action:** I built a 7-stage batch pipeline. The parts I'm proudest of: (1) the eval harness, because "I used an LLM" isn't engineering until you measure it; (2) stable cluster identities across daily re-clustering; (3) an explainable score instead of a black-box ranking; (4) running it on free infrastructure with a hard LLM budget.
- **Result:** [N] problems tracked, [N] validated with real users, [one shipped thing]. Weekly report read by [N] people.

## Questions to prepare for

| Question | Short answer |
|---|---|
| How do you know the LLM is right? | Hand-labelled set, precision/recall per prompt × model, error review on the Evals page. Low-confidence outputs are demoted. |
| Why HDBSCAN, not k-means? | The number of problems is unknown and changes daily; HDBSCAN finds density clusters and labels noise instead of forcing every point into a cluster. |
| How do clusters keep ids when you re-cluster? | Each new cluster takes the old id with the highest Jaccard member overlap (≥ 0.3). |
| What breaks most? | Sources. That's why health is first-class: isolated failures, a health page, a strict mode for CI. |
| How do you control cost? | Response cache keyed by content hash, a daily budget guard, briefs only regenerated when members change, cheap model for extraction and a stronger one only for briefs. |
| How would you scale to 10k sources? | Async fetch, sharded jobs, Postgres + pgvector, incremental nearest-centroid assignment daily with full re-clustering weekly. |
| What would you do differently? | (Answer honestly after running it: e.g. "start labelling on day one".) |
