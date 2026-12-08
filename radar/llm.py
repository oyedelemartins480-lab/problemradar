"""LLM client: OpenRouter (OpenAI-compatible) with a response cache, a daily
budget guard, cost logging and a deterministic FakeLLM for tests/offline runs."""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx
from sqlalchemy import func, insert, select

from . import db
from .config import settings
from .text import sha256

# Bump when the request shape changes, so cached answers from the old shape are not reused.
REQUEST_REV = "2"


class BudgetExceeded(RuntimeError):
    pass


class FatalLLMError(BudgetExceeded):
    """Bad key, no credits or no access: retrying other items will fail the same way, so the stage stops."""


@dataclass
class LLMResponse:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    cached: bool = False


class LLM(Protocol):
    def complete(self, *, system: str, user: str, model: str, purpose: str,
                 schema: dict | None = None) -> LLMResponse: ...


def price(model: str, tokens_in: int, tokens_out: int) -> float:
    table = settings().get("llm.pricing", {}) or {}
    p = table.get(model, {"input": 0.0, "output": 0.0})
    return tokens_in / 1e6 * p["input"] + tokens_out / 1e6 * p["output"]


def spent_today() -> float:
    day = db.utcnow().strftime("%Y-%m-%d")
    with db.engine().connect() as conn:
        val = conn.execute(select(func.coalesce(func.sum(db.llm_spend.c.cost_usd), 0.0))
                           .where(db.llm_spend.c.day == day)).scalar()
    return float(val or 0.0)


def _log_spend(purpose: str, model: str, r: LLMResponse) -> None:
    with db.engine().begin() as conn:
        conn.execute(insert(db.llm_spend).values(day=db.utcnow().strftime("%Y-%m-%d"), purpose=purpose,
                                                 model=model, tokens_in=r.tokens_in, tokens_out=r.tokens_out,
                                                 cost_usd=r.cost_usd))


class CachedLLM:
    """Wraps any backend. Identical (model, system, user) never costs twice."""

    def __init__(self, backend: LLM, budget_usd: float | None = None):
        self.backend = backend
        self.budget = budget_usd if budget_usd is not None else float(settings().get("llm.daily_budget_usd", 0.5))

    def complete(self, *, system: str, user: str, model: str, purpose: str,
                 schema: dict | None = None) -> LLMResponse:
        sig = json.dumps(schema, sort_keys=True) if schema else ""
        key = sha256(f"{model}\x00{system}\x00{user}\x00{sig}\x00{REQUEST_REV}")
        with db.engine().connect() as conn:
            row = conn.execute(select(db.llm_cache).where(db.llm_cache.c.key == key)).mappings().first()
        if row:
            return LLMResponse(text=row["response"], tokens_in=row["tokens_in"], tokens_out=row["tokens_out"],
                               cached=True)
        if spent_today() >= self.budget:
            raise BudgetExceeded(f"daily LLM budget ${self.budget:.2f} reached")
        resp = self.backend.complete(system=system, user=user, model=model, purpose=purpose, schema=schema)
        with db.engine().begin() as conn:
            conn.execute(insert(db.llm_cache).values(key=key, response=resp.text, tokens_in=resp.tokens_in,
                                                     tokens_out=resp.tokens_out, created_at=db.utcnow()))
        _log_spend(purpose, model, resp)
        return resp


def provider() -> str:
    """Which LLM backend to use: explicit setting, else whichever key is present."""
    chosen = (os.environ.get("RADAR_LLM_PROVIDER") or settings().get("llm.provider", "auto")).lower()
    if chosen != "auto":
        return chosen
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "openrouter"


def model_for(purpose: str) -> str:
    """purpose: 'extract' or 'brief'."""
    if settings().raw.get("_fake"):
        return "keyword-baseline"
    return settings().get(f"llm.models.{provider()}.{purpose}")


class AnthropicLLM:
    """Claude via the Messages API. JSON is requested in the prompt and recovered
    with parse_json; Pydantic validation downstream catches anything malformed."""

    VERSION = "2023-06-01"

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set (use --fake to run without an LLM)")
        self.base_url = base_url or settings().get("llm.base_urls.anthropic")
        self.client = httpx.Client(timeout=float(settings().get("llm.timeout_s", 60)))

    def complete(self, *, system: str, user: str, model: str, purpose: str,
                 schema: dict | None = None) -> LLMResponse:
        # Haiku 5.5 thinks by default and thinking counts toward max_tokens, so leave generous room
        # (you pay only for tokens used). Low effort: these are simple classification/summary jobs.
        # No `temperature`: current Claude models reject it.
        output_config: dict = {"effort": "low"}
        if schema:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        body = {
            "model": model,
            "max_tokens": 8000 if purpose == "brief" else 4000,
            "system": system + "\n\nRespond with the JSON object only: no prose, no code fences.",
            "messages": [{"role": "user", "content": user}],
            "output_config": output_config,
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": self.VERSION, "content-type": "application/json"}
        for attempt in range(4):
            resp = self.client.post(f"{self.base_url}/messages", json=body, headers=headers)
            if resp.status_code in (429, 500, 502, 503, 529) and attempt < 3:
                time.sleep(2 ** attempt * 2)
                continue
            if resp.status_code >= 400:
                # Surface Anthropic's own message (e.g. "credit balance is too low") instead of a bare status.
                try:
                    msg = resp.json().get("error", {}).get("message", resp.text)
                except ValueError:
                    msg = resp.text
                err = FatalLLMError if resp.status_code in (400, 401, 403) else RuntimeError
                raise err(f"Anthropic API {resp.status_code}: {msg[:300]}")
            data = resp.json()
            usage = data.get("usage") or {}
            tin, tout = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            if data.get("stop_reason") == "max_tokens":
                raise RuntimeError(f"Anthropic: answer cut off at max_tokens ({tout} output tokens)")
            return LLMResponse(text=text, tokens_in=tin, tokens_out=tout, cost_usd=price(model, tin, tout))
        raise RuntimeError("Anthropic: retries exhausted")


class OpenRouterLLM:
    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set (use --fake to run without an LLM)")
        self.base_url = base_url or settings().get("llm.base_urls.openrouter")
        self.client = httpx.Client(timeout=float(settings().get("llm.timeout_s", 60)))

    def complete(self, *, system: str, user: str, model: str, purpose: str,
                 schema: dict | None = None) -> LLMResponse:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "X-Title": "ProblemRadar"}
        for attempt in range(4):
            resp = self.client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
            if resp.status_code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(2 ** attempt * 2)
                continue
            resp.raise_for_status()
            data = resp.json()
            usage = data.get("usage") or {}
            tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
            return LLMResponse(text=data["choices"][0]["message"]["content"] or "", tokens_in=tin,
                               tokens_out=tout, cost_usd=price(model, tin, tout))
        raise RuntimeError("OpenRouter: retries exhausted")


class FakeLLM:
    """Keyword-based stand-in so the full pipeline, tests and the demo run with
    no API key. It is deliberately simple; real quality comes from the eval loop."""

    PAIN = re.compile(r"\b(struggl\w*|frustrat\w*|can't|cannot|no way to|hard to|painful|broken|fail\w*|"
                      r"delay\w*|expensive|scam\w*|fraud|outage|complain\w*|lack of|need\w* a|wish there|"
                      r"manual(ly)?|waste\w*|stuck|requests? for startups|we want to fund)\b", re.I)
    SECTORS = {
        "fintech": r"payment|bank|transfer|wallet|fintech|loan|remittance|naira|card|pos\b",
        "agritech": r"farm|agri|crop|harvest|food supply",
        "health": r"health|hospital|clinic|drug|patient",
        "edtech": r"student|school|universit|learn|exam",
        "devtools": r"developer|api|debug|deploy|code|engineer",
        "ai": r"\bai\b|llm|model|agent|automation",
        "logistics": r"deliver|logistic|shipping|transport",
        "gov": r"government|regulat|policy|circular|cbn|compliance",
    }

    def complete(self, *, system: str, user: str, model: str, purpose: str,
                 schema: dict | None = None) -> LLMResponse:
        if purpose == "brief":
            return LLMResponse(text=json.dumps(self._brief(user)))
        body = user.split("CONTENT:", 1)[-1]
        hits = self.PAIN.findall(body)
        sector = next((s for s, pat in self.SECTORS.items() if re.search(pat, body, re.I)), "other")
        title = re.search(r"TITLE:\s*(.+)", user)
        title_text = title.group(1).strip() if title else "Untitled"
        sentence = next((s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if self.PAIN.search(s)), "")
        has = len(hits) >= 1
        out = {
            "has_problem": has,
            "problem_statement": (f"{title_text}: {sentence}"[:240] if has else None),
            "pattern": (sentence[:90] if has else None),
            "who_suffers": "users described in the source" if has else None,
            "sector": sector,
            "region": "africa" if re.search(r"nigeria|lagos|africa|naira|kenya|ghana", body, re.I) else "global",
            "evidence_quote": sentence[:200] if has else None,
            "why_now": None,
            "existing_solutions": [],
            "severity": min(5, 1 + len(hits)) if has else None,
            "buildability": 3 if has else None,
            "confidence": min(0.95, 0.5 + 0.15 * len(hits)) if has else 0.8,
        }
        return LLMResponse(text=json.dumps(out), tokens_in=len(user) // 4, tokens_out=120)

    @staticmethod
    def _brief(user: str) -> dict:
        problems = re.findall(r"- PROBLEM:\s*(.+)", user)
        head = problems[0] if problems else "Recurring problem"
        return {
            "title": head[:80],
            "problem": head,
            "who_suffers": "See evidence",
            "why_now": "Multiple independent sources raised this recently.",
            "global_signal": "Detected from source tiers.",
            "local_gap": "Unknown - validate by talking to 3 affected people.",
            "mvp": "A 2-week prototype that removes the single most painful manual step.",
            "validation_questions": ["How do you handle this today?", "What does it cost you when it fails?",
                                     "Would you pay to make it go away?"],
            "risks": ["Problem may be niche", "Incumbents may already be fixing it"],
        }


def get_llm(fake: bool = False) -> CachedLLM:
    if fake:
        settings().raw["_fake"] = True
        return CachedLLM(FakeLLM())
    return CachedLLM(AnthropicLLM() if provider() == "anthropic" else OpenRouterLLM())


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in ``` fences or add prose. Recover the object."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise
