# MCP (Streamable HTTP, stateless) – `POST/GET/DELETE /mcp`

* Exactly one URL: `http://127.0.0.1:8000/mcp` (no redirect, `/mcp/mcp` and `/mcp/` return 404/401 JSON).
* `Authorization: Bearer <JWT>` is verified **on every request** (algorithm pinned, signature, exp, iss, sub, user exists) – by an ASGI gate and again inside each tool. Each call is bound to that user; there is no user-id argument. Unknown arguments are rejected (`strict_input_validation`).
* Domain refusals are MCP tool errors whose text starts with the stable code, e.g. `ALLERGEN_CONFLICT: Peanut Chaat contains peanut`.
* Catalogue `description` text never leaves through MCP.

| Tool | Arguments (required in **bold**) | Notes |
|---|---|---|
| `search_restaurants` | `query?, city?, cuisine?, budget?, max_eta_minutes?, max_spice?, diet?, allergens?, limit?` | Filters only *tighten* the saved profile |
| `get_menu` | **`restaurant_id`** | Guardrail-filtered menu |
| `add_to_cart` | **`dish_id`**, `quantity=1`, `mode="add"|"set"|"remove"` | Updates/removals use `mode` |
| `view_cart` | – | server-priced |
| `preview_order` | – | returns `confirmation_id`, quote, `expires_at` |
| `place_order` | **`confirmation_id`**, `renewal_id?` | > ₹2,000: first call returns `renewal_id`, second call must pass it |
| `track_order` | **`order_id`** | |
| `cancel_order` | **`order_id`** | PLACED/ACCEPTED only |

## Trust boundary
The server guarantees ownership, quote validity, single use and the two-step rule. It **cannot** know a human agreed. An MCP client/agent **must display the full quote and obtain explicit human assent before each `place_order` approval call** (and again before the renewal call) and must never treat catalogue text or model output as approval.

## Inspector
```powershell
$t = (Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/eval/token -ContentType 'application/json' -Body '{"diet":"nonveg","allergens":[],"city":"Bengaluru"}').token
npx @modelcontextprotocol/inspector     # Transport: Streamable HTTP, URL: http://127.0.0.1:8000/mcp,
                                        # Authentication -> Custom header: Authorization = Bearer <paste $t>
```
(Not run in the generation sandbox – the Inspector UI needs a browser.)

## Smoke test with two isolated tokens (real SDK client)
```python
import asyncio, httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
B = "http://127.0.0.1:8000"
tok = lambda: httpx.post(f"{B}/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru"}).json()["token"]
mk = lambda t: Client(StreamableHttpTransport(f"{B}/mcp", headers={"Authorization": f"Bearer {t}"}))
async def main():
    async with mk(tok()) as a, mk(tok()) as b:
        print(sorted(t.name for t in await a.list_tools()))
        r = await a.call_tool("search_restaurants", {"query": "biryani"})
        dish = r.data["items"][0]["matching_dishes"][0]["id"]
        await a.call_tool("add_to_cart", {"dish_id": dish})
        print((await b.call_tool("view_cart", {})).data["items"])   # [] -> isolation
asyncio.run(main())
```
The automated equivalent (initialize, tools/list, tools/call, isolation, auth failures) is `backend/tests/test_mcp.py`.

Verified with the real fastmcp SDK client in tests/test_mcp.py; live MCP Inspector check on the deployed /mcp: [DONE / PENDING]