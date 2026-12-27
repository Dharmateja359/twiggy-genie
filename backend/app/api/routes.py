"""REST API. Paths and methods are part of the contract - do not rename."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select, text

from app.api import schemas
from app.api.deps import authed, client_ip, commerce, public_endpoint
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import CommerceError
from app.database.models import Dish, Restaurant, User
from app.database.session import session_scope
from app.services import auth as auth_service
from app.services import search as search_service
from app.services.catalogue import SearchFilters

router = APIRouter(prefix="/api")
Token = Annotated[str, Depends(authed)]


def _split(csv: str | None) -> list[str] | None:
    return [p for p in (x.strip() for x in csv.split(",")) if p] if csv else None


def _auth_payload(user: User, token: str, svc_profile: dict[str, Any]) -> dict[str, Any]:
    return {"token": token, "token_type": "bearer", "user": {"id": user.id, "email": user.email, "display_name": user.display_name},
            "profile": svc_profile}


# ---------------- auth / profile ----------------
@router.post("/auth/signup", status_code=201, tags=["auth"], dependencies=[Depends(public_endpoint)])
def signup(body: schemas.SignupRequest, request: Request) -> dict[str, Any]:
    ratelimit.check(client_ip(request), "auth", get_settings().rate_limit_auth_per_minute)
    profile = body.model_dump(exclude_unset=True, exclude={"email", "password", "display_name"})
    with session_scope() as s:
        user, token = auth_service.signup(s, body.email, body.password, body.display_name, profile)
        from app.services.commerce import CommerceService
        return _auth_payload(user, token, CommerceService(s, user.id).profile_dict())


@router.post("/auth/login", tags=["auth"], dependencies=[Depends(public_endpoint)])
def login(body: schemas.LoginRequest, request: Request) -> dict[str, Any]:
    ratelimit.check(client_ip(request), "auth", get_settings().rate_limit_auth_per_minute)
    with session_scope() as s:
        user, token = auth_service.login(s, body.email, body.password)
        from app.services.commerce import CommerceService
        return _auth_payload(user, token, CommerceService(s, user.id).profile_dict())


@router.get("/auth/me", tags=["auth"])
def me(token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        u = svc.user
        return {"user": {"id": u.id, "email": u.email, "display_name": u.display_name, "is_eval": u.is_eval},
                "profile": svc.profile_dict()}


@router.put("/profile", tags=["auth"])
def put_profile(body: schemas.ProfileUpdate, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return {"profile": svc.update_profile(body.present())}


@router.post("/eval/token", tags=["auth"], dependencies=[Depends(public_endpoint)])
def eval_token(body: schemas.EvalTokenRequest, request: Request) -> dict[str, str]:
    """Create a fresh isolated evaluation user and return exactly ``{"token": "<jwt>"}``."""
    ratelimit.check(client_ip(request), "eval", get_settings().rate_limit_eval_token_per_minute)
    with session_scope() as s:
        return {"token": auth_service.create_eval_user(s, body.model_dump(exclude_unset=True))}


# ---------------- catalogue ----------------
@router.get("/cities", tags=["catalogue"], dependencies=[Depends(public_endpoint)])
def cities() -> dict[str, Any]:
    """Public: cities that have restaurants (used by sign-up/profile forms)."""
    with session_scope() as s:
        return {"cities": sorted(s.scalars(select(Restaurant.city).distinct()).all())}



@router.get("/restaurants", tags=["catalogue"])
def list_restaurants(
    token: Token,
    id: str | None = Query(None, max_length=16, description="Exact restaurant id, e.g. R001"),
    q: str | None = Query(None, max_length=100),
    city: str | None = Query(None, max_length=64),
    cuisine: str | None = Query(None, max_length=100),
    is_open: bool | None = None,
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.list_restaurants(city=city, cuisine=cuisine, q=q, is_open=is_open, rid=id, limit=limit, offset=offset)


@router.get("/restaurants/{restaurant_id}", tags=["catalogue"])
def get_restaurant(restaurant_id: str, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.public_restaurant(svc.get_restaurant(restaurant_id))


@router.get("/restaurants/{restaurant_id}/menu", tags=["catalogue"])
def get_menu(
    restaurant_id: str, token: Token,
    diet: str | None = None, allergens: str | None = Query(None, description="comma-separated"),
    max_spice: int | None = Query(None, ge=0, le=5), budget: int | None = Query(None, ge=1),
) -> dict[str, Any]:
    with commerce(token) as svc:
        f = SearchFilters(diet=diet, allergens=_split(allergens), max_spice=max_spice, budget=budget)
        return svc.menu(restaurant_id, f)


@router.get("/dishes", tags=["catalogue"])
def list_dishes(
    token: Token,
    id: str | None = Query(None, max_length=16, description="Exact dish id, e.g. D0001"),
    q: str | None = Query(None, max_length=100),
    city: str | None = Query(None, max_length=64),
    restaurant_id: str | None = Query(None, max_length=16),
    cuisine: str | None = Query(None, max_length=100),
    diet: str | None = Query(None, max_length=24),
    allergens: str | None = Query(None, description="comma-separated"),
    max_spice: int | None = Query(None, ge=0, le=5),
    min_spice: int | None = Query(None, ge=0, le=5),
    budget: int | None = Query(None, ge=1, description="INR including delivery fee"),
    max_eta: int | None = Query(None, ge=1),
    available: bool = True,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with commerce(token) as svc:
        f = SearchFilters(query=q, city=city, cuisine=cuisine, restaurant_id=restaurant_id, dish_id=id, budget=budget,
                          max_eta=max_eta, diet=diet, allergens=_split(allergens), max_spice=max_spice,
                          min_spice=min_spice, available_only=available, limit=limit, offset=offset)
        return search_service.search_dishes(svc, f)


# ---------------- cart ----------------
@router.get("/cart", tags=["cart"])
def get_cart(token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.cart_view()


@router.post("/cart/items", status_code=201, tags=["cart"])
def add_cart_item(body: schemas.AddCartItem, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.add_to_cart(body.dish_id, body.quantity, "add")


@router.patch("/cart/items/{item_id}", tags=["cart"])
def patch_cart_item(item_id: int, body: schemas.PatchCartItem, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.update_item(item_id, body.quantity)


@router.delete("/cart/items/{item_id}", tags=["cart"])
def delete_cart_item(item_id: int, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.delete_item(item_id)


# ---------------- orders ----------------
@router.post("/orders/preview", tags=["orders"])
def preview(token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.preview_order()


@router.post("/orders", status_code=201, tags=["orders"])
def place(body: schemas.PlaceOrderRequest, token: Token, response: Response) -> dict[str, Any]:
    """Place an order from a backend-issued confirmation_id. The caller must have obtained explicit human approval."""
    with commerce(token) as svc:
        res = svc.place_order(body.confirmation_id, body.renewal_id)
    if not res.get("placed"):
        response.status_code = 202  # first approval recorded; a distinct renewed approval is still required
    return res


@router.get("/orders", tags=["orders"])
def list_orders(token: Token, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    with commerce(token) as svc:
        return {"items": svc.list_orders(limit)}


@router.get("/orders/{order_id}", tags=["orders"])
def get_order(order_id: str, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.get_order(order_id)


@router.get("/orders/{order_id}/track", tags=["orders"])
def track(order_id: str, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.track_order(order_id)


@router.post("/orders/{order_id}/cancel", tags=["orders"])
def cancel(order_id: str, token: Token) -> dict[str, Any]:
    with commerce(token) as svc:
        return svc.cancel_order(order_id)


# ---------------- chat ----------------
@router.post("/chat", tags=["genie"])
async def chat(body: schemas.ChatRequest, token: Token, request: Request) -> dict[str, Any]:
    from app.agent.runner import run_chat

    return await run_chat(request.app, token, body.message, body.conversation_id)


@router.get("/chat/{conversation_id}", tags=["genie"])
def chat_history(conversation_id: str, token: Token) -> dict[str, Any]:
    from app.agent.runner import load_history

    return load_history(token, conversation_id)


# ---------------- health ----------------
@router.get("/health", tags=["system"], dependencies=[Depends(public_endpoint)])
def health() -> dict[str, Any]:
    s = get_settings()
    out: dict[str, Any] = {"status": "ok", "app": s.app_name, "mcp_path": "/mcp", "gemini_configured": bool(s.gemini_api_key),
                           "database": s.database_url.split(":", 1)[0].split("+")[0]}
    try:
        with session_scope() as sess:
            sess.execute(text("select 1"))
            out["catalogue"] = {"restaurants": sess.scalar(select(func.count()).select_from(Restaurant)),
                                "dishes": sess.scalar(select(func.count()).select_from(Dish))}
        out["database_ok"] = True
    except Exception:  # noqa: BLE001
        out.update(status="degraded", database_ok=False)
        raise CommerceError("DB_UNAVAILABLE", "Database unavailable", 503) from None
    from app.worker.simulator import worker_status

    out["order_worker"] = worker_status()
    return out
