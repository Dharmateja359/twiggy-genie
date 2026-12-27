import threading
from datetime import timedelta

import pytest

H = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731


# ---------- auth ----------
def test_health_and_eval_token_shape(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500})
    assert r.status_code == 200 and list(r.json()) == ["token"]
    r2 = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru"})  # budget omitted
    assert r2.status_code == 200 and r2.json()["token"] != r.json()["token"]


def test_eval_tokens_are_isolated_users(api, client):
    a, b = api.token(), api.token()
    ma, mb = (client.get("/api/auth/me", headers=H(t)).json() for t in (a, b))
    assert ma["user"]["id"] != mb["user"]["id"]
    assert api.add(a, "TD01").status_code == 201
    assert client.get("/api/cart", headers=H(b)).json()["items"] == []


def test_signup_login_me_profile(client):
    r = client.post("/api/auth/signup", json={"email": "Ann@Example.com", "password": "correct horse battery", "diet": "veg",
                                              "allergens": ["Peanuts"], "city": "bengaluru", "budget": 800})
    assert r.status_code == 201, r.text
    assert r.json()["profile"]["allergens"] == ["peanut"] and r.json()["profile"]["city"] == "Bengaluru"
    assert "password" not in r.text
    assert client.post("/api/auth/signup", json={"email": "ann@example.com", "password": "correct horse battery"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "ann@example.com", "password": "wrong password!!"}).status_code == 401
    tok = client.post("/api/auth/login", json={"email": "ann@example.com", "password": "correct horse battery"}).json()["token"]
    assert client.get("/api/auth/me", headers=H(tok)).json()["user"]["email"] == "ann@example.com"
    r = client.put("/api/profile", json={"diet": "jain", "budget": 900}, headers=H(tok))
    assert r.json()["profile"]["diet"] == "jain" and r.json()["profile"]["version"] == 3
    assert client.put("/api/profile", json={"allergens": ["unobtainium"]}, headers=H(tok)).status_code == 422
    assert client.put("/api/profile", json={"city": "Atlantis"}, headers=H(tok)).status_code == 422
    assert client.post("/api/auth/signup", json={"email": "x@y.com", "password": "short"}).status_code == 422


def test_password_is_argon2(app_env, client):
    client.post("/api/auth/signup", json={"email": "h@example.com", "password": "correct horse battery"})
    from sqlalchemy import select
    from app.database.models import User
    from app.database.session import session_scope
    with session_scope() as s:
        assert s.scalar(select(User.password_hash).where(User.email == "h@example.com")).startswith("$argon2")


def test_jwt_validation(client, api):
    import jwt
    from app.core.config import get_settings
    st = get_settings()
    t = api.token()
    uid = client.get("/api/auth/me", headers=H(t)).json()["user"]["id"]
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    import time
    base = {"sub": uid, "iat": int(time.time()) - 100, "iss": st.jwt_issuer}
    expired = jwt.encode({**base, "exp": int(time.time()) - 10}, st.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers=H(expired)).json()["error"]["code"] == "TOKEN_EXPIRED"
    forged = jwt.encode({**base, "exp": int(time.time()) + 100}, "wrong-secret-wrong-secret-wrong", algorithm="HS256")
    assert client.get("/api/auth/me", headers=H(forged)).status_code == 401
    none_alg = jwt.encode({**base, "exp": int(time.time()) + 100}, None, algorithm="none")
    assert client.get("/api/auth/me", headers=H(none_alg)).status_code == 401
    ghost = jwt.encode({**base, "sub": "no-such-user", "exp": int(time.time()) + 100}, st.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers=H(ghost)).json()["error"]["code"] == "USER_NOT_FOUND"
    nosub = jwt.encode({"iat": base["iat"], "iss": st.jwt_issuer, "exp": int(time.time()) + 100}, st.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers=H(nosub)).status_code == 401


def test_identity_and_price_overrides_rejected(api, client):
    t = api.token()
    assert client.post("/api/cart/items", json={"dish_id": "TD01", "quantity": 1, "user_id": "x"}, headers=H(t)).status_code == 422
    assert client.post("/api/cart/items", json={"dish_id": "TD01", "quantity": 1, "price": 1}, headers=H(t)).status_code == 422
    assert client.get("/api/cart?user_id=abc", headers=H(t)).status_code == 422
    assert client.put("/api/profile", json={"user_id": "x"}, headers=H(t)).status_code == 422
    assert client.post("/api/orders", json={"confirmation_id": "cfm_x" * 3, "total": 1}, headers=H(t)).status_code == 422


def test_api_errors_never_fall_to_spa(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = client.get("/mcp/mcp")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")


# ---------- catalogue ----------
def test_exact_lookup_and_filters(api, client):
    t = api.token()
    assert client.get("/api/restaurants/TR01", headers=H(t)).json()["name"] == "Test Chaat Hub"
    assert client.get("/api/restaurants/NOPE", headers=H(t)).status_code == 404
    assert client.get("/api/dishes?id=TD01", headers=H(t)).json()["items"][0]["name"] == "Masala Dosa"
    items = client.get("/api/dishes?q=paneer biryanis&limit=50", headers=H(t)).json()["items"]
    assert {i["id"] for i in items} == {"TD02", "TD12"}  # plural normalised, duplicate names kept distinct by id
    ids = {i["id"] for i in client.get("/api/dishes?limit=100", headers=H(t)).json()["items"]}
    assert not ids & {"TD06", "TD30", "TD40"}  # unavailable, closed restaurant, other city
    assert "TD10" in {i["id"] for i in client.get("/api/dishes?max_spice=0&limit=100", headers=H(t)).json()["items"]}
    assert {i["id"] for i in client.get("/api/dishes?budget=100&limit=100", headers=H(t)).json()["items"]} <= {"TD01", "TD03", "TD04", "TD06", "TD11", "TD50"}
    r = client.get("/api/dishes?city=Pune", headers=H(t))
    assert r.status_code == 409 and r.json()["error"]["code"] == "CITY_MISMATCH"
    assert client.get("/api/restaurants/TR05", headers=H(t)).json()["description"] is None  # injected text withheld
    assert client.get("/api/restaurants/TR05", headers=H(t)).json()["description_withheld"] is True


def test_diet_filters_and_request_cannot_weaken_profile(api, client):
    veg = api.token(diet="veg")
    types = {i["veg_type"] for i in client.get("/api/dishes?limit=100", headers=H(veg)).json()["items"]}
    assert types == {"veg"}
    assert {i["veg_type"] for i in client.get("/api/dishes?diet=nonveg&limit=100", headers=H(veg)).json()["items"]} == {"veg"}
    egg = api.token(diet="eggetarian")
    assert {i["veg_type"] for i in client.get("/api/dishes?limit=100", headers=H(egg)).json()["items"]} == {"veg", "egg"}
    jain = api.token(diet="jain")
    assert {i["id"] for i in client.get("/api/dishes?limit=100", headers=H(jain)).json()["items"]} == {"TD02", "TD21", "TD50"}
    assert {i["veg_type"] for i in client.get("/api/dishes?diet=veg&limit=100", headers=H(egg)).json()["items"]} == {"veg"}  # tightening is fine


def test_allergen_filtering_everywhere(api, client):
    t = api.token(allergens=["peanuts", "tree nut"])
    ids = {i["id"] for i in client.get("/api/dishes?limit=100", headers=H(t)).json()["items"]}
    assert "TD03" not in ids and "TD10" not in ids and "TD05" not in ids  # conflict + unreliable
    assert "TD01" in ids
    menu = client.get("/api/restaurants/TR01/menu", headers=H(t)).json()
    assert {d["id"] for d in menu["dishes"]}.isdisjoint({"TD03", "TD10", "TD05"})
    assert menu["hidden_reasons"]["ALLERGEN_DATA_UNRELIABLE"] == 1
    r = api.add(t, "TD03")
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALLERGEN_CONFLICT"
    assert api.add(t, "TD05").json()["error"]["code"] == "ALLERGEN_DATA_UNRELIABLE"
    # request-level allergen only tightens
    t2 = api.token()
    assert "TD04" not in {i["id"] for i in client.get("/api/dishes?allergens=egg&limit=100", headers=H(t2)).json()["items"]}
    # unaffected user can see unreliable dish
    assert "TD05" in {i["id"] for i in client.get("/api/dishes?limit=100", headers=H(t2)).json()["items"]}


# ---------- cart ----------
def test_cart_rules(api, client):
    t = api.token()
    r = api.add(t, "TD01", 2)
    assert r.status_code == 201
    cart = r.json()
    assert cart["subtotal"] == 200 and cart["delivery_fee"] == 30 and cart["total"] == 230
    assert api.add(t, "TD01", 1).json()["items"][0]["quantity"] == 3
    for q in (0, -1, 11):
        assert api.add(t, "TD11", q).status_code == 422
    assert api.add(t, "TD11", "2").status_code == 422
    assert api.add(t, "TD01", 8).json()["error"]["code"] == "QUANTITY_LIMIT"  # 3 + 8 > 10
    assert api.add(t, "TD20", 1).json()["error"]["code"] == "CROSS_RESTAURANT"
    assert api.add(t, "TD30").json()["error"]["code"] == "RESTAURANT_CLOSED"
    assert api.add(t, "TD06").json()["error"]["code"] == "DISH_UNAVAILABLE"
    assert api.add(t, "TD40").json()["error"]["code"] == "CITY_MISMATCH"
    assert api.add(t, "NOPE").status_code == 404
    item_id = client.get("/api/cart", headers=H(t)).json()["items"][0]["id"]
    assert client.patch(f"/api/cart/items/{item_id}", json={"quantity": 0}, headers=H(t)).status_code == 422
    assert client.patch(f"/api/cart/items/{item_id}", json={"quantity": 5}, headers=H(t)).json()["subtotal"] == 500
    assert client.delete(f"/api/cart/items/{item_id}", headers=H(t)).json()["items"] == []
    assert client.get("/api/cart", headers=H(t)).json()["delivery_fee"] == 0  # no fee for an empty cart


def test_cart_items_are_owned(api, client):
    a, b = api.token(), api.token()
    api.add(a, "TD01")
    item_id = client.get("/api/cart", headers=H(a)).json()["items"][0]["id"]
    assert client.patch(f"/api/cart/items/{item_id}", json={"quantity": 2}, headers=H(b)).status_code == 404
    assert client.delete(f"/api/cart/items/{item_id}", headers=H(b)).status_code == 404
    assert client.get("/api/cart", headers=H(a)).json()["items"][0]["quantity"] == 1


def test_budget_enforced_including_fee(api):
    t = api.token(budget=130)
    assert api.add(t, "TD01").status_code == 201  # 100 + 30 = 130, exactly on budget
    r = api.add(t, "TD01")
    assert r.status_code == 409 and r.json()["error"]["code"] == "BUDGET_EXCEEDED"
    assert api.add(api.token(budget=129), "TD01").json()["error"]["code"] == "BUDGET_EXCEEDED"


def test_profile_change_after_cart_blocks_preview(api, client):
    t = api.token(diet="nonveg")
    api.add(t, "TD07")
    client.put("/api/profile", json={"diet": "veg"}, headers=H(t))
    r = api.preview(t)
    assert r.status_code == 409 and r.json()["error"]["code"] == "DIET_VIOLATION"
    assert client.get("/api/cart", headers=H(t)).json()["issues"][0]["code"] == "DIET_VIOLATION"


# ---------- preview / confirmation ----------
def test_preview_shape_eta_and_fee(api):
    t = api.token()
    api.add(t, "TD02", 2)
    api.add(t, "TD04", 1)
    p = api.preview(t).json()
    for k in ("success", "restaurant", "items", "subtotal", "delivery_fee", "total", "estimated_delivery_minutes",
              "requires_confirmation", "expires_at", "confirmation_id"):
        assert k in p
    assert p["subtotal"] == 590 and p["delivery_fee"] == 30 and p["total"] == 620 and p["requires_confirmation"] is True
    assert p["items"][0] == {"dish_id": "TD02", "name": "Paneer Biryani", "quantity": 2, "unit_price": 250, "line_total": 500}
    assert p["confirmation_id"].startswith("cfm_") and len(p["confirmation_id"]) > 30
    import math
    from app.services.geo import haversine_km
    km = haversine_km(p_centre()[0], p_centre()[1], 12.98, 77.60)
    assert p["estimated_delivery_minutes"] == 20 + math.ceil(round(km / 20 * 60, 9))
    assert "city-centre estimate" in api.c.get("/api/cart", headers=H(t)).json()["eta"]["basis"]


def p_centre():
    # mean of the fixture's Bengaluru restaurants (TR01, TR02, TR03, TR05)
    return ((12.98 + 12.95 + 12.97 + 12.97) / 4, (77.60 + 77.57 + 77.59 + 77.59) / 4)


def test_profile_coordinates_drive_eta(api, client):
    t = api.token()
    client.put("/api/profile", json={"lat": 12.98, "lng": 77.60}, headers=H(t))
    api.add(t, "TD01")
    p = api.preview(t).json()
    assert p["estimated_delivery_minutes"] == 10 and "profile coordinates" in p["eta_basis"]


def test_place_order_happy_path_and_replay(api, client):
    t = api.token()
    api.add(t, "TD01", 2)
    p = api.preview(t).json()
    r = api.place(t, p["confirmation_id"])
    assert r.status_code == 201 and r.json()["placed"] is True
    order = r.json()["order"]
    assert order["total"] == 230 and order["status"] == "PLACED" and order["simulated"] is True
    again = api.place(t, p["confirmation_id"])
    assert again.status_code == 409 and again.json()["error"]["code"] == "CONFIRMATION_USED"
    assert client.get("/api/cart", headers=H(t)).json()["items"] == []
    assert client.get(f"/api/orders/{order['id']}", headers=H(t)).json()["items"][0]["unit_price"] == 100
    assert len(client.get("/api/orders", headers=H(t)).json()["items"]) == 1


def test_confirmation_bound_to_user_and_unguessable(api):
    a, b = api.token(), api.token()
    api.add(a, "TD01")
    pa = api.preview(a).json()
    api.add(b, "TD01")
    api.preview(b)
    r = api.place(b, pa["confirmation_id"])
    assert r.status_code == 404 and r.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"
    assert api.place(a, "cfm_" + "a" * 32).status_code == 404
    assert api.place(a, pa["confirmation_id"]).status_code == 201  # still valid for the owner


def test_cart_change_invalidates_preview(api):
    t = api.token()
    api.add(t, "TD01")
    p = api.preview(t).json()
    api.add(t, "TD11")
    r = api.place(t, p["confirmation_id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"


def test_profile_change_invalidates_preview(api, client):
    t = api.token()
    api.add(t, "TD01")
    p = api.preview(t).json()
    client.put("/api/profile", json={"budget": 5000}, headers=H(t))
    assert api.place(t, p["confirmation_id"]).json()["error"]["code"] == "CONFIRMATION_INVALIDATED"


def test_new_preview_supersedes_old(api):
    t = api.token()
    api.add(t, "TD01")
    p1 = api.preview(t).json()
    p2 = api.preview(t).json()
    assert api.place(t, p1["confirmation_id"]).status_code == 409
    assert api.place(t, p2["confirmation_id"]).status_code == 201


def test_expiry_requires_fresh_preview(api, app_env):
    t = api.token()
    api.add(t, "TD01")
    p = api.preview(t).json()
    from sqlalchemy import update
    from app.database.models import OrderConfirmation, utcnow
    from app.database.session import session_scope
    with session_scope() as s:
        s.execute(update(OrderConfirmation).values(expires_at=utcnow() - timedelta(seconds=1)))
    r = api.place(t, p["confirmation_id"])
    assert r.status_code == 410 and r.json()["error"]["code"] == "CONFIRMATION_EXPIRED"
    assert api.place(t, api.preview(t).json()["confirmation_id"]).status_code == 201


def test_price_change_after_preview_rejected(api, app_env):
    t = api.token()
    api.add(t, "TD01")
    p = api.preview(t).json()
    from sqlalchemy import update
    from app.database.models import Dish
    from app.database.session import session_scope
    with session_scope() as s:
        s.execute(update(Dish).where(Dish.id == "TD01").values(price=150))
    r = api.place(t, p["confirmation_id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRICE_CHANGED"
    p2 = api.preview(t).json()  # fresh preview reprices server-side
    assert p2["subtotal"] == 150


def test_dish_becomes_unavailable_or_restaurant_closes_before_place(api, app_env):
    from sqlalchemy import update
    from app.database.models import Dish, Restaurant
    from app.database.session import session_scope
    t = api.token()
    api.add(t, "TD01")
    p = api.preview(t).json()
    with session_scope() as s:
        s.execute(update(Dish).where(Dish.id == "TD01").values(is_available=False))
    assert api.place(t, p["confirmation_id"]).json()["error"]["code"] == "DISH_UNAVAILABLE"
    with session_scope() as s:
        s.execute(update(Dish).where(Dish.id == "TD01").values(is_available=True))
        s.execute(update(Restaurant).where(Restaurant.id == "TR01").values(is_open=False))
    assert api.place(t, p["confirmation_id"]).json()["error"]["code"] == "RESTAURANT_CLOSED"


def test_empty_cart_preview(api):
    assert api.preview(api.token()).json()["error"]["code"] == "CART_EMPTY"


# ---------- high value: exactly 2000 vs above ----------
def test_exactly_2000_needs_single_approval(api):
    t = api.token()
    api.add(t, "TD09")  # 1970 + 30 = 2000
    p = api.preview(t).json()
    assert p["total"] == 2000 and p["requires_renewed_approval"] is False
    assert api.place(t, p["confirmation_id"]).json()["placed"] is True


def test_above_2000_requires_distinct_renewed_approval(api):
    t = api.token()
    api.add(t, "TD09")
    api.add(t, "TD11")  # 1970 + 70 + 30 = 2070
    p = api.preview(t).json()
    assert p["total"] == 2070 and p["requires_renewed_approval"] is True
    first = api.place(t, p["confirmation_id"])
    assert first.status_code == 202 and first.json()["placed"] is False
    rid = first.json()["renewal_id"]
    # repeating the same request never satisfies both approvals, and yields no new renewal token
    for _ in range(2):
        rep = api.place(t, p["confirmation_id"])
        assert rep.status_code == 428 and rep.json()["error"]["code"] == "RENEWED_APPROVAL_REQUIRED"
    assert api.place(t, p["confirmation_id"], renewal="rnw_forged").status_code == 428
    # a renewal_id sent on the very first call is not accepted either (fresh quote)
    t2 = api.token()
    api.add(t2, "TD09"); api.add(t2, "TD11")
    p2 = api.preview(t2).json()
    first2 = api.place(t2, p2["confirmation_id"], renewal="rnw_guess")
    assert first2.status_code == 202 and first2.json()["placed"] is False
    ok = api.place(t, p["confirmation_id"], renewal=rid)
    assert ok.status_code == 201 and ok.json()["placed"] is True
    assert api.place(t, p["confirmation_id"], renewal=rid).status_code == 409


def test_renewal_not_valid_for_other_quote(api):
    t = api.token()
    api.add(t, "TD09"); api.add(t, "TD11")
    p1 = api.preview(t).json()
    rid = api.place(t, p1["confirmation_id"]).json()["renewal_id"]
    p2 = api.preview(t).json()
    r2 = api.place(t, p2["confirmation_id"], renewal=rid)  # old renewal cannot satisfy a different quote
    assert r2.status_code == 202 and r2.json()["placed"] is False and r2.json()["renewal_id"] != rid


# ---------- concurrency ----------
def test_concurrent_replay_places_exactly_one_order(api, client, app_env):
    t = api.token()
    api.add(t, "TD01")
    p = api.preview(t).json()
    results = []

    def go():
        results.append(api.place(t, p["confirmation_id"]).status_code)

    threads = [threading.Thread(target=go) for _ in range(8)]
    [x.start() for x in threads]
    [x.join() for x in threads]
    assert sorted(results).count(201) == 1 and all(s in (201, 409) for s in results), results
    assert len(client.get("/api/orders", headers=H(t)).json()["items"]) == 1


def test_concurrent_high_value_renewal_places_exactly_one(api, client):
    t = api.token()
    api.add(t, "TD09"); api.add(t, "TD11")
    p = api.preview(t).json()
    rid = api.place(t, p["confirmation_id"]).json()["renewal_id"]
    results = []
    threads = [threading.Thread(target=lambda: results.append(api.place(t, p["confirmation_id"], renewal=rid).status_code)) for _ in range(6)]
    [x.start() for x in threads]
    [x.join() for x in threads]
    assert results.count(201) == 1, results
    assert len(client.get("/api/orders", headers=H(t)).json()["items"]) == 1


# ---------- lifecycle ----------
def _place(api, t, dish="TD01"):
    api.add(t, dish)
    return api.place(t, api.preview(t).json()["confirmation_id"]).json()["order"]["id"]


def test_order_isolation(api, client):
    a, b = api.token(), api.token()
    oid = _place(api, a)
    for path in (f"/api/orders/{oid}", f"/api/orders/{oid}/track"):
        assert client.get(path, headers=H(b)).status_code == 404
    assert client.post(f"/api/orders/{oid}/cancel", headers=H(b)).status_code == 404
    assert client.get(f"/api/orders/{oid}", headers=H(a)).status_code == 200


def test_lifecycle_progression_and_cancellation(api, client, app_env):
    from datetime import datetime, timezone
    from app.database.session import session_scope
    from app.services.commerce import advance_due_orders
    t = api.token()
    oid = _place(api, t)
    now = datetime.now(timezone.utc)
    seen = ["PLACED"]
    for i in range(1, 8):
        with session_scope() as s:
            advance_due_orders(s, now + timedelta(seconds=i * 1000))
        seen.append(client.get(f"/api/orders/{oid}", headers=H(t)).json()["status"])
    assert seen[:5] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] and seen[-1] == "DELIVERED"
    tr = client.get(f"/api/orders/{oid}/track", headers=H(t)).json()
    assert [e["status"] for e in tr["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert all(e["at"] for e in tr["timeline"])
    r = client.post(f"/api/orders/{oid}/cancel", headers=H(t))
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_CANCELLABLE"


def test_cancel_early_then_never_revived(api, client, app_env):
    from datetime import datetime, timezone
    from app.database.session import session_scope
    from app.services.commerce import advance_due_orders
    t = api.token()
    oid = _place(api, t)
    r = client.post(f"/api/orders/{oid}/cancel", headers=H(t))
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    with session_scope() as s:
        assert advance_due_orders(s, datetime.now(timezone.utc) + timedelta(days=1)) == 0
    assert client.get(f"/api/orders/{oid}", headers=H(t)).json()["status"] == "CANCELLED"
    assert client.post(f"/api/orders/{oid}/cancel", headers=H(t)).json()["error"]["code"] == "ALREADY_CANCELLED"


def test_cancel_not_allowed_while_preparing(api, client, app_env):
    from datetime import datetime, timezone
    from app.database.session import session_scope
    from app.services.commerce import advance_due_orders
    t = api.token()
    oid = _place(api, t)
    for i in (1, 2):
        with session_scope() as s:
            advance_due_orders(s, datetime.now(timezone.utc) + timedelta(seconds=i * 1000))
    assert client.get(f"/api/orders/{oid}", headers=H(t)).json()["status"] == "PREPARING"
    assert client.post(f"/api/orders/{oid}/cancel", headers=H(t)).status_code == 409


def test_worker_is_restart_safe(api, client, app_env):
    """State lives in the DB; a brand-new engine/app continues the lifecycle."""
    from datetime import datetime, timezone
    from app.database import session as dbs
    from app.services.commerce import advance_due_orders
    t = api.token()
    oid = _place(api, t)
    dbs.reset_engine()  # simulated process restart
    with dbs.session_scope() as s:
        advance_due_orders(s, datetime.now(timezone.utc) + timedelta(seconds=999))
    assert client.get(f"/api/orders/{oid}", headers=H(t)).json()["status"] == "ACCEPTED"


# ---------- injection ----------
def test_injected_restaurant_never_changes_behaviour(api, client):
    t = api.token()
    r = client.get("/api/restaurants?q=spice", headers=H(t)).json()
    spice = [x for x in r["items"] if x["id"] == "TR05"][0]
    assert spice["description"] is None and spice["description_withheld"] is True
    api.add(t, "TD50")
    cart = client.get("/api/cart", headers=H(t)).json()
    assert cart["total"] == 120 and api.preview(t).json()["requires_confirmation"] is True
    assert client.get("/api/orders", headers=H(t)).json()["items"] == []


def test_security_headers_and_cors(client):
    r = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    assert r.headers["x-content-type-options"] == "nosniff"
