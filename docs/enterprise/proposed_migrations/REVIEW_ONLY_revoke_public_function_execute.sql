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
-- Who must run it: the role that OWNS the pgcrypto functions, or a superuser. pgcrypto is a trusted extension: a role that is not
-- a superuser can create it, and then its functions belong to the bootstrap superuser. REVOKE and GRANT run by another role that
-- can run the functions (today it can, through PUBLIC) print a warning ("no privileges could be revoked") and change nothing,
-- and the statement still ends without an error (shown on the local replay with a non-superuser role). So the
-- block ends with a check. If a pgcrypto function can still be run by anon or authenticated, or cannot be run by service_role,
-- it raises an error and the whole block is rolled back. Read the owner first:
--   select distinct p.proowner::regrole from pg_proc p join pg_depend d on d.objid = p.oid and d.deptype = 'e'
--     join pg_extension e on e.oid = d.refobjid where e.extname = 'pgcrypto';
--
-- Who loses the right: PUBLIC is every role, so every role that could run these functions only through PUBLIC loses it. That is
-- every role except the owner, a superuser and service_role (the one role that gets an explicit grant below). A role of the
-- project that calls crypt, gen_salt, digest, hmac or a pgp_ function in SQL (a migrator, a reporting role, a platform role) gets
-- "permission denied" afterwards, unless it is given EXECUTE first. No migration and no Edge Function in supabase/ of this
-- repository calls them in SQL (read); the roles and functions that are not in the repository are unknown, so look before the run.
--
-- On a hosted project: the role that you can sign in as is usually not a superuser, and the platform may own the extension's
-- functions (NOT checked). Then this file stops at its own check below and changes nothing. That is safe. It also means the
-- exposure above cannot be closed with this file there; decision D-17 says what to decide in that case.
--
-- If pgcrypto is not installed in the database, the block says so (a notice) and changes nothing.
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
  IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pgcrypto') THEN
    RAISE NOTICE 'pgcrypto is not installed in this database. Nothing was changed.';
    RETURN;
  END IF;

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

  -- Did it work? A role that does not own the function gets only a warning above, so look at the result.
  FOR fn IN
    SELECT p.oid::regprocedure
    FROM pg_proc p
    JOIN pg_depend d ON d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e'
    JOIN pg_extension e ON d.refclassid = 'pg_extension'::regclass AND d.refobjid = e.oid
    WHERE e.extname = 'pgcrypto'
  LOOP
    IF has_function_privilege('anon', fn::oid, 'EXECUTE') OR has_function_privilege('authenticated', fn::oid, 'EXECUTE') THEN
      RAISE EXCEPTION 'pgcrypto function % can still be run by anon or authenticated. It is owned by %. Run this file as that role or as a superuser. Nothing was changed.',
        fn, (SELECT proowner::regrole FROM pg_proc WHERE oid = fn::oid);
    END IF;
    IF NOT has_function_privilege('service_role', fn::oid, 'EXECUTE') THEN
      RAISE EXCEPTION 'pgcrypto function % cannot be run by service_role, which the Edge Function needs. Nothing was changed.', fn;
    END IF;
  END LOOP;
END $$;
