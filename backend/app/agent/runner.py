"""Chat entry point: loads per-user conversation state, runs the LangGraph, persists state, returns a UI-safe payload."""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any

import anyio

from app.agent.graph import Ctx, GenieState, build_graph
from app.agent.llm import GeminiClient
from app.agent.tools import MCPToolClient
from app.api.deps import commerce
from app.core.errors import CommerceError, NotFound
from app.database.models import Conversation

log = logging.getLogger("twiggy.agent")
PERSIST_KEYS = ["messages", "retrieved_dishes", "cart", "pending_action", "confirmation_id", "order_id", "search_constraints"]


def _load(token: str, conversation_id: str | None) -> tuple[str, dict[str, Any], dict[str, Any]]:
    with commerce(token) as svc:
        prof = svc.profile_dict()
        conv = None
        if conversation_id:
            conv = svc.s.get(Conversation, conversation_id)
            if conv is None or conv.user_id != svc.user.id:
                raise NotFound("Conversation")
        else:
            conv = Conversation(id=str(uuid.uuid4()), user_id=svc.user.id, state={})
            svc.s.add(conv)
            svc.s.flush()
        return conv.id, dict(conv.state or {}), prof


def _save(token: str, conversation_id: str, state: dict[str, Any]) -> None:
    with commerce(token) as svc:
        conv = svc.s.get(Conversation, conversation_id)
        if conv is not None and conv.user_id == svc.user.id:
            conv.state = {k: state.get(k) for k in PERSIST_KEYS}


def load_history(token: str, conversation_id: str) -> dict[str, Any]:
    _, st, _ = _load(token, conversation_id)
    p = st.get("pending_action")
    return {"conversation_id": conversation_id, "messages": st.get("messages", []),
            "pending": {"type": p["type"], "stage": p.get("stage"), "total": p.get("total")} if p else None}


async def run_chat(app: Any, token: str, message: str, conversation_id: str | None) -> dict[str, Any]:
    t0 = time.perf_counter()
    cid, saved, prof = await anyio.to_thread.run_sync(_load, token, conversation_id)
    llm = GeminiClient()
    state: GenieState = {
        **{k: v for k, v in saved.items() if k in PERSIST_KEYS and v is not None},  # type: ignore[typeddict-item]
        "user_text": message, "diet": prof["diet"], "allergens": prof["allergens"], "city": prof["city"], "budget": prof["budget"],
    }
    trace: list[dict[str, Any]] = []
    try:
        async with MCPToolClient(app, token) as tools:
            graph = build_graph(Ctx(tools, llm))
            try:
                final = await graph.ainvoke(state)
            finally:
                trace = tools.trace
    except CommerceError:
        raise
    except Exception:  # noqa: BLE001
        log.exception("agent turn failed")
        final = {**state, "reply": "Sorry, I couldn't reach the ordering tools just now. Your cart and orders are unchanged; "
                                   "you can still use the cart and checkout buttons.", "outcome": "error", "mode": "error",
                 "cards": [], "preview": None, "order": None}
    final_state = {**state, **final}
    await anyio.to_thread.run_sync(_save, token, cid, final_state)
    pend = final_state.get("pending_action")
    preview = final_state.get("preview")
    if preview:
        preview = {k: v for k, v in preview.items() if k != "confirmation_id"}
    return {
        "conversation_id": cid, "reply": final_state.get("reply", ""), "outcome": final_state.get("outcome", "answered"),
        "mode": final_state.get("mode", "deterministic-fallback"),
        "mode_note": ("Gemini plans, trusted code executes" if final_state.get("mode") == "gemini" else
                      "Deterministic fallback parser (Gemini unavailable or not configured)" if final_state.get("mode") == "deterministic-fallback" else
                      "Trusted approval handling"),
        "model": llm.model if llm.enabled else None,
        "usage": {"prompt_tokens": llm.usage.prompt_tokens, "output_tokens": llm.usage.output_tokens, "model_calls": llm.usage.calls},
        "cards": final_state.get("cards", []), "cart": final_state.get("cart"), "preview": preview,
        "order": final_state.get("order"), "order_id": final_state.get("order_id"),
        "pending": {"type": pend["type"], "stage": pend.get("stage"), "total": pend.get("total"), "order_id": pend.get("order_id")} if pend else None,
        "trace": trace, "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
    }
