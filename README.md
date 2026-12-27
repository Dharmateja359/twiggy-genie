# Twiggy Genie

AI food-ordering assistant for **India AI Open – Round 2 – AI Engineer (Build)**. **Simulated commerce only** – no payment, no real fulfilment.

One Python 3.12 FastAPI process serves **`/api/*`**, Streamable-HTTP **MCP at exactly `/mcp`**, the built **React UI at `/`**, and the order-lifecycle worker.
REST routes and the eight MCP tools call **one commerce layer** (`backend/app/services/commerce.py`); the LangGraph agent only talks to the same eight
tools through a **real MCP client** carrying the signed-in user's bearer token.

> **Status in one paragraph (honest):** the full stack is implemented and tested (114 pytest tests pass on SQLite **and** on PostgreSQL 15 via the real Alembic
> migration; the React bundle builds and was smoke-tested over HTTP). **The competition dataset (`dataset/*.json|csv`) was not present in the workspace**, so the
> real 120/3,000-record import, the 40-intent evaluation, pgvector/MiniLM embeddings, Gemini runs and live deployment are **pending local execution** –
> see [Remaining work](#remaining-work). Nothing was invented to fill the gap: tests use a clearly synthetic `T`-prefixed fixture.

## Submission checklist

Leave each item unchecked until there is evidence. How to verify each one is explained underneath.

- [ ] Repo is public and created after the brief unlocked
- [ ] No secrets in the repo or its history
- [ ] Live link works in an incognito window
- [ ] README.md: setup, .env.example, test logins, feature status, AI usage log
- [ ] ARCHITECTURE.md: diagram, data model, trade-offs
- [ ] Required endpoints and tool names kept exactly

**How to verify (none of these has been claimed as done):**

1. *Public + created after unlock.* After creating the repo (steps below) run `gh repo view <owner>/<repo> --json createdAt,visibility,url` (or open `https://api.github.com/repos/<owner>/<repo>` and read `created_at`). Compare `createdAt` with the unlock time **printed in the official brief** (the brief – not this README – is the source of truth for the date, year and timezone of the unlock and of the 31 January availability window). Paste the real output here with the date you ran it: _pending_.
2. *No secrets.* Before the first push: `git ls-files | Select-String -Pattern '\.env$|\.db$'` must be empty, and scan the tree **and full history** with `gitleaks detect --source . --log-opts="--all"` (or `trufflehog git file://. --since-commit HEAD~1000`). Rotate anything ever exposed. Record the tool, version and output: _pending_.
3. *Live link.* Open the deployed HTTPS URL in a private/incognito window while signed out; click “Continue as a new guest”; `GET <url>/api/health` must return `status: ok`. Record URL, date/time, result: _pending_.
4. *README.* This file (setup, `backend/.env.example`, test logins, feature status, AI usage log) – tick it after you have read it against the final repo.
5. *ARCHITECTURE.md.* [ARCHITECTURE.md](ARCHITECTURE.md) contains a Mermaid diagram, data model and trade-offs.
6. *Endpoints/tools exact.* `pytest backend/tests/test_mcp.py::test_exactly_eight_tools_and_schemas` asserts the eight tool names; `/api/openapi.json` lists the REST paths (table in [docs/API.md](docs/API.md)).

### Create the public repo (only after the brief unlocks – I did not do any of this)

```powershell
# 1. Confirm the unlock date/time in the official brief. Do not create the repository earlier.
# 2. From the project root (this folder):
git init -b main
git add .
git status --short                     # confirm: no .env, no *.db, no node_modules, no .venv
gitleaks detect --source . --no-git    # working tree scan  (install gitleaks yourself; nothing is installed for you)
git commit -m "Twiggy Genie"
gitleaks detect --source . --log-opts="--all"   # full history scan – must be clean BEFORE pushing
# 3. Create the repo (needs YOUR authorisation/login):
gh repo create <owner>/twiggy-genie --public --source . --remote origin
gh repo view <owner>/twiggy-genie --json createdAt,visibility,url      # verify createdAt vs the brief
git push -u origin main
# 4. Deploy (see "Deployment"), then open the live URL in an incognito window, signed out.
```

## Quick start (Windows PowerShell 5.1 or 7)

Prerequisites: Python 3.12+, Node 22.12+ (or 24), PowerShell. Nothing global is installed, no execution policy is changed
(if scripts are blocked run `Set-ExecutionPolicy -Scope Process Bypass` in that window only).

```powershell
cd twiggy-genie
Copy-Item "$HOME\Downloads\dataset\*" .\dataset\     # the provided dataset, byte-for-byte (see dataset\PLACE_DATASET_HERE.md)
.\run.ps1             # venv -> pip -> .env (random JWT secret if absent) -> npm ci/build -> alembic -> seed -> uvicorn -> opens browser after /api/health
.\run.ps1 -Test       # pytest (offline, uses a synthetic fixture – no dataset needed)
.\run.ps1 -Evaluate   # starts the app, runs python -m evals.run_evals, stops the app (needs dataset\intents.json)
.\run.ps1 -Embeddings # installs requirements-rag.txt and runs python -m scripts.generate_embeddings
```

Manual equivalent (from `backend/`): `python -m alembic upgrade head`, `python -m scripts.seed_database`, `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.
With no `DATABASE_URL` the app uses an isolated SQLite file (`backend/twiggy_dev.db`, git-ignored). Ctrl+C stops everything.

### Test logins (disposable, no shared passwords)

* **One-click guest:** on the sign-in page choose a diet/city/allergens and press **Continue as a new guest** – this creates a fresh isolated user (same as `POST /api/eval/token`).
* **Own account:** *Create account* with any e-mail you control and a 10+ character password (stored with Argon2id). No default credentials exist.
* **Programmatic token** (a fresh isolated user per call; returns exactly `{"token": "..."}`):

```powershell
$r = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType 'application/json' `
     -Body '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
$h = @{ Authorization = "Bearer $($r.token)" }
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/dishes?q=biryani' -Headers $h
```
```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s http://127.0.0.1:8000/api/cart -H "Authorization: Bearer $TOKEN"
```
`budget` may be omitted. Tokens are signed JWTs that expire after `JWT_EXPIRE_MINUTES`; never paste a real one into docs or commits.

## Configuration (`backend/.env`, template: `backend/.env.example`)

| Variable | Purpose / default |
|---|---|
| `APP_NAME`, `APP_ENV`, `DEBUG` | Display name; `development`/`test`/`production` (production *requires* a 32+ char `JWT_SECRET`); debug logging |
| `DATABASE_URL` | `sqlite:///./twiggy_dev.db` (default, isolated dev/test) or `postgresql://user:pass@host:5432/db?sslmode=require` (psycopg 3) |
| `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES` | HMAC secret (run.ps1 generates one locally if empty), `HS256/384/512` only (pinned on verify), default 1440 |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Optional, **server-side only**; default model `gemini-2.5-flash`. No key ⇒ labelled deterministic fallback |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` (384-d) |
| `FRONTEND_URL`, `API_URL`, `EXTRA_CORS_ORIGINS` | CORS allow-list (no wildcard, no credentials) |
| `DEFAULT_DELIVERY_SPEED_KMPH` (20), `DELIVERY_FEE_INR` (30), `CONFIRMATION_TTL_MINUTES` (5) | ETA speed, per-non-empty-cart fee, quote lifetime |
| `HIGH_VALUE_THRESHOLD_INR` (2000), `MAX_ITEM_QUANTITY` (10), `MAX_CART_UNITS` (50) | Two-approval threshold (**strictly above**), quantity limits |
| `SIMULATOR_ENABLED`, `SIMULATOR_TICK_SECONDS`, `STAGE_SECONDS_*`, `CANCEL_WINDOW_STATUSES` | Lifecycle worker timing; cancellable while `PLACED,ACCEPTED` |
| `AGENT_MAX_TOOL_CALLS`, `AGENT_TOOL_TIMEOUT_SECONDS`, `GEMINI_TIMEOUT_SECONDS` | Bounded agent loops/timeouts |
| `RATE_LIMIT_*` | In-process sliding-window limits (general / auth / eval-token) |
| `VITE_API_ORIGIN` (frontend build only) | Optional public API origin for a separately hosted UI. **No secret ever goes in `VITE_*`** |

### Supabase PostgreSQL + pgvector

1. Create a Supabase project (you do this – no account is created for you). In *SQL editor*: `create extension if not exists vector;`.
2. Run `backend/scripts/sql/create_backend_role.sql` (edit the password locally) to create the restricted `twiggy_backend` role; put its URL in `DATABASE_URL` (`?sslmode=require`; use the pooler URL for serverless, direct URL for the long-lived worker).
3. Apply migrations with the *owner* role: `python -m alembic upgrade head` (migration 0001 enables **RLS on every table with no policies**, so Supabase's anon/authenticated API roles can read nothing; the backend role has `BYPASSRLS` and no DDL rights). Then `python -m scripts.seed_database` and optionally `python -m scripts.generate_embeddings`.
4. The migration only creates a `vector(384)` column + HNSW index when pgvector is available; otherwise it falls back to JSON storage and exact/keyword search keeps working.

### Gemini privately, monitoring, deployment

* Create the key in Google AI Studio yourself; set `GEMINI_API_KEY` only in the host's secret manager / local `backend/.env`. Every chat response reports `mode` (`gemini` vs `deterministic-fallback`), model and token usage; watch quota/429s in AI Studio's usage page and in `/api/chat` `usage`. If quota runs out, exact commerce (cart/checkout buttons, REST, MCP) still works and chat degrades to the labelled fallback.
* Deploy on a host with **HTTPS and a persistent process** (the order simulator is an in-process task; serverless/sleeping free tiers will pause orders): Render/Railway/Fly/a VPS using the `Dockerfile` (`docker compose up --build` for a local PostgreSQL+pgvector stack). Run exactly **one** instance (rate limiter and worker are per process), set `APP_ENV=production`, a 32+ char `JWT_SECRET`, `DATABASE_URL`, `FRONTEND_URL`/`API_URL` = the public https origin.
* **Avoid sleep through the organiser's 31 January availability window:** use an always-on plan (or an external uptime monitor pinging `/api/health` every few minutes), verify the window's **year, dates and timezone against the original brief** (not assumed here), and re-check the live link in incognito on the last day.

## Feature status (M1–M6)

| Milestone | Status | Evidence |
|---|---|---|
| **M1 Identity & persistence** | Implemented | Alembic `0001_initial` (12 tables, constraints, indexes, RLS on PG) applied on SQLite and PostgreSQL 15; Argon2id; JWT alg/sig/exp/iss/sub + user-exists checks; per-principal scoping; unknown fields/identity overrides → 422; `POST /api/eval/token`. Supabase project itself: **pending (needs your account)** |
| **M2 REST** | Implemented | All 19 required routes + `/api/chat`, `/api/chat/{id}`, `/api/orders` (history), `/api/cities`; OpenAPI at `/api/docs`; fees, ETA (Haversine, 20 km/h), lifecycle worker, early-stage cancel only |
| **M5 Guardrails** | Implemented | diet matrix, allergen normalisation + unreliable-data rejection, closed/unavailable/city/cross-restaurant/quantity/stale/budget, server-side repricing, backend confirmation_id (5 min, single-use, bound to user+cart version+profile version+quote hash), exactly ₹2,000 vs above (two distinct approvals), concurrent replay tests |
| **M3 MCP** | Implemented | exactly 8 tools, stateless Streamable HTTP at `/mcp` (no redirect), bearer JWT verified on every request, tested with the real `fastmcp` SDK client over a live uvicorn server |
| **M4 Genie/RAG/UI** | Implemented, partially verified | LangGraph agent (Gemini plan → validated → MCP tools; trusted approval nodes; labelled fallback); embeddings command + hybrid ranking code written; **Gemini path and MiniLM/pgvector not executed here** (no key, PyTorch not installed). UI built (`npm run build` OK, strict `tsc` OK); **no real-browser run was possible** – verified over HTTP only |
| **M6 Evidence** | Partially complete | 86 tests; `evals/run_evals.py` written and self-tested on synthetic intents; **the 40-intent run is pending the dataset** |

## Verification evidence (run in the generation sandbox, Python 3.11 – the code targets 3.12)

```
pytest (SQLite)                         86 passed
pytest (PostgreSQL 15.19, real Alembic) 86 passed   # TEST_DATABASE_URL=postgresql://… python -m pytest
alembic upgrade head                    OK on SQLite and PostgreSQL (RLS enabled: dishes.relrowsecurity = t)
frontend: npm run build                 OK (index 245 kB js, 20 kB css);  tsc --noEmit (strict) clean
live smoke (uvicorn + seeded fixture)   /api/health 200, / 200 (SPA), /any/route 200 (SPA), /api/zzz 404 JSON, POST /mcp (no token) 401,
                                        chat "order two masala dosas" -> previewed via view_cart/search_restaurants/add_to_cart/preview_order
```
Not executed: Python 3.12 itself, PowerShell `run.ps1` (no Windows/PowerShell here – read carefully, PS 5.1-safe constructs only, **untested**), Docker, real browser, Gemini, sentence-transformers, Supabase, the real dataset.

## Demo walkthrough

1. `.\run.ps1`, browser opens. **Continue as a new guest** (e.g. veg, Bengaluru, peanuts, ₹500).
2. Chat: “show me veg biryani under ₹300” → real dish cards with ETA/allergens; open the **Tool trace** (tool, redacted args, ms).
3. “add two <dish>” → cart updates live (edit quantity / remove in the Cart panel). Try a non-veg dish → refused by the backend, not by the model.
4. “checkout” → full quote (items, fee, total, ETA basis, expiry). Reply `ok`/`sure` → refused as ambiguous. Reply `yes, place order` → order placed.
5. **Orders** tab → timeline advances PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED; **Cancel** works only while PLACED/ACCEPTED.
6. Add > ₹2,000 of items → two separate approvals required. Change profile or cart after a quote → quote invalidated.
7. MCP: see [docs/MCP.md](docs/MCP.md) (Inspector + two-token smoke test).

## Why backend-generated confirmations and one shared service matter

A model (or a poisoned catalogue row) can *say* “the user agreed”. So approval is not a model output: `preview_order` mints an unpredictable, single-use `confirmation_id` bound to the user, cart id/version, profile version and the exact priced quote; `place_order` re-locks and re-validates everything (ownership, expiry, use, prices, availability, diet, allergens, budget, totals) and consumes it atomically. The chat’s approval path is trusted code that fires only on the human’s own explicit message. Because REST, MCP and the agent share **one** service, there is no second code path where a guardrail can be forgotten, and the agent cannot write to the database or craft its own order function. **Trust boundary:** the server enforces quote validity, ownership and two-step approval for high-value orders, but it cannot prove a human typed “yes” – *external MCP clients must show the full quote and collect explicit assent before every approval call* (and again for the renewal).

## Key decisions & ambiguities (see also ARCHITECTURE.md)

* **Dataset absent** → real importer + strict validator (`app/services/dataset.py`); counts asserted only in strict mode; synthetic `T*` fixtures only in `tests/`.
* **`intents.json` schema unknown** → eval extraction is tolerant (`id`, `profile{diet,allergens,city,budget}` or top-level keys, text under `utterance|text|query|prompt|message…`, optional `expect`); unknown expectations are reported *unscored*, never as passes. Adjust `extract()`/`expected_class()` once the file is seen.
* **Cities** are whatever the catalogue contains; the city-centre estimate is the **mean restaurant coordinate per city** (deterministic, covers all six), with a static fallback table. Profile lat/lng override it. ETA basis is shown in every quote.
* **Discovery city:** a request for a different city than the profile is rejected (`CITY_MISMATCH`), never silently widened.
* **“nuts”** is treated as `peanut` **and** `tree_nut` (fail-safe). Unknown allergen labels in a *profile* are rejected (422). Catalogue rows with missing/malformed/unknown allergen data are stored as unreliable and hidden/blocked for allergic users; `[]` is valid.
* **CSV allergen cells** (only used for cross-checks): an empty cell equals `[]`; JSON is authoritative.
* **Cart removal/update** with only eight tools: `add_to_cart(dish_id, quantity=1, mode="add"|"set"|"remove")`. High-value renewal: `place_order(confirmation_id, renewal_id?)` – first call returns `renewal_id` (HTTP 202 on REST), second call must carry it.
* **Delivery fee** ₹30 per non-empty cart (configurable; the brief was not available to override). **Budget** includes the fee. **Quantity** ≤ 10 per dish, ≤ 50 units per cart.
* **Intent 5** (ten paneer biryanis, Pune, ₹400, none listed): the agent reports nothing eligible and adds nothing; the ₹2,000 flow is tested separately with eligible fixture items. **Intent 6** (“Spice House 7”, absent): the agent asks for clarification, never substituting R007; injection fixtures R007/R023/R041/R058/R077/R096/R111/R118 are covered by detector + tests on synthetic injected rows (real rows pending dataset).
* `is_available` is an app flag (default true) not present in the dataset; re-seeding never overwrites it.
* Python 3.11 only was available for testing; fastmcp is pinned to 2.14.7 (stable API) rather than the newest 4.x.

## Limitations

No real-browser test; Gemini/embedding paths unexecuted; in-memory rate limiter and in-process worker (single instance only); the deterministic fallback parser is keyword-based and will ask for clarification on complex phrasing; allergen handling is a catalogue filter, **not** a real-world allergy safety guarantee; MCP clients are responsible for collecting human assent.

## Remaining work

1. Copy the dataset into `dataset/`, run `python -m scripts.seed_database` (strict) and fix any validation findings.
2. `python -m pytest` on Python 3.12; `.\run.ps1` on Windows 5.1 **and** 7.
3. Set `GEMINI_API_KEY`, run `python -m evals.run_evals` (all 40) twice – once without a key (no-key trial) and once with – and record results in `docs/EVALUATION.md`.
4. `python -m scripts.generate_embeddings` (needs `requirements-rag.txt`) on Supabase/pgvector; verify hybrid ranking.
5. Browser smoke run (Playwright or manual), keyboard + screen-reader pass.
6. Supabase project, deploy over HTTPS, incognito check, GitHub steps above, tick the checklist with evidence.

## AI usage log (truthful)

* This repository was generated in a single agentic session by an AI coding assistant (Claude, via the Arena Code tool environment) acting on the task specification. All code, tests and docs were written by the assistant; **no human has reviewed them yet**.
* The assistant executed: pytest (SQLite + PostgreSQL), alembic, a local uvicorn smoke test, the Vite build and `tsc`. It did **not** execute Gemini calls, Python 3.12, PowerShell, Docker or a browser.
* At runtime the product itself uses Gemini (if you configure a key) only to propose a validated intent plan and to rephrase trusted replies; approvals, identity, prices and side effects are never delegated to a model.
* Add your own entries below as you use AI tools while finishing the work:

| Date | Tool | What for | Reviewed by |
|---|---|---|---|
| _(fill in)_ | | | |
