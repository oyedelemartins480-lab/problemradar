"""Stage 4: group near-duplicate problems into clusters with stable identities,
and link related clusters into a graph."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import timedelta

import numpy as np
from sqlalchemy import and_, delete, insert, select, update

from . import db
from .config import load_sources, settings, stored_prompt_version
from .embed import from_blob, get_embedder, to_blob
from .text import sha256

log = logging.getLogger(__name__)


def load_problems(embedder_name: str, window_days: int) -> list[dict]:
    e, i, emb = db.extractions, db.items, db.embeddings
    since = db.utcnow() - timedelta(days=window_days)
    q = (select(e.c.id, e.c.problem_statement, e.c.who_suffers, e.c.sector, e.c.region, e.c.severity,
                e.c.buildability, e.c.why_now, e.c.existing_solutions, e.c.evidence_quote, e.c.confidence,
                i.c.source_id, i.c.url, i.c.title, i.c.published_at, i.c.fetched_at, emb.c.vector)
         .join(i, i.c.id == e.c.item_id)
         .join(emb, and_(emb.c.extraction_id == e.c.id, emb.c.model == embedder_name))
         .where(e.c.has_problem.is_(True), i.c.fetched_at >= since,
                # Only the active prompt's extractions, so one item never appears twice.
                e.c.prompt_version == stored_prompt_version()))
    with db.engine().connect() as conn:
        return [dict(r) for r in conn.execute(q).mappings()]


def group(vectors: np.ndarray, similarity: float) -> np.ndarray:
    """Average-linkage agglomerative clustering on cosine distance.

    Two groups merge only while the AVERAGE similarity between their members stays
    >= `similarity`. Chosen over HDBSCAN after testing on real data (2026-12-08):
    with tens of short problem statements HDBSCAN either left everything as noise or
    merged unrelated problems into one blob; average linkage gave coherent groups and
    is deterministic. Returns -1 for items that stay alone."""
    n = len(vectors)
    if n < 2:
        return np.full(n, -1)
    from sklearn.cluster import AgglomerativeClustering

    labels = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                     distance_threshold=1 - similarity).fit_predict(vectors)
    counts = np.bincount(labels)
    return np.where(counts[labels] > 1, labels, -1)


def _jaccard(a: set[int], b: set[int]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _previous_memberships() -> dict[str, set[int]]:
    with db.engine().connect() as conn:
        rows = conn.execute(select(db.cluster_members.c.cluster_id, db.cluster_members.c.extraction_id)).all()
    out: dict[str, set[int]] = defaultdict(set)
    for cid, eid in rows:
        out[cid].add(eid)
    return out


def assign_ids(groups: list[set[int]], previous: dict[str, set[int]], threshold: float) -> list[str]:
    """Reuse a previous cluster id when membership overlaps enough, so your board
    status and score history survive re-clustering."""
    taken: set[str] = set()
    ids: list[str] = []
    order = sorted(range(len(groups)), key=lambda k: -len(groups[k]))
    result: dict[int, str] = {}
    for k in order:
        g = groups[k]
        best, best_j = None, threshold
        for cid, members in previous.items():
            if cid in taken:
                continue
            j = _jaccard(g, members)
            if j >= best_j:
                best, best_j = cid, j
        if best is None:
            best = sha256(",".join(map(str, sorted(g))))[:10]
            while best in taken:
                best = sha256(best)[:10]
        taken.add(best)
        result[k] = best
    for k in range(len(groups)):
        ids.append(result[k])
    return ids


def run_clustering(embedder=None) -> dict:  # noqa: ANN001
    cfg = settings()
    embedder = embedder or get_embedder()
    rows = load_problems(embedder.name, int(cfg.get("cluster.window_days", 60)))
    if not rows:
        log.info("cluster: nothing to cluster")
        return {"problems": 0, "clusters": 0, "edges": 0}

    sources = {s.id: s for s in load_sources(include_disabled=True)}
    vecs = np.stack([from_blob(r["vector"]) for r in rows])
    # Hash embeddings (offline/test mode) are much noisier than real ones, so they get a looser bar.
    sim_key = "cluster.hash_similarity" if embedder.name.startswith("hash") else "cluster.similarity"
    labels = group(vecs, float(cfg.get(sim_key, 0.75)))

    buckets: dict[int, list[int]] = defaultdict(list)
    singleton_min = int(cfg.get("cluster.singleton_min_severity", 4))
    next_label = int(labels.max()) + 1 if len(labels) else 0
    for idx, lab in enumerate(labels):
        if lab == -1:
            if (rows[idx]["severity"] or 0) >= singleton_min:
                buckets[next_label].append(idx)
                next_label += 1
            continue
        buckets[int(lab)].append(idx)

    groups_idx = list(buckets.values())
    groups = [{rows[i]["id"] for i in g} for g in groups_idx]
    ids = assign_ids(groups, _previous_memberships(), float(cfg.get("cluster.identity_jaccard", 0.3)))

    now = db.utcnow()
    cluster_rows, member_rows, centroids = [], [], {}
    for cid, idxs in zip(ids, groups_idx, strict=False):
        members = [rows[i] for i in idxs]
        centroid = vecs[idxs].mean(axis=0)
        centroid /= (np.linalg.norm(centroid) or 1.0)
        centroids[cid] = centroid
        rep = members[int(np.argmax(vecs[idxs] @ centroid))]
        sectors = [m["sector"] for m in members if m["sector"]]
        dates = [m["published_at"] or m["fetched_at"] for m in members]
        global_tiers = set(cfg.get("scoring.global_tiers", []))
        local_regions = set(cfg.get("scoring.local_regions", []))
        has_global = any(sources.get(m["source_id"]) and sources[m["source_id"]].tier in global_tiers for m in members)
        has_local = any(m["region"] in local_regions for m in members)
        cluster_rows.append(dict(
            id=cid, title=rep["problem_statement"], sector=max(set(sectors), key=sectors.count) if sectors else "other",
            size=len(members), source_count=len({m["source_id"] for m in members}),
            first_seen=min(dates), last_seen=max(dates), is_bridge=has_global and has_local,
            active=True, centroid=to_blob(centroid), updated_at=now, score=0.0,
        ))
        member_rows += [{"cluster_id": cid, "extraction_id": m["id"]} for m in members]

    # Graph edges: related-but-distinct problems (e.g. a YC request and a Lagos complaint).
    threshold = float(cfg.get("cluster.edge_similarity", 0.72))
    keys = list(centroids)
    edges = []
    if len(keys) > 1:
        mat = np.stack([centroids[k] for k in keys])
        sims = mat @ mat.T
        for a in range(len(keys)):
            for b in range(a + 1, len(keys)):
                if sims[a, b] >= threshold:
                    edges.append({"a": keys[a], "b": keys[b], "similarity": float(round(sims[a, b], 4))})

    with db.engine().begin() as conn:
        conn.execute(update(db.clusters).values(active=False))
        conn.execute(delete(db.cluster_members))
        conn.execute(delete(db.cluster_edges))
        existing = {r[0] for r in conn.execute(select(db.clusters.c.id).where(db.clusters.c.id.in_(ids)))}
        for row in cluster_rows:
            if row["id"] in existing:
                conn.execute(update(db.clusters).where(db.clusters.c.id == row["id"]).values(**row))
            else:
                conn.execute(insert(db.clusters).values(**row))
        if member_rows:
            conn.execute(insert(db.cluster_members), member_rows)
        if edges:
            conn.execute(insert(db.cluster_edges), edges)
    stats = {"problems": len(rows), "clusters": len(cluster_rows), "edges": len(edges),
             "noise": int((labels == -1).sum())}
    log.info("cluster: %s", stats)
    return stats
