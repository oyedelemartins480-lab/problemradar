"""Ingestion: fetch every enabled source, normalise, dedupe, store, track health."""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import insert, select, update

from .. import db
from ..config import Source, load_sources
from ..text import canonical_url, sha256
from .fetchers import FetchResult, RawItem, fetch_source

log = logging.getLogger(__name__)
HOST_GAP_S = 4.0


@dataclass
class IngestStats:
    sources_ok: int = 0
    sources_failed: int = 0
    items_seen: int = 0
    items_new: int = 0

    def as_dict(self) -> dict[str, int]:
        return self.__dict__.copy()


def _health_row(conn, source_id: str) -> dict:
    row = conn.execute(select(db.source_health).where(db.source_health.c.source_id == source_id)).mappings().first()
    if row is None:
        conn.execute(insert(db.source_health).values(source_id=source_id, consecutive_failures=0,
                                                     last_item_count=0, total_items=0))
        return {"etag": None, "last_modified": None, "content_hash": None}
    return dict(row)


def store_items(conn, source: Source, raw_items: list[RawItem]) -> int:
    new = 0
    for it in raw_items:
        url = canonical_url(it.url)
        url_hash = sha256(url)
        exists = conn.execute(select(db.items.c.id).where(db.items.c.url_hash == url_hash)).first()
        if exists:
            continue
        content = it.content or ""
        conn.execute(insert(db.items).values(
            source_id=source.id, url=url, url_hash=url_hash, title=it.title[:1000],
            content=content, content_hash=sha256(content or it.title),
            published_at=it.published_at, fetched_at=db.utcnow(),
        ))
        new += 1
    return new


def ingest(sources: list[Source] | None = None, workers: int = 8, only: set[str] | None = None) -> IngestStats:
    sources = sources if sources is not None else load_sources()
    if only:
        sources = [s for s in sources if s.id in only]
    eng = db.engine()
    stats = IngestStats()

    with eng.begin() as conn:
        state = {s.id: _health_row(conn, s.id) for s in sources}

    # Sources on the same host run one after another with a pause (Reddit rate-limits
    # parallel hits from one IP); different hosts run in parallel.
    by_host: dict[str, list[Source]] = defaultdict(list)
    for s in sources:
        host = urlsplit(s.url).netloc or s.type
        by_host[host].append(s)

    def run_host(group: list[Source]) -> dict[str, FetchResult]:
        out: dict[str, FetchResult] = {}
        for n, src in enumerate(group):
            if n:
                time.sleep(HOST_GAP_S)
            try:
                out[src.id] = fetch_source(src, state[src.id])
            except Exception as exc:  # noqa: BLE001 - one bad source never stops the rest
                out[src.id] = FetchResult(items=[], error=f"{type(exc).__name__}: {exc}")
        return out

    results: dict[str, FetchResult] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for fut in as_completed([pool.submit(run_host, g) for g in by_host.values()]):
            results.update(fut.result())

    now = db.utcnow()
    with eng.begin() as conn:
        for src in sources:
            res = results[src.id]
            h = db.source_health
            if res.error:
                stats.sources_failed += 1
                log.warning("source %s failed: %s", src.id, res.error)
                conn.execute(update(h).where(h.c.source_id == src.id).values(
                    last_attempt=now, last_error=res.error[:2000],
                    consecutive_failures=h.c.consecutive_failures + 1, last_item_count=0))
                continue
            stats.sources_ok += 1
            stats.items_seen += len(res.items)
            new = store_items(conn, src, res.items)
            stats.items_new += new
            values = dict(last_attempt=now, last_ok=now, last_error=None, consecutive_failures=0,
                          last_item_count=len(res.items), total_items=h.c.total_items + new)
            if res.etag is not None:
                values["etag"] = res.etag
            if res.last_modified is not None:
                values["last_modified"] = res.last_modified
            if res.content_hash is not None:
                values["content_hash"] = res.content_hash
            conn.execute(update(h).where(h.c.source_id == src.id).values(**values))
    log.info("ingest: %s", stats.as_dict())
    return stats
