"""Order lifecycle simulator: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED.

State and timestamps are persisted, so the worker is restart-safe: on boot it
simply continues from the database. Simulated only - no payment or fulfilment.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import anyio

from app.core.config import get_settings
from app.database.session import session_scope
from app.services.commerce import advance_due_orders

log = logging.getLogger("twiggy.worker")
_status: dict[str, Any] = {"running": False, "last_tick": None, "advanced_total": 0, "errors": 0}


def worker_status() -> dict[str, Any]:
    return dict(_status)


def tick() -> int:
    with session_scope() as s:
        return advance_due_orders(s)


async def run_worker(stop: asyncio.Event) -> None:
    s = get_settings()
    _status["running"] = True
    log.info("order simulator started (tick=%ss)", s.simulator_tick_seconds)
    try:
        while not stop.is_set():
            try:
                n = await anyio.to_thread.run_sync(tick)
                _status["advanced_total"] += n
                _status["last_tick"] = time.time()
            except Exception:  # noqa: BLE001 - keep the worker alive
                _status["errors"] += 1
                log.exception("simulator tick failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=s.simulator_tick_seconds)
            except asyncio.TimeoutError:
                pass
    finally:
        _status["running"] = False
        log.info("order simulator stopped")
