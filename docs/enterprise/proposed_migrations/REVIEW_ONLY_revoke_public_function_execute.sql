-- REVIEW ONLY. NOT APPLIED to any database. Needs the owner's approval before it goes into supabase/migrations.
--
-- Why: 20260925093546_shoir_persistence_security.sql runs CREATE EXTENSION pgcrypto without a schema, and on the local replay
-- the 36 pgcrypto functions land in schema public with the default EXECUTE for PUBLIC. So `anon` and `authenticated` can call
-- them. They read no table, but crypt(text, gen_salt('bf', 31)) is expensive on purpose: a caller who may use them through
-- the Data API can spend server time without signing in. Whether the hosted project puts pgcrypto in `public` or in
-- `extensions` has NOT been checked; check it first (select extnamespace::regnamespace from pg_extension where extname='pgcrypto').
--
-- What it does: removes EXECUTE on every function in public from PUBLIC, anon and authenticated, keeps it for service_role
-- (the Edge Function's role, which the shoir_* functions run as), and makes that the default for functions made later.
-- Checked locally by tests/test_rls_adversarial_postgres.py against a replay of the tracked migrations.
--
-- Rollback: GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO service_role;
