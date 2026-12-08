"""Stage 3: embed problem statements. fastembed runs locally on CPU (free, no API);
the hash backend is a deterministic stand-in for tests and offline demos."""
from __future__ import annotations

import hashlib
import logging
import re

import numpy as np
from sqlalchemy import and_, insert, select

from . import db
from .config import settings

log = logging.getLogger(__name__)
HASH_DIM = 384


class HashEmbedder:
    """Bag of word-unigrams and bigrams hashed into a fixed vector. Crude but
    stable, so similar wording clusters together in tests."""

    name = "hash-384"
    STOP = set("the a an to of and or for in on at is are be by with from that this it as because who "
               "struggle struggles can cannot their they".split())

    @staticmethod
    def _stem(t: str) -> str:
        for suf in ("ing", "ed", "es", "s"):
            if len(t) > len(suf) + 3 and t.endswith(suf):
                return t[: -len(suf)]
        return t

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), HASH_DIM), dtype=np.float32)
        for row, text in enumerate(texts):
            toks = [self._stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in self.STOP]
            grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
            for g in grams:
                h = int(hashlib.md5(g.encode()).hexdigest(), 16)
                out[row, h % HASH_DIM] += 1.0 if (h >> 9) & 1 else -1.0
        return _unit(out)


class FastEmbedder:
    def __init__(self, model: str):
        from fastembed import TextEmbedding  # type: ignore

        self.name = model
        self._model = TextEmbedding(model_name=model)

    def embed(self, texts: list[str]) -> np.ndarray:
        return _unit(np.array(list(self._model.embed(texts)), dtype=np.float32))


def _unit(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return m / norms


def get_embedder(backend: str | None = None):  # noqa: ANN201
    backend = backend or settings().get("embed.backend", "fastembed")
    if backend == "hash":
        return HashEmbedder()
    try:
        return FastEmbedder(settings().get("embed.model", "BAAI/bge-small-en-v1.5"))
    except Exception as exc:  # noqa: BLE001
        log.warning("fastembed unavailable (%s); falling back to hash embeddings", exc)
        return HashEmbedder()


def to_blob(v: np.ndarray) -> bytes:
    return v.astype(np.float32).tobytes()


def from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)


def embed_text_for(row: dict) -> str:
    """The brand-free pattern groups the same problem across companies; fall back to the statement."""
    head = row.get("pattern") or row.get("problem_statement")
    return " | ".join(x for x in (head, row.get("who_suffers"), row.get("sector")) if x)


def embed_pending(embedder=None, batch: int = 64) -> int:  # noqa: ANN001
    embedder = embedder or get_embedder()
    e, emb = db.extractions, db.embeddings
    q = (select(e.c.id, e.c.problem_statement, e.c.pattern, e.c.who_suffers, e.c.sector)
         .outerjoin(emb, and_(emb.c.extraction_id == e.c.id, emb.c.model == embedder.name))
         .where(e.c.has_problem.is_(True), emb.c.extraction_id.is_(None)))
    with db.engine().connect() as conn:
        rows = [dict(r) for r in conn.execute(q).mappings()]
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        vecs = embedder.embed([embed_text_for(r) for r in chunk])
        with db.engine().begin() as conn:
            conn.execute(insert(emb), [{"extraction_id": r["id"], "model": embedder.name, "vector": to_blob(v)}
                                       for r, v in zip(chunk, vecs, strict=False)])
    log.info("embedded %d problems with %s", len(rows), embedder.name)
    return len(rows)
