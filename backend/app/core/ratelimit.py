"""Tiny in-process sliding-window rate limiter (per client IP + bucket).

Good enough for a single-process deployment; put a gateway limiter in front for
multi-instance deployments (see README).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from app.core.config import get_settings
from app.core.errors import CommerceError

_lock = threading.Lock()
_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def check(client: str, bucket: str, limit: int, window: float = 60.0) -> None:
    if not get_settings().rate_limit_enabled:
        return
    now = time.monotonic()
    with _lock:
        q = _hits[(client, bucket)]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise CommerceError("RATE_LIMITED", "Too many requests, slow down and retry shortly", 429)
        q.append(now)
        if len(_hits) > 50_000:  # crude memory guard
            _hits.clear()


def reset() -> None:
    with _lock:
        _hits.clear()
