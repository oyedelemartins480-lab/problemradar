"""Stage 2: turn raw items into structured, validated problem records."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import and_, insert, select

from . import db
from .config import load_sources, prompt, settings, stored_prompt_version
from .llm import BudgetExceeded, CachedLLM, FatalLLMError, model_for, parse_json
from .text import truncate

log = logging.getLogger(__name__)

SECTORS = ["fintech", "agritech", "health", "edtech", "devtools", "ai", "logistics", "gov",
           "commerce", "energy", "media", "other"]


class Extraction(BaseModel):
    has_problem: bool
    problem_statement: str | None = None
    pattern: str | None = None
    who_suffers: str | None = None
    sector: str = "other"
    region: Literal["global", "africa", "nigeria"] = "global"
    evidence_quote: str | None = None
    why_now: str | None = None
    existing_solutions: list[str] = Field(default_factory=list)
    severity: int | None = Field(default=None, ge=1, le=5)
    buildability: int | None = Field(default=None, ge=1, le=5)
    confidence: float = Field(default=0.5, ge=0, le=1)

    @field_validator("sector", mode="before")
    @classmethod
    def _sector(cls, v):  # noqa: ANN001
        v = (v or "other").strip().lower()
        return v if v in SECTORS else "other"

    @field_validator("region", mode="before")
    @classmethod
    def _region(cls, v):  # noqa: ANN001
        v = (v or "global").strip().lower()
        return v if v in ("global", "africa", "nigeria") else "global"

    @field_validator("severity", "buildability", mode="before")
    @classmethod
    def _clamp(cls, v):  # noqa: ANN001
        if v in (None, ""):
            return None
        return max(1, min(5, int(round(float(v)))))

    @field_validator("existing_solutions", mode="before")
    @classmethod
    def _list(cls, v):  # noqa: ANN001
        if v is None:
            return []
        return [str(x) for x in v] if isinstance(v, list) else [str(v)]

    def normalised(self, min_confidence: float) -> Extraction:
        """Enforce invariants the model sometimes breaks."""
        if self.has_problem and (not self.problem_statement or self.confidence < min_confidence):
            return self.model_copy(update={"has_problem": False})
        if not self.has_problem:
            return self.model_copy(update={"problem_statement": None, "pattern": None, "who_suffers": None,
                                           "evidence_quote": None, "severity": None, "buildability": None})
        return self


_NULL_STR = {"type": ["string", "null"]}
_NULL_INT = {"type": ["integer", "null"], "description": "1-5"}
# JSON schema enforced by providers that support structured outputs (Anthropic).
EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "has_problem": {"type": "boolean"},
        "problem_statement": _NULL_STR,
        "pattern": _NULL_STR,
        "who_suffers": _NULL_STR,
        "sector": {"type": "string", "enum": SECTORS},
        "region": {"type": "string", "enum": ["global", "africa", "nigeria"]},
        "evidence_quote": _NULL_STR,
        "why_now": _NULL_STR,
        "existing_solutions": {"type": "array", "items": {"type": "string"}},
        "severity": _NULL_INT,
        "buildability": _NULL_INT,
        "confidence": {"type": "number", "description": "0-1"},
    },
    "required": ["has_problem", "problem_statement", "pattern", "who_suffers", "sector", "region", "evidence_quote",
                 "why_now", "existing_solutions", "severity", "buildability", "confidence"],
    "additionalProperties": False,
}


@dataclass
class ExtractResult:
    extraction: Extraction
    tokens_in: int
    tokens_out: int
    cost_usd: float
    raw: dict


def build_user_message(title: str, content: str, source_name: str, tier: str, region: str) -> str:
    limit = int(settings().get("llm.max_input_chars", 12000))
    return (f"SOURCE: {source_name} (tier={tier}, region={region})\n"
            f"TITLE: {title}\n\nCONTENT:\n{truncate(content or title, limit)}")


def extract_one(llm: CachedLLM, *, title: str, content: str, source_name: str, tier: str, region: str,
                prompt_version: str, model: str) -> ExtractResult:
    system = prompt(f"extract_{prompt_version}")
    user = build_user_message(title, content, source_name, tier, region)
    resp = llm.complete(system=system, user=user, model=model, purpose="extract", schema=EXTRACTION_SCHEMA)
    try:
        raw = parse_json(resp.text)
        ext = Extraction.model_validate(raw)
    except (ValueError, ValidationError) as exc:
        log.warning("invalid extraction for %r: %s", title[:60], exc)
        raw = {"_error": str(exc)[:500], "_text": resp.text[:1000]}
        ext = Extraction(has_problem=False, confidence=0.0)
    ext = ext.normalised(float(settings().get("extract.min_confidence", 0.55)))
    return ExtractResult(ext, resp.tokens_in, resp.tokens_out, 0.0 if resp.cached else resp.cost_usd, raw)


def drop_invalid(prompt_version: str) -> int:
    """Delete extractions whose model output could not be parsed, so they are retried."""
    e = db.extractions
    with db.engine().begin() as conn:
        rows = conn.execute(select(e.c.id, e.c.raw).where(e.c.prompt_version == prompt_version,
                                                          e.c.has_problem.is_(False))).all()
        bad = [rid for rid, raw in rows if isinstance(raw, dict) and "_error" in raw]
        if bad:
            conn.execute(db.embeddings.delete().where(db.embeddings.c.extraction_id.in_(bad)))
            conn.execute(e.delete().where(e.c.id.in_(bad)))
    return len(bad)


def pending_items(prompt_version: str, limit: int) -> list[dict]:
    e, i = db.extractions, db.items
    q = (select(i).outerjoin(e, and_(e.c.item_id == i.c.id, e.c.prompt_version == prompt_version))
         .where(e.c.id.is_(None)).order_by(i.c.fetched_at.desc()).limit(limit))
    with db.engine().connect() as conn:
        return [dict(r) for r in conn.execute(q).mappings()]


def extract_pending(llm: CachedLLM, limit: int = 300, prompt_version: str | None = None,
                    model: str | None = None) -> dict:
    prompt_file = prompt_version or settings().get("extract.prompt_version", "v2")
    prompt_version = prompt_version or stored_prompt_version()
    model = model or model_for("extract")
    sources = {s.id: s for s in load_sources(include_disabled=True)}
    retried = drop_invalid(prompt_version)
    stats = {"retried_invalid": retried, "processed": 0, "problems": 0, "errors": 0, "cost_usd": 0.0,
             "stopped_on_budget": False}
    for item in pending_items(prompt_version, limit):
        src = sources.get(item["source_id"])
        if src is None:
            continue
        try:
            res = extract_one(llm, title=item["title"], content=item["content"], source_name=src.name,
                              tier=src.tier, region=src.region, prompt_version=prompt_file, model=model)
        except FatalLLMError as exc:
            log.error("%s - stopping extraction (fix the key/config and rerun)", exc)
            stats["fatal"] = str(exc)
            break
        except BudgetExceeded as exc:
            log.warning("%s - stopping extraction, remaining items wait for tomorrow", exc)
            stats["stopped_on_budget"] = True
            break
        except Exception as exc:  # noqa: BLE001
            log.warning("extraction failed for item %s: %s", item["id"], exc)
            stats["errors"] += 1
            continue
        ext = res.extraction
        # The source's own region wins when it is more specific than the model's guess.
        region = src.region if src.region in ("nigeria", "africa") and ext.region == "global" else ext.region
        with db.engine().begin() as conn:
            conn.execute(insert(db.extractions).values(
                item_id=item["id"], prompt_version=prompt_version, model=model, has_problem=ext.has_problem,
                problem_statement=ext.problem_statement, pattern=ext.pattern, who_suffers=ext.who_suffers,
                sector=ext.sector,
                region=region, evidence_quote=ext.evidence_quote, why_now=ext.why_now,
                existing_solutions=ext.existing_solutions, severity=ext.severity, buildability=ext.buildability,
                confidence=ext.confidence, raw=res.raw, tokens_in=res.tokens_in, tokens_out=res.tokens_out,
                cost_usd=res.cost_usd, created_at=db.utcnow()))
        stats["processed"] += 1
        stats["problems"] += int(ext.has_problem)
        stats["cost_usd"] += res.cost_usd
    stats["cost_usd"] = round(stats["cost_usd"], 5)
    log.info("extract: %s", stats)
    return stats
