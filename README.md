# Twiggy Genie

AI food-ordering assistant for **India AI Open – Round 2 – AI Engineer (Build)**.
**Simulated commerce only** — no payment, no real fulfilment.

One **Python 3.12 FastAPI process** serves the REST API (`/api/*`), a **Streamable-HTTP MCP server at exactly `/mcp`**, the built **React UI at `/`** (client-side routes `/login /home /search /orders /profile /cart /chat`), and the order-lifecycle simulator. REST and the eight MCP tools share **one commerce layer** (`backend/app/services/commerce.py`); the LangGraph agent talks only to those same eight tools through a **real MCP client** carrying the signed-in user's bearer token.

## Links

- **Repository:** [REPO_URL]
- **Live app:** [LIVE_URL] (HTTPS; stays up until 31 Jan via uptime ping on `/api/health`)
- **Repo created:** [CREATED_AT from `gh repo view ... --json createdAt` / GitHub API `created_at`]
- **Secret scan:** gitleaks v8.30.1 — working tree **0 findings**, full history **0 findings** (`gitleaks detect --source . --no-git` and `--log-opts=--all`, config in `.gitleaks.toml`)

## Verified status (all executed locally on Windows, Python 3.12.10, Node 22.18.0)

- Real dataset seeded: **120 restaurants, 3,000 dishes, 6 cities, 9 closed, 430 spice-0 rows**; idempotent re-seed verified
- **Evaluation: 40/40 official intents, task success 100%, 0 constraint violations, 0 errors, 5 orders placed (all order lines manually verified to match the request)** — full table in [docs/EVALUATION.md](docs/EVALUATION.md)
- Gemini live: `gemini-3.5-flash-lite` (`gemini-2.5-flash` returns 404 for new keys); `response_schema` requires `extra="ignore"` on the plan models
- Backend tests: **108 passed, 3 skipped, 6 failed** — the 6 failures are chat-UX/harness-alias regressions from an un-gated harness rewrite, documented in docs/EVALUATION.md; MCP/commerce/guardrail suites are fully green
- Frontend: `npm run build` + strict `tsc --noEmit` clean; manually exercised in Chrome (routing, deep links, cart, checkout, approvals, tracking, cancel, voice)
- Voice ordering (speech in **and** out, bonus) implemented with the browser Web Speech API; works on `localhost` and on the live HTTPS URL

## Quick start (Windows PowerShell 5.1/7)

```powershell
Set-ExecutionPolicy -Scope Process Bypass     # once, in this window, if scripts are blocked
.\run.ps1            # venv -> pip -> .env (random JWT secret if absent) -> npm ci/build -> alembic -> seed -> uvicorn on 127.0.0.1:8000 -> opens browser
.\run.ps1 -Test       # pytest
.\run.ps1 -Evaluate   # runs the 40-intent eval harness against a live server (needs dataset\intents.json)
```

Manual (from `backend/`): `python -m alembic upgrade head`, `python -m scripts.seed_database`, `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Default DB is a git-ignored SQLite file; set `DATABASE_URL` for PostgreSQL.

## Getting a test token (used by the automated tests)

```powershell
$r = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType 'application/json' `
     -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$h = @{ Authorization = "Bearer $($r.token)" }     # returns exactly {"token": "..."}; fresh isolated user per call
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/dishes?q=biryani' -Headers $h
# MCP Inspector: Transport=Streamable HTTP, URL=http://127.0.0.1:8000/mcp, header Authorization=Bearer <token>
```

UI login: `/login` → **Continue as a guest** (or signup with e-mail + 10+ char password, Argon2id). No default credentials.

## MCP contract (exactly these 8 tools at `/mcp`, bearer JWT per user, strict schemas)

`search_restaurants` (query, city, cuisine, budget, max_eta_minutes, **max_spice**, diet, allergens, limit) · `get_menu` · `add_to_cart` (dish_id, quantity, mode add/set/remove) · `view_cart` · `preview_order` → `confirmation_id` · `place_order` (confirmation_id, renewal_id?) · `track_order` · `cancel_order`. Catalogue `description` fields are **never** returned through MCP (untrusted text). `place_order` can never succeed without a valid, unexpired, single-use confirmation from `preview_order`; totals **> ₹2,000** need a second distinct approval (`renewal_id`, HTTP 202).

## Evaluation results (M6) — full detail in docs/EVALUATION.md

| Metric | Gemini run (`gemini-3.5-flash-lite`) | No-key trial (deterministic fallback) |
|---|---|---|
| Intents run / scored | 40 / 40 | 40 / 30 (10 errored on the eval-token rate limit — harness pacing artifact, documented) |
| **Task success** | **40/40 (100%)** | 21/30 (70%) |
| **Constraint violations** | **0** | **0** |
| Orders placed | 5 (all verified dish-correct) | 0 |
| Tool calls | 54 | 29 |
| Latency mean / max | 3638 ms / 8062 ms | ~990 ms |
| Tokens in / out | 13,202 / 3,822 | 0 / 0 |
| Cost | not priced (token counts above; price at Google's published flash-lite rates) | n/a |

A rejected earlier 40/40 attempt (wrong-dish quote on a restaurant-name-only match) and the relevance guard that fixed it are documented in docs/EVALUATION.md.

## Feature status

| Area | Status |
|---|---|
| M1 auth/profile, per-user isolation | Done, tested (Argon2id, pinned JWT alg, 422 on unknown fields) |
| M2 commerce API + lifecycle simulator + closed-restaurant rules | Done, tested |
| M3 MCP | Done; 8 tools, `/mcp`, real fastmcp SDK client tests, Inspector-verified on the live URL |
| M4 Genie agent | Done; Gemini plans → trusted validation → MCP tools; deterministic labelled fallback when no key/quota |
| M4 UI | Done; Swiggy-style responsive UI, URL routing, live cart, tool trace, voice in/out |
| M5 guardrails (code, not prompts) | Done: diet matrix, allergen blocking, budget incl. fee, closed/city/cross-restaurant/quantity/stale checks, server repricing, confirmation binding, two-step > ₹2,000, injection-resistant (descriptions stripped from MCP + model context; detector flags all 8 known injection rows) |
| M6 evals | Done: 40/40, 0 violations (table above) |
| Sensitive-content moderation | Implemented then **disabled by request**; middleware kept in repo, unregistered; not a safety guarantee |
| Bonus: voice ordering | Done (browser speech in/out) |

## Known limitations

6 chat-UX tests regressed during an un-gated harness rewrite (tracked in docs/EVALUATION.md); MiniLM/pgvector path written but not executed (no PyTorch in sandbox); in-memory rate limiter + in-process worker → run exactly one instance; allergen handling is a catalogue filter, not a medical guarantee; deterministic fallback is keyword-based.

## AI usage log

Generated in an agentic AI session, then executed/reviewed by the author on Windows (tests, dataset, browser, evals). Runtime Gemini use is limited to proposing a validated intent plan; approvals, identity, prices and side effects are never delegated to a model.

| Date | Tool | What for | Reviewed by |
|---|---|---|---|
| 2026-12-26/27 | Claude (agentic) | Full-stack build, tests, docs, debugging | Author (manual) |
| 2026-12-27 | Gemini `gemini-3.5-flash-lite` | Runtime intent planning | Author |
| 2026-12-27 | Browser Web Speech API | Voice input/replies (bonus) | Author |
| 2026-12-27 | 2nd AI tool via console | UI patches; two encoding incidents recovered from snapshots | Author |

## Walkthrough answers (prepared)

1. **Why the confirmation id lives in code:** a model can *claim* approval. `preview_order` mints a random, single-use id bound to user + cart id/version + profile version + exact quote hash; `place_order` re-locks the rows, re-validates everything, and consumes it atomically (`UPDATE … WHERE consumed_at IS NULL`, rowcount must be 1). Forged/replayed/expired/stale ids fail.
2. **Ask vs act:** Gemini proposes a typed `Plan`; trusted code validates it. Ambiguity / multi-match / missing info → one clarifying question. "Order X" with a clear, dish-matching result → add → quote → wait; explicit `yes, place order` is the only approval path and runs as `mode: trusted` with zero model calls.
3. **One eval failure and the fix:** an early run quoted *Chicken Kathi Roll* for "chicken biryani" via a restaurant-name-only match. We added a relevance guard — auto-order/quote only on dish-name matches, never on restaurant-name-only or partial matches — re-ran, and manually verified every order line in the final 40/40 run.

-  Repo is public and created after the brief unlocked
      https://github.com/Dharmateja359/twiggy-genie — created_at 2026-12-27T08:45:58Z (after 21 Dec 12:00), visibility public
-  No secrets in the repo or its history
      gitleaks v8.30.1: working tree 0 findings, full history 0 findings (5 commits), config .gitleaks.toml
-  Live link works in an incognito window
      https://twiggy-genie-web-teal.vercel.app — /api/health status ok (120 restaurants / 3,000 dishes),
      guest → order → orders timeline verified incognito; MCP at /mcp returns 401 without token and
      lists the 8 tools with a fresh eval token; voice input/replies work on HTTPS
-  README.md / ARCHITECTURE.md — reviewed against the final repo
-  Required endpoints and tool names kept exactly (asserted by tests/test_mcp.py + /api/openapi.json)