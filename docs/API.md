# REST API

Interactive OpenAPI: `GET /api/docs` (UI) and `/api/openapi.json`. All routes except health/auth/eval-token/cities need `Authorization: Bearer <JWT>`.
Requests are strict: unknown JSON fields (`user_id`, `price`, `total`, …) and unknown query parameters → **422 `UNEXPECTED_FIELD`/`VALIDATION_ERROR`**. Quantities/budgets must be real integers (no `"2"`).

## Errors (all of them)
```json
{"error": {"code": "BUDGET_EXCEEDED", "message": "human readable", "details": {"total": 530, "budget": 500}}}
```
`401` UNAUTHENTICATED / INVALID_TOKEN / TOKEN_EXPIRED / USER_NOT_FOUND / INVALID_CREDENTIALS · `404` NOT_FOUND (also for other users’ resources) · `409` business refusals
(CITY_MISMATCH, RESTAURANT_CLOSED, DISH_UNAVAILABLE, DIET_VIOLATION, ALLERGEN_CONFLICT, ALLERGEN_DATA_UNRELIABLE, CROSS_RESTAURANT, BUDGET_EXCEEDED, CART_EMPTY, STALE_CART, PRICE_CHANGED, CONFIRMATION_USED/INVALIDATED, NOT_CANCELLABLE, ALREADY_CANCELLED) ·
`410` CONFIRMATION_EXPIRED · `422` validation (INVALID_QUANTITY, QUANTITY_LIMIT, INVALID_ALLERGENS, INVALID_DIET, WEAK_PASSWORD…) · `428` RENEWED_APPROVAL_REQUIRED · `429` RATE_LIMITED · `500` INTERNAL_ERROR (generic, with request id; no stack traces).

## ID meanings
Restaurant `R001–R120`, dish `D0001–D3000` (catalogue ids preserved). **Cart item id** = integer row id from `GET /api/cart` (used by PATCH/DELETE). Order id `ORD-XXXXXXXXXX`.
`confirmation_id` = `cfm_…` unpredictable single-use token from `POST /api/orders/preview`; `renewal_id` = `rnw_…` token returned by the first approval of a > ₹2,000 order.

| Method & path | Body / query | Success |
|---|---|---|
| `POST /api/auth/signup` | `{email, password(10–128), display_name?, diet?, allergens?, city?, budget?, lat?, lng?, delivery_address?}` | 201 `{token, token_type, user, profile}` |
| `POST /api/auth/login` | `{email, password}` | `{token, …}` |
| `GET /api/auth/me` | – | `{user, profile}` |
| `PUT /api/profile` | any of `diet(veg|jain|eggetarian|nonveg), allergens[], city, budget(int ₹), lat, lng, delivery_address, display_name` | `{profile}` (bumps `version`, invalidates open quotes) |
| `POST /api/eval/token` | `{diet?, allergens?, city?, budget?}` | exactly `{"token": "<jwt>"}`; fresh isolated user per call |
| `GET /api/restaurants` | `id, q, city, cuisine, is_open, limit(≤200), offset` | `{total, items[]}` |
| `GET /api/restaurants/{id}` | – | restaurant (+distance, travel minutes; injected descriptions withheld: `description:null, description_withheld:true`) |
| `GET /api/restaurants/{id}/menu` | `diet, allergens(csv), max_spice, budget` | `{restaurant, dishes[], hidden_count, hidden_reasons, applied_constraints}` |
| `GET /api/dishes` | `id, q, city, restaurant_id, cuisine, diet, allergens, max_spice, min_spice, budget(incl. fee), max_eta, available, limit(≤100), offset` | `{total, match_mode, applied_constraints, items[]}` |
| `GET /api/cart` | – | `{cart_id, version, restaurant, items[], subtotal, delivery_fee, total, eta, issues[], can_checkout, limits}` |
| `POST /api/cart/items` | `{dish_id, quantity=1}` | 201 cart |
| `PATCH /api/cart/items/{id}` | `{quantity ≥ 1}` | cart |
| `DELETE /api/cart/items/{id}` | – | cart |
| `POST /api/orders/preview` | – | `{success, restaurant, items[{dish_id,name,quantity,unit_price,line_total}], subtotal, delivery_fee, total, estimated_delivery_minutes, eta_basis, requires_confirmation, requires_renewed_approval, expires_at, confirmation_id}` |
| `POST /api/orders` | `{confirmation_id, renewal_id?}` | 201 `{placed:true, order}`; **202** `{placed:false, requires_renewed_approval:true, renewal_id}` for first approval of > ₹2,000 |
| `GET /api/orders` | `limit` | `{items[]}` (history, newest first) |
| `GET /api/orders/{id}` | – | order |
| `GET /api/orders/{id}/track` | – | order + `timeline[{status, at, note}]`, `remaining_steps`, `cancellable` |
| `POST /api/orders/{id}/cancel` | – | tracked order (`CANCELLED`) or 409 |
| `POST /api/chat` | `{message(≤1000), conversation_id?}` | `{conversation_id, reply, outcome, mode, model, usage, cards[], cart, preview, order, pending, trace[], latency_ms}` |
| `GET /api/chat/{conversation_id}` | – | `{messages[], pending}` |
| `GET /api/cities` (public) | – | `{cities[]}` |
| `GET /api/health` (public) | – | `{status, database_ok, catalogue{restaurants,dishes}, order_worker, gemini_configured, mcp_path}` |

Fee: `DELIVERY_FEE_INR` (₹30) per non-empty cart. Budget = subtotal + fee. **ETA** = `max(prep_minutes) + ceil(haversine_km / DEFAULT_DELIVERY_SPEED_KMPH × 60)`; origin = profile lat/lng if set, otherwise the mean restaurant coordinate of the city (“city-centre estimate”); the basis string is returned with every ETA.
`outcome` values from chat: `answered, added, previewed, needs_second_approval, ordered, needs_confirmation, cancelled, tracked, clarification, not_found, blocked, refused, declined, error`.

SPA fallback note: GET /login /home /search /orders /profile /cart /chat → 200 HTML (deep links + refresh work); unknown /api/* → 404 JSON.
/api/dishes parameter table must include min_spice, max_spice, budget (incl. fee), max_eta, available — pull the authoritative list from /api/openapi.json while the server runs.
Moderation line (matches fact a): "Sensitive-content middleware exists in app/middleware/moderation.py but is intentionally NOT registered in the current build (disabled); not a safety guarantee."