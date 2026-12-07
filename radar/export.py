"""Stage 7: export everything the dashboard needs as static JSON (web/public/data).
Static export means free hosting on GitHub Pages and zero backend to maintain."""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select

from . import db
from .config import ROOT, load_sources, load_status, settings

log = logging.getLogger(__name__)
WEB_DATA = ROOT / "web" / "public" / "data"
EVAL_DIR = ROOT / "evals" / "results"


def _iso(d):  # noqa: ANN001, ANN202
    return d.isoformat() + "Z" if d else None


def build_snapshot() -> dict:
    sources = {s.id: s for s in load_sources(include_disabled=True)}
    statuses = load_status()
    e, i, cm, c = db.extractions, db.items, db.cluster_members, db.clusters
    with db.engine().connect() as conn:
        clusters = [dict(r) for r in conn.execute(select(c).where(c.c.active.is_(True))
                                                   .order_by(c.c.score.desc())).mappings()]
        members = conn.execute(
            select(cm.c.cluster_id, e.c.id, e.c.problem_statement, e.c.who_suffers, e.c.evidence_quote,
                   e.c.severity, e.c.region, e.c.why_now, e.c.existing_solutions, i.c.title, i.c.url,
                   i.c.source_id, i.c.published_at, i.c.fetched_at)
            .join(e, e.c.id == cm.c.extraction_id).join(i, i.c.id == e.c.item_id)).mappings().all()
        briefs = {r["cluster_id"]: r["body"] for r in conn.execute(select(db.briefs)).mappings()}
        edges = [dict(r) for r in conn.execute(select(db.cluster_edges)).mappings()]
        history = conn.execute(select(db.score_history).order_by(db.score_history.c.day)).mappings().all()
        health = {r["source_id"]: dict(r) for r in conn.execute(select(db.source_health)).mappings()}
        n_items = conn.execute(select(func.count()).select_from(i)).scalar()
        n_ext = conn.execute(select(func.count()).select_from(e)).scalar()
        n_prob = conn.execute(select(func.count()).select_from(e).where(e.c.has_problem.is_(True))).scalar()
        since = (db.utcnow() - timedelta(days=30)).strftime("%Y-%m-%d")
        spend = conn.execute(select(db.llm_spend.c.day, func.sum(db.llm_spend.c.cost_usd),
                                    func.sum(db.llm_spend.c.tokens_in + db.llm_spend.c.tokens_out))
                             .where(db.llm_spend.c.day >= since).group_by(db.llm_spend.c.day)
                             .order_by(db.llm_spend.c.day)).all()
        items_by_source = dict(conn.execute(select(i.c.source_id, func.count()).group_by(i.c.source_id)).all())

    ev_by_cluster: dict[str, list[dict]] = defaultdict(list)
    for m in members:
        s = sources.get(m["source_id"])
        ev_by_cluster[m["cluster_id"]].append({
            "problem": m["problem_statement"], "who": m["who_suffers"], "quote": m["evidence_quote"],
            "severity": m["severity"], "region": m["region"], "why_now": m["why_now"],
            "existing": m["existing_solutions"] or [], "title": m["title"], "url": m["url"],
            "source": {"id": m["source_id"], "name": s.name if s else m["source_id"],
                       "tier": s.tier if s else None},
            "date": _iso(m["published_at"] or m["fetched_at"]),
        })
    hist_by_cluster: dict[str, list] = defaultdict(list)
    for h in history:
        hist_by_cluster[h["cluster_id"]].append({"day": h["day"], "score": h["score"], "size": h["size"]})

    out_clusters = []
    for cl in clusters:
        ev = sorted(ev_by_cluster.get(cl["id"], []), key=lambda x: (-(x["severity"] or 0), x["date"] or ""))
        brief = briefs.get(cl["id"])
        st = statuses.get(cl["id"], {})
        out_clusters.append({
            "id": cl["id"], "title": (brief or {}).get("title") or cl["title"], "statement": cl["title"],
            "sector": cl["sector"], "score": cl["score"], "breakdown": cl["score_breakdown"] or {},
            "size": cl["size"], "source_count": cl["source_count"], "is_bridge": bool(cl["is_bridge"]),
            "first_seen": _iso(cl["first_seen"]), "last_seen": _iso(cl["last_seen"]),
            "regions": sorted({x["region"] for x in ev if x["region"]}),
            "tiers": sorted({x["source"]["tier"] for x in ev if x["source"]["tier"]}),
            "brief": brief, "evidence": ev, "history": hist_by_cluster.get(cl["id"], []),
            "status": st.get("stage", "spotted"), "status_note": st.get("note"),
        })

    out_sources = []
    for s in sources.values():
        h = health.get(s.id, {})
        fails = h.get("consecutive_failures", 0) or 0
        state = ("disabled" if not s.enabled else "never_run" if not h.get("last_attempt") else
                 "failing" if fails >= 3 else "degraded" if fails > 0 else "healthy")
        out_sources.append({
            "id": s.id, "name": s.name, "type": s.type, "tier": s.tier, "region": s.region, "url": s.url,
            "weight": s.weight, "verify": s.verify, "state": state, "consecutive_failures": fails,
            "last_ok": _iso(h.get("last_ok")), "last_attempt": _iso(h.get("last_attempt")),
            "last_error": h.get("last_error"), "last_item_count": h.get("last_item_count", 0),
            "items_total": items_by_source.get(s.id, 0),
        })

    evals = []
    if EVAL_DIR.exists():
        for f in sorted(EVAL_DIR.glob("*.json")):
            try:
                evals.append(json.loads(f.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue

    return {
        "generated_at": _iso(db.utcnow()),
        "site": {"title": settings().get("site.title"), "tagline": settings().get("site.tagline")},
        "demo": bool(settings().get("demo", False)),
        "stats": {
            "items": n_items, "extractions": n_ext, "problems": n_prob, "clusters": len(out_clusters),
            "bridges": sum(1 for x in out_clusters if x["is_bridge"]),
            "sources_total": len(out_sources),
            "sources_healthy": sum(1 for s in out_sources if s["state"] == "healthy"),
            "spend_30d_usd": round(sum(float(r[1] or 0) for r in spend), 4),
        },
        "spend": [{"day": r[0], "usd": round(float(r[1] or 0), 5), "tokens": int(r[2] or 0)} for r in spend],
        "clusters": out_clusters,
        "edges": edges,
        "sources": sorted(out_sources, key=lambda s: (s["state"] != "failing", s["tier"], s["name"])),
        "evals": evals,
    }


def write_snapshot(path: Path | None = None) -> Path:
    snap = build_snapshot()
    path = path or WEB_DATA / "snapshot.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    log.info("exported %d clusters to %s", len(snap["clusters"]), path)
    return path
