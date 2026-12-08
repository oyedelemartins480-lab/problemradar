"""Storage layer. SQLAlchemy Core so the same code runs on SQLite (local, free)
and Postgres (Supabase / Neon) just by changing DATABASE_URL."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine

from .config import DATA_DIR, database_url

metadata = MetaData()


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


source_health = Table(
    "source_health", metadata,
    Column("source_id", String(80), primary_key=True),
    Column("last_attempt", DateTime),
    Column("last_ok", DateTime),
    Column("last_error", Text),
    Column("consecutive_failures", Integer, nullable=False, default=0),
    Column("last_item_count", Integer, nullable=False, default=0),
    Column("total_items", Integer, nullable=False, default=0),
    Column("etag", String(255)),
    Column("last_modified", String(255)),
    Column("content_hash", String(64)),  # for `page` sources: only re-extract on change
)

items = Table(
    "items", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source_id", String(80), nullable=False, index=True),
    Column("url", Text, nullable=False),
    Column("url_hash", String(64), nullable=False, unique=True),
    Column("title", Text, nullable=False),
    Column("content", Text, nullable=False, default=""),
    Column("content_hash", String(64), nullable=False, index=True),
    Column("published_at", DateTime, index=True),
    Column("fetched_at", DateTime, nullable=False, default=utcnow),
)

extractions = Table(
    "extractions", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("item_id", Integer, ForeignKey("items.id"), nullable=False, index=True),
    Column("prompt_version", String(20), nullable=False),
    Column("model", String(120), nullable=False),
    Column("has_problem", Boolean, nullable=False),
    Column("problem_statement", Text),
    Column("pattern", Text),
    Column("who_suffers", Text),
    Column("sector", String(40), index=True),
    Column("region", String(20)),
    Column("evidence_quote", Text),
    Column("why_now", Text),
    Column("existing_solutions", JSON),
    Column("severity", Integer),
    Column("buildability", Integer),
    Column("confidence", Float),
    Column("raw", JSON),
    Column("tokens_in", Integer, default=0),
    Column("tokens_out", Integer, default=0),
    Column("cost_usd", Float, default=0.0),
    Column("created_at", DateTime, nullable=False, default=utcnow),
    UniqueConstraint("item_id", "prompt_version", name="uq_extraction_item_prompt"),
)

embeddings = Table(
    "embeddings", metadata,
    Column("extraction_id", Integer, ForeignKey("extractions.id"), primary_key=True),
    Column("model", String(120), primary_key=True),
    Column("vector", LargeBinary, nullable=False),
)

clusters = Table(
    "clusters", metadata,
    Column("id", String(16), primary_key=True),
    Column("title", Text, nullable=False),
    Column("sector", String(40)),
    Column("size", Integer, nullable=False),
    Column("source_count", Integer, nullable=False),
    Column("first_seen", DateTime),
    Column("last_seen", DateTime),
    Column("score", Float, nullable=False, default=0.0),
    Column("score_breakdown", JSON),
    Column("is_bridge", Boolean, nullable=False, default=False),
    Column("active", Boolean, nullable=False, default=True),
    Column("centroid", LargeBinary),
    Column("updated_at", DateTime, nullable=False, default=utcnow),
)

cluster_members = Table(
    "cluster_members", metadata,
    Column("cluster_id", String(16), ForeignKey("clusters.id"), primary_key=True),
    Column("extraction_id", Integer, ForeignKey("extractions.id"), primary_key=True),
)

cluster_edges = Table(
    "cluster_edges", metadata,
    Column("a", String(16), primary_key=True),
    Column("b", String(16), primary_key=True),
    Column("similarity", Float, nullable=False),
)

score_history = Table(
    "score_history", metadata,
    Column("cluster_id", String(16), primary_key=True),
    Column("day", String(10), primary_key=True),
    Column("score", Float, nullable=False),
    Column("size", Integer, nullable=False),
)

briefs = Table(
    "briefs", metadata,
    Column("cluster_id", String(16), primary_key=True),
    Column("member_signature", String(64), nullable=False),  # regenerate only when members change
    Column("prompt_version", String(20), nullable=False),
    Column("model", String(120), nullable=False),
    Column("body", JSON, nullable=False),
    Column("created_at", DateTime, nullable=False, default=utcnow),
)

llm_cache = Table(
    "llm_cache", metadata,
    Column("key", String(64), primary_key=True),
    Column("response", Text, nullable=False),
    Column("tokens_in", Integer, default=0),
    Column("tokens_out", Integer, default=0),
    Column("created_at", DateTime, nullable=False, default=utcnow),
)

llm_spend = Table(
    "llm_spend", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", String(10), nullable=False, index=True),
    Column("purpose", String(30), nullable=False),
    Column("model", String(120), nullable=False),
    Column("tokens_in", Integer, nullable=False),
    Column("tokens_out", Integer, nullable=False),
    Column("cost_usd", Float, nullable=False),
)

runs = Table(
    "runs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("stage", String(30), nullable=False),
    Column("started_at", DateTime, nullable=False),
    Column("finished_at", DateTime),
    Column("ok", Boolean),
    Column("stats", JSON),
)

_engine: Engine | None = None


def engine(url: str | None = None) -> Engine:
    global _engine
    if url is not None:
        return _make(url)
    if _engine is None:
        _engine = _make(database_url())
    return _engine


def _make(url: str) -> Engine:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url, future=True)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):  # noqa: ANN001
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    metadata.create_all(eng)
    _migrate(eng)
    return eng


# Columns added after the first release. create_all() never alters existing tables.
_ADDED_COLUMNS = {"extractions": {"pattern": "TEXT"}}


def _migrate(eng: Engine) -> None:
    from sqlalchemy import inspect, text

    insp = inspect(eng)
    with eng.begin() as conn:
        for table, cols in _ADDED_COLUMNS.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for name, sqltype in cols.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sqltype}"))


def set_engine(eng: Engine) -> None:
    """Used by tests to inject an in-memory database."""
    global _engine
    _engine = eng


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
