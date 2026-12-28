-- REVIEW ONLY. NOT APPLIED to any database. Needs the owner's approval before it goes into supabase/migrations.
--
-- Why: 20260925093546_shoir_persistence_security.sql runs CREATE EXTENSION pgcrypto without a schema, and on the local replay
-- the 36 pgcrypto functions land in schema public with the default EXECUTE for PUBLIC. So `anon` and `authenticated` can run
-- them in SQL. They read no table, but crypt(text, gen_salt('bf', 31)) is expensive on purpose. Whether a browser role can reach
-- them through the Data API has NOT been tested (most of them take two or more unnamed parameters). Whether the hosted
-- project puts pgcrypto in `public` or in `extensions` has NOT been checked; check it first:
--   select extnamespace::regnamespace from pg_extension where extname = 'pgcrypto';
--
-- What it does: for each function that belongs to the pgcrypto extension, wherever the extension was installed, removes EXECUTE
-- from PUBLIC, anon and authenticated, and gives it to service_role (the Edge Function's role, which had it through PUBLIC).
-- It touches no other function.
--
-- What it does NOT do: it does not cover a function made later. In PostgreSQL the right of PUBLIC to run a new function is built
-- in, and ALTER DEFAULT PRIVILEGES ... IN SCHEMA public REVOKE ... cannot remove it (tested on the replay). A new function must
-- revoke EXECUTE from PUBLIC itself, as the migrations of the Shoir-IE functions do. tests/test_rls_adversarial_postgres.py fails
-- when a new Shoir-IE function in public can be run by a browser role. Another extension installed into `public` has the same
-- layout; this file does not touch it.
--
-- Rollback: REVIEW_ONLY_revoke_public_function_execute_ROLLBACK.sql, which gives EXECUTE back to PUBLIC for the pgcrypto
-- functions only. Do not use GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC: it also opens the five Shoir-IE
-- functions, which are closed on purpose.
--
-- Checked locally by tests/test_rls_adversarial_postgres.py against a replay of the tracked migrations.
DO $$
DECLARE
  fn regprocedure;
BEGIN
  FOR fn IN
    SELECT p.oid::regprocedure
    FROM pg_proc p
    JOIN pg_depend d ON d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e'
    JOIN pg_extension e ON d.refclassid = 'pg_extension'::regclass AND d.refobjid = e.oid
    WHERE e.extname = 'pgcrypto'
  LOOP
    EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC, anon, authenticated', fn);
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role', fn);
  END LOOP;
END $$;
