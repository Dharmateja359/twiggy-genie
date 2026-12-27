# Architecture

## Diagram

```mermaid
flowchart LR
  UI[React + Vite + Tailwind SPA] -- "REST /api/*  (Bearer JWT)" --> API
  Ext[External MCP client / Inspector] -- "Streamable HTTP /mcp (Bearer JWT)" --> MCP
  subgraph P["ONE FastAPI process (uvicorn)"]
    API[REST routers] --> CS
    MCP["FastMCP: 8 tools (stateless)"] --> CS
    CS["CommerceService\n(single set of transactions + guardrails)"]
    AG["LangGraph Genie agent"] -- "real MCP client\n(ASGI transport, user's bearer token)" --> MCP
    API -- "/api/chat" --> AG
    AG -. "plan only" .-> LLM[(Gemini API)]
    W["Order simulator task\n(restart-safe)"] --> CS
    G["guardrails: diet / allergens / injection"] --> CS
  end
  CS --> DB[(PostgreSQL + pgvector / SQLite dev)]
  RAG["RAG: all-MiniLM-L6-v2 -> dish_embeddings"] --> DB
  CS -. "ranking only" .-> RAG
```

## Layout

`backend/app/{core, database, api, services, guardrails, mcp, agent, rag, worker}`, `backend/migrations` (Alembic), `backend/scripts`, `backend/tests`, `backend/evals`, `frontend/src`, `dataset/`, `docs/`.

* `core` – settings (pydantic-settings), Argon2/JWT, errors, rate limiter.
* `database` – SQLAlchemy 2 models; engine (SQLite writers serialised with `BEGIN IMMEDIATE`, PostgreSQL pooled).
* `services/commerce.py` – profile, cart, preview, place, orders, cancel, simulator step. `catalogue.py` – discovery/menus/search/ETA. `dataset.py` – importer/validator.
* `guardrails` – pure rules (`rules.py`) and prompt-injection detection (`injection.py`).
* `mcp/server.py` – exactly eight tools. `main.py` registers the MCP routes on the root app so the path is exactly `/mcp` (no mount redirect, no `/mcp/mcp`), with an ASGI gate that verifies the JWT on every request.
* `agent` – `graph.py` (LangGraph), `llm.py` (Gemini), `planner.py` (assent detection + fallback parser + plan validation), `tools.py` (MCP client), `runner.py` (state persistence).

## Data model (M1)

`users` 1—1 `user_profiles` (diet, allergens JSON, city, budget, lat/lng, **version**) · `users` 1—1 `carts` (unique user_id, **version**, one restaurant) 1—n `cart_items` (unique cart+dish, qty>0, price snapshot) ·
`restaurants` 1—n `dishes` (veg_type check, spice 0–5, price>0, `allergens` JSON + `allergen_data_ok`, `is_available` app flag, nullable `extra`) ·
`orders` (status check, `total = subtotal + delivery_fee` check, eta + basis, unique confirmation_id) 1—n `order_items` (name/price snapshots) and `order_status_events` (unique order+status) ·
`order_confirmations` (random token PK, user, cart id/version, profile version, quote JSON + SHA-256 hash, `requires_renewal`, expires/first_approved/renewal_hash/consumed/invalidated) ·
`conversations` (per-user JSON state) · `dish_embeddings` (dish_id PK, `vector(384)` or JSON, text hash, model). Money = integer INR; timestamps = UTC. PostgreSQL: RLS enabled on all tables, no policies; restricted backend role.

## Request/approval flow

`add_to_cart` → every call re-evaluates the dish against the **saved profile tightened by request extras** → `preview_order` re-validates the whole cart, reprices from the catalogue (client prices are never accepted), stores a confirmation bound to (user, cart, cart.version, profile.version, quote hash), supersedes older ones →
human reads the **full quote** → `place_order(confirmation_id)` locks the confirmation + cart rows, re-validates, compares the quote hash, conditionally consumes (`UPDATE … WHERE consumed_at IS NULL AND expires_at > now`, rowcount must be 1) and creates the order in the same transaction.
Total **> ₹2,000** (not ≥): the first call records approval 1 and returns a fresh random `renewal_id`; only a *second request carrying that id* can place the order. A repeated request, a forged id, or an id from another quote cannot.

## Trade-offs

| Decision | Why | Cost |
|---|---|---|
| Monolith, one process | One transaction/guardrail layer, simple deploy, MCP lifespan + worker together | Single instance only (in-memory limiter, in-process worker) |
| Agent → MCP (not direct service calls) | Proves the tools are the only side-effect path; same auth path as external clients | ASGI hop + extra latency per tool call |
| Gemini only proposes a plan; templates render money/quotes | Prices/approvals can’t be hallucinated; `polish()` output rejected if it adds numbers/ids | Less “creative” replies |
| Deterministic fallback parser | Exact commerce stays usable without a key/quota | Keyword-based; asks clarifying questions on complex phrasing |
| SQLite option | Zero-setup local dev/tests | `BEGIN IMMEDIATE` serialises all SQLite transactions; no real row locks (PostgreSQL uses `FOR UPDATE`) |
| Vectors rank, never admit | Embeddings can’t establish allergen safety | Retrieval can’t surface a dish the strict filters exclude |
| Catalogue descriptions withheld from MCP/model context; flagged text hidden in UI | Untrusted text can’t instruct the agent | Some benign descriptions are hidden (false positives) |
| fastmcp 2.14.7 pinned | Stable, tested API | Not the newest major |
| HS256 JWT in `sessionStorage` | Simple, no cookies/CSRF surface | XSS would expose the token (mitigated by no `dangerouslySetInnerHTML`, CSP is a TODO) |
