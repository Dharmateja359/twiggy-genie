-- Run ONCE as the database owner (Supabase SQL editor). Creates a restricted login role for the backend.
-- Replace the password placeholder locally; never commit a real password.
CREATE ROLE twiggy_backend LOGIN PASSWORD 'CHANGE_ME_LOCALLY' NOINHERIT;
GRANT USAGE ON SCHEMA public TO twiggy_backend;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO twiggy_backend;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO twiggy_backend;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO twiggy_backend;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO twiggy_backend;
-- RLS is enabled on every table with no policies (anon/authenticated API roles see nothing).
-- The backend role needs to bypass RLS (it is the only trusted reader/writer):
ALTER ROLE twiggy_backend BYPASSRLS;
-- No DDL, no superuser, no CREATE on schema: migrations run with the owner role.
REVOKE CREATE ON SCHEMA public FROM twiggy_backend;
