"""Vector retrieval over pre-computed dish embeddings (optional).

If the optional RAG dependencies or embeddings are unavailable, ``semantic_scores``
returns ``None`` and exact/keyword search keeps working. Scores only influence
ranking; eligibility is always decided by guardrails.
"""
from __future__ import annotations

import logging
import math
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import DishEmbedding

log = logging.getLogger("twiggy.rag")
_model: Any = None
_model_failed = False
_has_rows_cache: dict[str, bool] = {}


def get_model() -> Any:
    """Lazy-load the local Sentence Transformers model (no network call at query time unless first download)."""
    global _model, _model_failed
    if _model is not None or _model_failed:
        return _model
    try:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(get_settings().embedding_model)
    except Exception as e:  # noqa: BLE001 - optional dependency
        log.warning("embedding model unavailable (%s); vector ranking disabled", type(e).__name__)
        _model_failed = True
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    m = get_model()
    if m is None:
        raise RuntimeError("sentence-transformers is not installed (pip install -r requirements-rag.txt)")
    vecs = m.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [[float(x) for x in v] for v in vecs]


def _cos(a: list[float], b: list[float]) -> float:
    num = sum(x * y for x, y in zip(a, b))
    den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return num / den if den else 0.0


def semantic_scores(session: Session, query: str | None, top_k: int = 200) -> dict[str, float] | None:
    if not query or not query.strip():
        return None
    try:
        n = session.scalar(select(func.count()).select_from(DishEmbedding))
        if not n:
            return None
        if get_model() is None:
            return None
        qv = embed_texts([query])[0]
        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            lit = "[" + ",".join(f"{x:.6f}" for x in qv) + "]"
            with session.begin_nested():  # a failing vector query must not poison the request transaction
                rows = session.execute(
                    text("SELECT dish_id, 1 - (embedding <=> CAST(:q AS vector)) AS sim FROM dish_embeddings "
                         "ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k"),
                    {"q": lit, "k": top_k},
                ).all()
            return {r[0]: max(0.0, float(r[1])) for r in rows}
        rows2 = session.execute(select(DishEmbedding.dish_id, DishEmbedding.embedding)).all()
        scored = sorted(((i, _cos(qv, list(v))) for i, v in rows2), key=lambda t: -t[1])[:top_k]
        return {i: max(0.0, s) for i, s in scored}
    except Exception as e:  # noqa: BLE001 - retrieval must never break exact search
        log.warning("semantic retrieval failed (%s); using keyword search only", type(e).__name__)
        return None
