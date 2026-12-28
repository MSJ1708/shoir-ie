-- REVIEW ONLY. NOT APPLIED to any database. The rollback of REVIEW_ONLY_revoke_public_function_execute.sql.
--
-- Gives EXECUTE back to PUBLIC for the functions of the pgcrypto extension, as they were before. It touches no other function:
-- the Shoir-IE functions stay closed to the browser roles. The explicit grant to service_role that the forward file made is left
-- in place; it changes nothing once PUBLIC has the right again.
--
-- Run it as the role that owns the pgcrypto functions, or a superuser (see the forward file). A role that holds no right on the
-- functions is refused by PostgreSQL ("permission denied"). A role that can run them without owning them only gets a warning
-- from GRANT and changes nothing, so the block ends with a check that raises an error, and rolls the block back, if a browser
-- role still cannot run a function. If pgcrypto is not installed in the database, the block says so (a notice) and changes nothing.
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
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO PUBLIC', fn);
  END LOOP;

  FOR fn IN
    SELECT p.oid::regprocedure
    FROM pg_proc p
    JOIN pg_depend d ON d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e'
    JOIN pg_extension e ON d.refclassid = 'pg_extension'::regclass AND d.refobjid = e.oid
    WHERE e.extname = 'pgcrypto'
  LOOP
    IF NOT has_function_privilege('anon', fn::oid, 'EXECUTE') OR NOT has_function_privilege('authenticated', fn::oid, 'EXECUTE') THEN
      RAISE EXCEPTION 'pgcrypto function % still cannot be run by anon or authenticated. It is owned by %. Run this file as that role or as a superuser.',
        fn, (SELECT proowner::regrole FROM pg_proc WHERE oid = fn::oid);
    END IF;
  END LOOP;
END $$;
