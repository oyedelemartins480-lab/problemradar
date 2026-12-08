"""Stage 6: one-page Problem Brief per top cluster. Regenerated only when the
cluster's members change, so it costs almost nothing day to day."""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, insert, select

from . import db
from .config import load_sources, prompt
from .llm import BudgetExceeded, CachedLLM, model_for, parse_json
from .text import sha256

log = logging.getLogger(__name__)
PROMPT_VERSION = "v1"


class Brief(BaseModel):
    title: str
    problem: str
    who_suffers: str = ""
    why_now: str = ""
    global_signal: str = ""
    local_gap: str = ""
    mvp: str = ""
    validation_questions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        **{k: {"type": "string"} for k in ("title", "problem", "who_suffers", "why_now", "global_signal",
                                           "local_gap", "mvp")},
        "validation_questions": {"type": "array", "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "problem", "who_suffers", "why_now", "global_signal", "local_gap", "mvp",
                 "validation_questions", "risks"],
    "additionalProperties": False,
}


def cluster_evidence(cluster_id: str) -> list[dict]:
    e, i, cm = db.extractions, db.items, db.cluster_members
    q = (select(e.c.id, e.c.problem_statement, e.c.who_suffers, e.c.evidence_quote, e.c.why_now, e.c.region,
                e.c.existing_solutions, e.c.severity, i.c.source_id, i.c.title, i.c.url)
         .join(cm, cm.c.extraction_id == e.c.id).join(i, i.c.id == e.c.item_id)
         .where(cm.c.cluster_id == cluster_id).order_by(e.c.severity.desc().nullslast()))
    with db.engine().connect() as conn:
        return [dict(r) for r in conn.execute(q).mappings()]


def _user_message(evidence: list[dict], sources: dict) -> str:
    lines = []
    for ev in evidence[:12]:
        s = sources.get(ev["source_id"])
        lines.append(
            f"- PROBLEM: {ev['problem_statement']}\n  WHO: {ev['who_suffers']}\n"
            f"  SOURCE: {s.name if s else ev['source_id']} (tier={s.tier if s else '?'}, region={ev['region']})\n"
            f"  QUOTE: {ev['evidence_quote'] or '-'}\n  WHY NOW: {ev['why_now'] or '-'}\n"
            f"  EXISTING: {', '.join(ev['existing_solutions'] or []) or '-'}")
    return "GROUPED EVIDENCE:\n" + "\n".join(lines)


def generate_briefs(llm: CachedLLM, top_n: int = 25) -> dict:
    sources = {s.id: s for s in load_sources(include_disabled=True)}
    model = model_for("brief")
    with db.engine().connect() as conn:
        top = conn.execute(select(db.clusters.c.id).where(db.clusters.c.active.is_(True))
                           .order_by(db.clusters.c.score.desc()).limit(top_n)).scalars().all()
        existing = {r["cluster_id"]: r["member_signature"] for r in
                    conn.execute(select(db.briefs.c.cluster_id, db.briefs.c.member_signature)).mappings()}
    made = skipped = 0
    for cid in top:
        evidence = cluster_evidence(cid)
        signature = sha256(",".join(str(e["id"]) for e in sorted(evidence, key=lambda x: x["id"])))
        if existing.get(cid) == signature:
            skipped += 1
            continue
        try:
            resp = llm.complete(system=prompt(f"brief_{PROMPT_VERSION}"), user=_user_message(evidence, sources),
                                model=model, purpose="brief", schema=BRIEF_SCHEMA)
            brief = Brief.model_validate(parse_json(resp.text))
        except BudgetExceeded as exc:
            log.warning("%s - remaining briefs wait", exc)
            break
        except (ValueError, ValidationError) as exc:
            log.warning("brief for %s invalid: %s", cid, exc)
            continue
        with db.engine().begin() as conn:
            conn.execute(delete(db.briefs).where(db.briefs.c.cluster_id == cid))
            conn.execute(insert(db.briefs).values(cluster_id=cid, member_signature=signature,
                                                  prompt_version=PROMPT_VERSION, model=model,
                                                  body=brief.model_dump(), created_at=db.utcnow()))
        made += 1
    log.info("briefs: %d new, %d unchanged", made, skipped)
    return {"generated": made, "unchanged": skipped}
