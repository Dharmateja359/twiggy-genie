import asyncio
import json

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from app.mcp.server import TOOL_NAMES


def mk(url, token):
    return Client(StreamableHttpTransport(f"{url}/mcp", headers={"Authorization": f"Bearer {token}"}))


def token(url, **body):
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", **body}
    return httpx.post(f"{url}/api/eval/token", json=body).json()["token"]


def run(coro):
    return asyncio.run(coro)


def test_exactly_eight_tools_and_schemas(live_server):
    async def go():
        async with mk(live_server, token(live_server)) as c:
            tools = await c.list_tools()
            assert sorted(t.name for t in tools) == sorted(TOOL_NAMES) and len(tools) == 8
            by = {t.name: t for t in tools}
            assert by["place_order"].inputSchema["required"] == ["confirmation_id"]
            assert by["add_to_cart"].inputSchema["required"] == ["dish_id"]
            assert by["add_to_cart"].inputSchema["properties"]["quantity"]["default"] == 1
            assert by["get_menu"].inputSchema["required"] == ["restaurant_id"]
            assert by["track_order"].inputSchema["required"] == ["order_id"]
            assert not by["view_cart"].inputSchema.get("required") and not by["preview_order"].inputSchema.get("required")
            assert not by["search_restaurants"].inputSchema.get("required")
            for t in tools:
                assert t.description and "user_id" not in t.inputSchema["properties"]
    run(go())


def test_mcp_requires_valid_bearer(live_server):
    r = httpx.post(f"{live_server}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream"}, follow_redirects=False)
    assert r.status_code == 401 and "bearer" in r.headers["www-authenticate"].lower()
    r = httpx.post(f"{live_server}/mcp", headers={"Authorization": "Bearer nope"}, json={}, follow_redirects=False)
    assert r.status_code == 401
    assert httpx.post(f"{live_server}/mcp/mcp", headers={"Authorization": "Bearer x"}, json={}, follow_redirects=False).status_code == 404
    assert httpx.post(f"{live_server}/mcp/", headers={"Authorization": "Bearer x"}, json={}, follow_redirects=False).status_code in (401, 404)


def test_full_flow_over_mcp_and_isolation(live_server):
    ta, tb = token(live_server), token(live_server)

    async def go():
        async with mk(live_server, ta) as a, mk(live_server, tb) as b:
            r = await a.call_tool("search_restaurants", {"query": "paneer biryani"})
            assert r.data["total"] >= 1 and r.data["items"][0]["matching_dishes"]
            assert "description" not in json.dumps(r.data)
            m = await a.call_tool("get_menu", {"restaurant_id": "TR01"})
            assert m.data["dishes"]
            c = await a.call_tool("add_to_cart", {"dish_id": "TD01", "quantity": 2})
            assert c.data["total"] == 230
            assert (await b.call_tool("view_cart", {})).data["items"] == []  # isolation across tokens
            p = await a.call_tool("preview_order", {})
            assert p.data["requires_confirmation"] and p.data["confirmation_id"]
            bad = await b.call_tool("place_order", {"confirmation_id": p.data["confirmation_id"]}, raise_on_error=False)
            assert bad.is_error and "CONFIRMATION_NOT_FOUND" in bad.content[0].text
            o = await a.call_tool("place_order", {"confirmation_id": p.data["confirmation_id"]})
            oid = o.data["order"]["id"]
            again = await a.call_tool("place_order", {"confirmation_id": p.data["confirmation_id"]}, raise_on_error=False)
            assert again.is_error and "CONFIRMATION_USED" in again.content[0].text
            assert (await a.call_tool("track_order", {"order_id": oid})).data["status"] == "PLACED"
            nope = await b.call_tool("track_order", {"order_id": oid}, raise_on_error=False)
            assert nope.is_error and "NOT_FOUND" in nope.content[0].text
            assert (await a.call_tool("cancel_order", {"order_id": oid})).data["status"] == "CANCELLED"
    run(go())


def test_mcp_rejects_identity_and_price_arguments(live_server):
    async def go():
        async with mk(live_server, token(live_server)) as c:
            for tool, args in [("add_to_cart", {"dish_id": "TD01", "user_id": "x"}), ("add_to_cart", {"dish_id": "TD01", "price": 1}),
                               ("view_cart", {"user_id": "x"}), ("place_order", {"confirmation_id": "cfm_x", "total": 1})]:
                r = await c.call_tool(tool, args, raise_on_error=False)
                assert r.is_error, tool
    run(go())


def test_mcp_guardrails_same_as_rest(live_server):
    t = token(live_server, diet="veg", allergens=["peanuts"])

    async def go():
        async with mk(live_server, t) as c:
            for dish, code in [("TD07", "DIET_VIOLATION"), ("TD03", "ALLERGEN_CONFLICT"), ("TD05", "ALLERGEN_DATA_UNRELIABLE"),
                               ("TD30", "RESTAURANT_CLOSED"), ("TD06", "DISH_UNAVAILABLE")]:
                r = await c.call_tool("add_to_cart", {"dish_id": dish}, raise_on_error=False)
                assert r.is_error and code in r.content[0].text, (dish, r.content)
            r = await c.call_tool("add_to_cart", {"dish_id": "TD01", "quantity": 0}, raise_on_error=False)
            assert r.is_error
    run(go())


def test_expired_or_forged_token_rejected_on_every_request(live_server):
    import time, jwt
    from app.core.config import get_settings
    st = get_settings()
    exp = jwt.encode({"sub": "u", "iat": int(time.time()) - 99, "exp": int(time.time()) - 5, "iss": st.jwt_issuer}, st.jwt_secret, algorithm="HS256")
    r = httpx.post(f"{live_server}/mcp", headers={"Authorization": f"Bearer {exp}"}, json={})
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_EXPIRED"
