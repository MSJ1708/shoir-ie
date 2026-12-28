-- REVIEW ONLY. NOT APPLIED to any database. The rollback of REVIEW_ONLY_revoke_public_function_execute.sql.
--
-- Gives EXECUTE back to PUBLIC for the functions of the pgcrypto extension, as they were before. It touches no other function:
-- the Shoir-IE functions stay closed to the browser roles. The explicit grant to service_role that the forward file made is left
-- in place; it changes nothing once PUBLIC has the right again.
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
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO PUBLIC', fn);
  END LOOP;
END $$;
