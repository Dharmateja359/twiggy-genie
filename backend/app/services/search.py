"""Search entry points shared by REST and MCP: strict filters + keyword ranking
+ optional vector similarity. Vectors only *rank*; they never admit a dish."""
from __future__ import annotations

from typing import Any

from app.rag.retrieval import semantic_scores
from app.services.catalogue import SearchFilters
from app.services.commerce import CommerceService


def search_dishes(svc: CommerceService, f: SearchFilters) -> dict[str, Any]:
    sem = semantic_scores(svc.s, f.query) if f.query else None
    return svc.search_dishes(f, semantic=sem)


def search_restaurants(svc: CommerceService, f: SearchFilters) -> dict[str, Any]:
    sem = semantic_scores(svc.s, f.query) if f.query else None
    return svc.search_restaurants(f, semantic=sem)
