"""Stage 5: explainable opportunity score (0-100) for every active cluster.

score = 100 * sum(weight_k * component_k) / sum(weight_k)
Every component is in [0, 1] and stored in score_breakdown, so the UI can show
exactly why a problem ranks where it does. No black-box numbers."""
from __future__ import annotations

import logging
import math
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import delete, insert, select, update

from . import db
from .config import load_sources, settings

log = logging.getLogger(__name__)

EXPLAIN = {
    "severity": "How badly it hurts (avg 1-5 from extraction)",
    "frequency": "How many independent sources mention it",
    "trend": "Mentions in the last 7 days vs the weeks before",
    "global_signal": "Backed by global VC / AI-lab sources (directly or via a linked cluster)",
    "local_gap": "Shows up in African/Nigerian sources with no local solution named",
    "buildability": "Can a 2-4 person student team ship an MVP in 4 weeks (avg 1-5)",
}


def components(members: list[dict], src_tier: dict[str, str], src_weight: dict[str, float],
               linked_global: bool, now) -> dict[str, float]:  # noqa: ANN001
    cfg = settings()
    global_tiers = set(cfg.get("scoring.global_tiers", []))
    local_regions = set(cfg.get("scoring.local_regions", []))

    sev = [m["severity"] for m in members if m["severity"]]
    bld = [m["buildability"] for m in members if m["buildability"]]
    n_sources = len({m["source_id"] for m in members})
    trust = sum(src_weight.get(m["source_id"], 1.0) for m in members) / len(members)

    dates = [m["published_at"] or m["fetched_at"] for m in members]
    recent = sum(d >= now - timedelta(days=7) for d in dates)
    older = sum(now - timedelta(days=37) <= d < now - timedelta(days=7) for d in dates)
    older_weekly = older / 4.3
    ratio = (recent + 0.5) / (older_weekly + 0.5)
    trend = max(0.0, min(1.0, 0.5 + math.log2(ratio) / 4))  # 1.0 = ~4x growth, 0.5 = flat

    direct_global = any(src_tier.get(m["source_id"]) in global_tiers for m in members)
    why_now = any(m.get("why_now") for m in members)
    global_signal = 1.0 if direct_global else (0.7 if linked_global else (0.3 if why_now else 0.0))

    local = [m for m in members if m["region"] in local_regions]
    if not local:
        local_gap = 0.0
    else:
        named = any(m.get("existing_solutions") for m in local)
        local_gap = 0.55 if named else 1.0

    return {
        "severity": (sum(sev) / len(sev) / 5) if sev else 0.4,
        "frequency": min(1.0, math.log2(1 + n_sources) / math.log2(1 + 5)) * min(1.2, trust) / 1.2,
        "trend": trend,
        "global_signal": global_signal,
        "local_gap": local_gap,
        "buildability": (sum(bld) / len(bld) / 5) if bld else 0.5,
    }


def total(comp: dict[str, float]) -> tuple[float, dict]:
    weights = settings().get("scoring.weights", {}) or {}
    wsum = sum(weights.get(k, 1.0) for k in comp)
    contributions = {k: 100 * weights.get(k, 1.0) * v / wsum for k, v in comp.items()}
    breakdown = {k: {"value": round(comp[k], 3), "weight": weights.get(k, 1.0),
                     "points": round(contributions[k], 1), "explain": EXPLAIN[k]} for k in comp}
    return round(sum(contributions.values()), 1), breakdown


def run_scoring() -> dict:
    sources = load_sources(include_disabled=True)
    src_tier = {s.id: s.tier for s in sources}
    src_weight = {s.id: s.weight for s in sources}
    global_tiers = set(settings().get("scoring.global_tiers", []))
    e, i, cm, c = db.extractions, db.items, db.cluster_members, db.clusters
    with db.engine().connect() as conn:
        rows = conn.execute(
            select(cm.c.cluster_id, e.c.severity, e.c.buildability, e.c.region, e.c.why_now,
                   e.c.existing_solutions, i.c.source_id, i.c.published_at, i.c.fetched_at)
            .join(e, e.c.id == cm.c.extraction_id).join(i, i.c.id == e.c.item_id)).mappings().all()
        edges = conn.execute(select(db.cluster_edges)).mappings().all()

    by_cluster: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_cluster[r["cluster_id"]].append(dict(r))
    directly_global = {cid for cid, ms in by_cluster.items()
                       if any(src_tier.get(m["source_id"]) in global_tiers for m in ms)}
    linked_global: set[str] = set()
    neighbours: dict[str, set[str]] = defaultdict(set)
    for ed in edges:
        neighbours[ed["a"]].add(ed["b"])
        neighbours[ed["b"]].add(ed["a"])
    for cid in by_cluster:
        if neighbours[cid] & directly_global:
            linked_global.add(cid)

    now = db.utcnow()
    day = now.strftime("%Y-%m-%d")
    scored = 0
    with db.engine().begin() as conn:
        for cid, members in by_cluster.items():
            comp = components(members, src_tier, src_weight, cid in linked_global, now)
            score, breakdown = total(comp)
            is_bridge_via_link = cid in linked_global and comp["local_gap"] > 0
            vals = {"score": score, "score_breakdown": breakdown}
            if is_bridge_via_link:
                vals["is_bridge"] = True
            conn.execute(update(c).where(c.c.id == cid).values(**vals))
            conn.execute(delete(db.score_history).where(db.score_history.c.cluster_id == cid,
                                                        db.score_history.c.day == day))
            conn.execute(insert(db.score_history).values(cluster_id=cid, day=day, score=score, size=len(members)))
            scored += 1
    log.info("scored %d clusters", scored)
    return {"scored": scored}
