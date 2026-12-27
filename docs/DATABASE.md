# Database

Engine: PostgreSQL (psycopg 3) in production, SQLite for isolated local dev/tests. Schema source of truth: `backend/app/database/models.py`; migration `backend/migrations/versions/0001_initial.py` (applied and verified on SQLite and PostgreSQL 15).

| Table | Key points |
|---|---|
| `users` | uuid id, unique e-mail (null for eval users), Argon2id hash, `is_eval` |
| `user_profiles` | diet check, allergens JSON (canonical labels), city, budget>0, lat/lng, `version` (bumped on change → invalidates quotes) |
| `restaurants` | catalogue ids (R001…), `is_open` is the competition snapshot (never derived from the clock), nullable `extra` |
| `dishes` | FK restaurant, checks (veg_type, price>0, prep≥0, **spice 0–5** – the 430 observed zeros are preserved), `allergens` JSON + `allergen_data_ok`, app flag `is_available` default true |
| `carts` / `cart_items` | one cart per user (unique), `version`, one restaurant, unique (cart, dish), qty>0, price snapshot |
| `orders` / `order_items` / `order_status_events` | status check, `total = subtotal + delivery_fee` check, name/price snapshots, unique (order,status) timeline |
| `order_confirmations` | random token PK, user, cart id+version, profile version, quote JSON+hash, `requires_renewal`, approval/consumption/invalidation timestamps |
| `conversations` | per-user Genie state JSON |
| `dish_embeddings` | `vector(384)` (pgvector, HNSW cosine) or JSON fallback, text hash, model |

* Integer INR everywhere; all timestamps timezone-aware UTC (`UTCDateTime`).
* Transactions: one per REST/MCP call (`session_scope`); PostgreSQL uses `SELECT … FOR UPDATE` on cart/confirmation/order rows, SQLite serialises writers with `BEGIN IMMEDIATE`.
* **RLS:** the migration runs `ALTER TABLE … ENABLE ROW LEVEL SECURITY` on every table with no policies (Supabase’s exposed API roles see nothing). The backend connects with `twiggy_backend` (`scripts/sql/create_backend_role.sql`): DML only, `BYPASSRLS`, no DDL. Credentials stay server-side.
* Seeding: `python -m scripts.seed_database` validates then upserts by id (idempotent); JSON is seeded, CSV only cross-checked; closed restaurants are kept; re-seeding never overwrites `is_available`.
* Migrations: `python -m alembic upgrade head` (from `backend/`). Downgrade drops all tables (dev only).
