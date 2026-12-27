"""Shared API dependencies: bearer extraction, strict query params, service scope."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from fastapi import Request

from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AuthError, CommerceError
from app.database.session import session_scope
from app.services.auth import authenticate
from app.services.commerce import CommerceService

_FORBIDDEN_PARAMS = {"user_id", "userid", "user", "price", "unit_price", "total", "subtotal", "delivery_fee"}


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError("Missing bearer token")
    return token.strip()


def _query_names(dep) -> set[str]:  # noqa: ANN001
    names = {(p.alias or p.name) for p in dep.query_params}
    for sub in dep.dependencies:
        names |= _query_names(sub)
    return names


def reject_unexpected_query(request: Request) -> None:
    """Unknown query parameters (especially identity/price overrides) are errors, not no-ops."""
    route = request.scope.get("route")
    allowed: set[str] = set()
    if route is not None and getattr(route, "dependant", None) is not None:
        allowed = _query_names(route.dependant)
    extra = [k for k in request.query_params.keys() if k not in allowed]
    bad = [k for k in extra if k.lower() in _FORBIDDEN_PARAMS]
    if bad or extra:
        raise CommerceError(
            "UNEXPECTED_FIELD",
            f"Unexpected query parameter(s): {', '.join(sorted(set(extra)))}. Identity and prices are server-controlled.",
            422,
        )


def authed(request: Request) -> str:
    """Dependency for protected routes: returns the (not yet verified) bearer token string.

    Verification (signature, expiry, subject, user existence) happens inside ``commerce()`` against the DB.
    """
    reject_unexpected_query(request)
    ratelimit.check(client_ip(request), "api", get_settings().rate_limit_per_minute)
    return bearer_token(request)


def public_endpoint(request: Request) -> None:
    reject_unexpected_query(request)


@contextmanager
def commerce(token: str) -> Iterator[CommerceService]:
    """Transaction scope bound to the verified principal."""
    with session_scope() as s:
        user = authenticate(s, token)
        yield CommerceService(s, user.id)
