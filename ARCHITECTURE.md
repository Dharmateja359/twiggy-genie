# Twiggy Genie — Architecture

## Diagram

```mermaid
flowchart LR
  UI["React SPA (Vite/Tailwind)<br/>routes: /login /home /search /orders /profile /cart /chat<br/>voice in/out via Web Speech API"]
  Ext["External MCP client / Inspector"]
  subgraph P["ONE FastAPI process (uvicorn)"]
    API["REST routers /api/* (Bearer JWT)"]
    MCP["FastMCP: exactly 8 tools, stateless Streamable HTTP at /mcp<br/>JWT verified per request (ASGI gate + in-tool)"]
    AG["LangGraph Genie agent<br/>Gemini plan -> trusted validation -> MCP tools<br/>(labelled deterministic fallback; approvals = trusted code, mode 'trusted')"]
    CS["CommerceService + CatalogueService<br/>ONE transaction/guardrail layer"]
    W["Order simulator worker (in-process, restart-safe)"]
    G["Guardrails: diet/allergen/city/budget/closed/quantity/stale + injection detector<br/>catalogue descriptions stripped from MCP + model context"]
  end
  DB[("SQLite dev / PostgreSQL prod<br/>RLS on PG; Alembic 0001")]
  UI -- "REST /api/*, Bearer JWT" --> API
  Ext -- "POST /mcp + Bearer JWT" --> MCP
  API --> CS
  MCP --> CS
  API -- "/api/chat" --> AG
  AG -- "real MCP client (ASGI transport, user token)" --> MCP
  AG -. "plan only" .-> LLM[(Gemini API)]
  W --> CS
  G --> CS
  CS --> DB
```

## Data model (12 tables, Alembic `0001_initial`)

`users` (uuid, Argon2id, `is_eval`) 1—1 `user_profiles` (diet check, canonical allergens, city, budget, lat/lng, **`version`** — bumps invalidate open quotes) · 1—1 `carts` (unique user, **`version`**, one restaurant) 1—n `cart_items` (unique cart+dish, qty, price snapshot) · `restaurants` (catalogue ids R001–R120, `is_open` = dataset snapshot) 1—n `dishes` (D0001–D3000, veg check, spice 0–5, allergens + `allergen_data_ok`, app flag `is_available`) · `orders` 1—n `order_items` + `order_status_events` (unique order+status timeline; status check; `total = subtotal + fee` check) · `order_confirmations` (random PK token, user, cart id+version, profile version, quote JSON + SHA-256, renewal fields, expiry) · `conversations` (per-user agent state incl. messages) · `dish_embeddings` (pgvector `vector(384)` HNSW or JSON fallback). Integer INR; UTC timestamps. Transactions: one per call; PG uses `SELECT … FOR UPDATE`, SQLite `BEGIN IMMEDIATE`. RLS enabled on all PG tables with no policies; restricted `twiggy_backend` role (BYPASSRLS, no DDL).

## Request / approval flow

search/add → every call re-evaluates the dish against profile tightened by request extras → `preview_order` re-validates and reprices the whole cart server-side, mints the confirmation bound to (user, cart, cart.version, profile.version, quote hash) → human reads the full quote → `place_order` locks + re-validates + compares the quote hash + conditionally consumes (`UPDATE … WHERE consumed_at IS NULL AND expires_at > now`, rowcount must be 1) in one transaction. Total **> ₹2,000** (not ≥): first call records approval 1 and returns `renewal_id`; only a second call carrying it places the order. Agent auto-order/quote is gated on **dish-name relevance** (never on restaurant-name-only or partial matches — clarification instead). ETA = max prep + ceil(haversine/20 km/h) from profile coords or the city-centre mean; the basis string is in every quote.

## Trade-offs

| Decision | Why | Cost |
|---|---|---|
| One process (API+MCP+worker+SPA) | single guardrail/transaction layer, simple deploy | single instance only (in-memory limiter, in-process worker) |
| Agent → MCP, never direct service | proves tools are the only side-effect path; same auth as external clients | extra hop/latency per tool call |
| Gemini only proposes a validated plan; templates render money | prices/approvals can't be hallucinated | less free-form phrasing |
| Deterministic labelled fallback | exact commerce works without key/quota | keyword parser asks more clarifying questions |
| Confirmation id in backend code | models/catalogue text can't assert approval | external MCP clients must show the quote and collect assent (documented in docs/MCP.md) |
| Descriptions stripped from MCP + model context | untrusted catalogue text can't instruct the agent | some benign descriptions hidden (detector also flags all 8 known injection rows) |
| Voice via browser Web Speech API | zero new deps/backend surface; transcript is just text into the same guarded pipeline | needs HTTPS in production; Chrome/Edge |
| SQLite default | zero-setup dev/tests | no real row locks (PG in prod) |

## Testing & eval evidence

- `pytest`: 108 passed / 3 skipped / 6 failed (the 6 = chat-UX regressions from an un-gated harness rewrite, listed in docs/EVALUATION.md; MCP/commerce/guardrail suites green)
- `evals/run_evals.py`: 40/40 official intents, 0 violations, 5 verified orders — results table in README + details in docs/EVALUATION.md
- Live checks: `/api/health`, guest order journey, voice on HTTPS, MCP Inspector against the deployed `/mcp`

## Deployment

Docker image builds the frontend and runs `alembic upgrade head` + `seed_database` before uvicorn; single replica; env: `APP_ENV=production`, 32+ char `JWT_SECRET`, `GEMINI_API_KEY`/`GEMINI_MODEL=gemini-3.5-flash-lite`, `FRONTEND_URL`/`API_URL` = public https origin. Uptime ping every 5 min keeps it awake through 31 Jan.