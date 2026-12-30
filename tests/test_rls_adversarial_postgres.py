"""Attacks on the database boundary of a replay of the tracked migrations (FU-8, V11A-5.2, SEC tenant isolation).

Customer data is reachable only through the Edge Function, which uses ``service_role``. These tests act as the two roles a
browser can become, ``anon`` and ``authenticated``, with a forged token claim, and try to read, change, add and delete
another customer's rows. Two layers are checked separately: the table grants, and row level security alone (the grants are put
back by hand inside a transaction that is rolled back, as a wrong grant would). Needs the disposable local PostgreSQL;
this is a local replay, not the hosted Supabase project.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import pytest

import migration_replay as replay

psycopg2 = replay.psycopg2
pytestmark = pytest.mark.skipif(
    not replay.DATABASE_URL or psycopg2 is None,
    reason="requires the isolated local shoir_test PostgreSQL integration workflow",
)

DATABASE = "shoir_rls_adversarial_test"
ROLES = ("anon", "authenticated")
PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
PROPOSED = Path(__file__).resolve().parents[1] / "docs" / "enterprise" / "proposed_migrations" / "REVIEW_ONLY_revoke_public_function_execute.sql"
ROLLBACK = PROPOSED.with_name("REVIEW_ONLY_revoke_public_function_execute_ROLLBACK.sql")
# The tables that hold a customer's rows, with the rows put there by the seed (two synthetic customers each).
SEEDED = {
    "shoir_accounts": 2,
    "shoir_sessions": 2,
    "shoir_workspace_states": 2,
    "shoir_platform_records": 2,
}
CALLED_BY_THE_EDGE_FUNCTION = {
    "shoir_check_login_throttle(text,text,integer,integer,integer)",
    "shoir_create_registration_request(text,text,text,text,text,text,text,text)",
    "shoir_finalize_subscription_request(bigint,text)",
}
OUR_FUNCTIONS = {
    "shoir_check_login_throttle(text,text,integer,integer,integer)",
    "shoir_cleanup_sessions()",
    "shoir_create_registration_request(text,text,text,text,text,text,text,text)",
    "shoir_finalize_subscription_request(bigint,text)",
    "shoir_require_legal_acceptance_before_approval()",
}


@pytest.fixture(scope="module")
def db():
    conn = replay.replay(DATABASE)
    with conn.cursor() as cur:
        for name in ("a", "b"):
            cur.execute(
                "INSERT INTO public.shoir_accounts (username, username_lc, password_hash, role, tier, created_at, subscription_expires_at)"
                " VALUES (%s, %s, %s, 'user', 'Starter', now(), now() + interval '30 days')",
                (f"synthetic-tenant-{name}", f"synthetic-tenant-{name}", f"synthetic-hash-{name}"),
            )
            cur.execute(
                "INSERT INTO public.shoir_sessions (token_hash, username_lc, expires_at) VALUES (%s, %s, now() + interval '1 hour')",
                (f"synthetic-token-{name}", f"synthetic-tenant-{name}"),
            )
            cur.execute(
                "INSERT INTO public.shoir_workspace_states (username_lc, state_json) VALUES (%s, %s)",
                (f"synthetic-tenant-{name}", json.dumps({"secret": f"SECRET-{name.upper()}"})),
            )
            cur.execute(
                "INSERT INTO public.shoir_platform_records (record_id, workspace_key, record_type, entity_key, payload_json, content_hash)"
                " VALUES (%s, %s, 'note', 'k', %s, 'h')",
                (f"rec-{name}", f"synthetic-tenant-{name}", json.dumps({"secret": f"SECRET-{name.upper()}"})),
            )
        # The migrations make the private payment-proof bucket; the other bucket is the test's own.
        cur.execute("INSERT INTO storage.buckets (id, name, public) VALUES ('subscription-payment-proofs', 'subscription-payment-proofs', false), ('other-bucket', 'other-bucket', false) ON CONFLICT (id) DO NOTHING")
        cur.execute("INSERT INTO storage.objects (bucket_id, name) VALUES ('subscription-payment-proofs', 'receipt-a.png'), ('other-bucket', 'other.png')")
    conn.commit()
    yield conn
    conn.close()
    replay.drop(DATABASE)


@contextmanager
def rolled_back(conn):
    """A cursor in a transaction that is always rolled back, so a test cannot change what the next one sees."""
    cur = conn.cursor()
    try:
        yield cur
    finally:
        conn.rollback()
        cur.close()


def _count(cur, table):
    cur.execute(f"SELECT count(*) FROM public.{table}")
    return cur.fetchone()[0]


def _public_tables(db):
    with rolled_back(db) as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY 1")
        return [row[0] for row in cur.fetchall()]


def test_the_seed_is_what_the_attacks_below_should_not_be_able_to_see(db):
    """Control: the server role sees every seeded row, so a zero seen by another role is the boundary, not an empty table."""
    with rolled_back(db) as cur:
        cur.execute("SET LOCAL ROLE service_role")
        assert {table: _count(cur, table) for table in SEEDED} == SEEDED


def test_every_public_table_is_found_and_has_row_level_security_on(db):
    with rolled_back(db) as cur:
        cur.execute("SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r' AND NOT c.relrowsecurity")
        without = [row[0] for row in cur.fetchall()]
    tables = _public_tables(db)
    assert len(tables) >= 12 and set(SEEDED) <= set(tables)
    assert without == []


@pytest.mark.parametrize("role", ROLES)
def test_a_browser_role_holds_no_privilege_on_any_public_table(db, role):
    with rolled_back(db) as cur:
        held = []
        for table in _public_tables(db):
            for privilege in PRIVILEGES:
                cur.execute("SELECT has_table_privilege(%s, %s, %s)", (role, f"public.{table}", privilege))
                if cur.fetchone()[0]:
                    held.append((table, privilege))
    assert held == []


def test_the_server_role_does_hold_the_privileges_the_edge_function_needs(db):
    """Control for the test above: the check can say True."""
    with rolled_back(db) as cur:
        for table in _public_tables(db):
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                cur.execute("SELECT has_table_privilege('service_role', %s, %s)", (f"public.{table}", privilege))
                assert cur.fetchone()[0] is True, (table, privilege)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("table", sorted(SEEDED))
def test_a_browser_role_with_a_forged_claim_cannot_read_or_change_a_customer_table(db, role, table):
    forged = json.dumps({"sub": "synthetic-tenant-a", "role": "service_role", "username": "synthetic-tenant-a"})
    statements = {
        "select": f"SELECT * FROM public.{table}",
        "update": f"UPDATE public.{table} SET updated_at = now()" if table != "shoir_sessions" else f"UPDATE public.{table} SET scope = 'x'",
        "delete": f"DELETE FROM public.{table}",
        "truncate": f"TRUNCATE public.{table}",
    }
    for statement in statements.values():
        with rolled_back(db) as cur:
            cur.execute(f"SET LOCAL ROLE {role}")
            cur.execute("SELECT set_config('request.jwt.claims', %s, true)", (forged,))
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                cur.execute(statement)
    with rolled_back(db) as cur:
        cur.execute("SET LOCAL ROLE service_role")
        assert _count(cur, table) == SEEDED[table]  # nothing was lost or changed


@pytest.mark.parametrize("role", ROLES)
def test_row_level_security_alone_keeps_another_customers_rows_from_a_role_that_was_wrongly_granted_access(db, role):
    """The grants are put back by hand, as a mistaken GRANT would; the policies must still answer nothing."""
    forged = json.dumps({"sub": "synthetic-tenant-a", "role": "service_role"})
    with rolled_back(db) as cur:
        cur.execute("GRANT ALL ON ALL TABLES IN SCHEMA public TO anon, authenticated")
        cur.execute(f"SET LOCAL ROLE {role}")
        cur.execute("SELECT set_config('request.jwt.claims', %s, true)", (forged,))
        for table in SEEDED:
            assert _count(cur, table) == 0, f"{role} can see rows of {table}"
            cur.execute(f"SELECT * FROM public.{table} LIMIT 1")
            assert cur.fetchall() == []
        cur.execute("UPDATE public.shoir_workspace_states SET state_json = 'tampered'")
        assert cur.rowcount == 0
        cur.execute("DELETE FROM public.shoir_accounts")
        assert cur.rowcount == 0
        cur.execute("SAVEPOINT attack")
        with pytest.raises(psycopg2.errors.InsufficientPrivilege) as refused:
            cur.execute("INSERT INTO public.shoir_workspace_states (username_lc, state_json) VALUES ('synthetic-tenant-c', '{}')")
        assert "row-level security" in str(refused.value)
        cur.execute("ROLLBACK TO SAVEPOINT attack")
        cur.execute("RESET ROLE")
        cur.execute("SELECT state_json FROM public.shoir_workspace_states ORDER BY username_lc")
        assert [json.loads(row[0])["secret"] for row in cur.fetchall()] == ["SECRET-A", "SECRET-B"]
    with rolled_back(db) as cur:  # the hand-made grant went away with the rollback
        cur.execute("SELECT has_table_privilege(%s, 'public.shoir_accounts', 'SELECT')", (role,))
        assert cur.fetchone()[0] is False


@pytest.mark.parametrize("role", ROLES)
def test_the_payment_proof_bucket_stays_closed_even_when_another_bucket_is_opened(db, role):
    """The restrictive policy: grant table access and add a permissive policy for everything; the receipts stay out of reach."""
    with rolled_back(db) as cur:
        cur.execute("GRANT USAGE ON SCHEMA storage TO anon, authenticated")  # Supabase gives its API roles this
        cur.execute("GRANT ALL ON storage.objects TO anon, authenticated")
        cur.execute("CREATE POLICY open_for_the_test ON storage.objects FOR ALL TO anon, authenticated USING (true) WITH CHECK (true)")
        cur.execute(f"SET LOCAL ROLE {role}")
        cur.execute("SELECT name FROM storage.objects ORDER BY name")
        assert [row[0] for row in cur.fetchall()] == ["other.png"]  # the control: the open policy works for the other bucket
        cur.execute("SELECT count(*) FROM storage.objects WHERE bucket_id='subscription-payment-proofs'")
        assert cur.fetchone()[0] == 0
        cur.execute("DELETE FROM storage.objects WHERE bucket_id='subscription-payment-proofs'")
        assert cur.rowcount == 0
        cur.execute("UPDATE storage.objects SET name='stolen.png' WHERE bucket_id='subscription-payment-proofs'")
        assert cur.rowcount == 0
        cur.execute("SAVEPOINT attack")
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cur.execute("INSERT INTO storage.objects (bucket_id, name) VALUES ('subscription-payment-proofs', 'forged.png')")
        cur.execute("ROLLBACK TO SAVEPOINT attack")
        cur.execute("RESET ROLE")
        cur.execute("SELECT name FROM storage.objects WHERE bucket_id='subscription-payment-proofs'")
        assert [row[0] for row in cur.fetchall()] == ["receipt-a.png"]


def test_none_of_our_database_functions_can_be_called_by_a_browser_role(db):
    with rolled_back(db) as cur:
        cur.execute(
            "SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace"
            " WHERE n.nspname='public' AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid=p.oid AND d.deptype='e') ORDER BY 1"
        )
        ours = {row[0] for row in cur.fetchall()}
        # A new function must be looked at on purpose: add it to OUR_FUNCTIONS only after checking who may call it.
        assert ours == OUR_FUNCTIONS
        for signature in sorted(ours):
            for role in ROLES:
                cur.execute("SELECT has_function_privilege(%s, %s::regprocedure, 'EXECUTE')", (role, signature))
                assert cur.fetchone()[0] is False, (role, signature)
            cur.execute("SELECT has_function_privilege('service_role', %s::regprocedure, 'EXECUTE')", (signature,))
            # The Edge Function calls three of them, so the server role must keep them. shoir_cleanup_sessions() is called by
            # nothing (the function deletes expired sessions itself) and a trigger function cannot be called directly, so
            # what the server role may do with those two is not part of this boundary.
            if signature in CALLED_BY_THE_EDGE_FUNCTION:
                assert cur.fetchone()[0] is True, signature


def test_a_browser_role_cannot_run_the_registration_function_even_with_a_forged_claim(db):
    for role in ROLES:
        with rolled_back(db) as cur:
            cur.execute(f"SET LOCAL ROLE {role}")
            cur.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps({"role": "service_role"}),))
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                cur.execute("SELECT public.shoir_create_registration_request('x','x','h','e@example.invalid','Starter','m','t','p')")


def test_the_pgcrypto_functions_are_open_to_browser_roles_now_and_closed_by_the_proposed_migration(db):
    """Finding R2-38. Before: the control (they are executable). After the review-only SQL: none, and the server role still works."""
    with rolled_back(db) as cur:
        cur.execute(
            "SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'"
            " AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid=p.oid AND d.deptype='e')"
        )
        extension_functions = [row[0] for row in cur.fetchall()]
        assert len(extension_functions) >= 30

        def open_to(role):
            cur.execute("SELECT count(*) FROM unnest(%s::oid[]) AS f(oid) WHERE has_function_privilege(%s, f.oid, 'EXECUTE')", (extension_functions, role))
            return cur.fetchone()[0]

        assert open_to("anon") == len(extension_functions) and open_to("authenticated") == len(extension_functions)  # before
        cur.execute("SET LOCAL ROLE anon")
        cur.execute("SELECT length(public.gen_salt('bf', 4))")  # a browser role can run it today
        assert cur.fetchone()[0] > 0
        cur.execute("RESET ROLE")

        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        assert open_to("anon") == 0 and open_to("authenticated") == 0 and open_to("service_role") == len(extension_functions)
        cur.execute("SET LOCAL ROLE anon")
        cur.execute("SAVEPOINT attack")
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cur.execute("SELECT public.gen_salt('bf', 31)")
        cur.execute("ROLLBACK TO SAVEPOINT attack")
        cur.execute("RESET ROLE")
        # The server role's own work still runs with the proposal in place.
        cur.execute("SET LOCAL ROLE service_role")
        cur.execute(
            "SELECT public.shoir_create_registration_request(%s, %s, %s, %s, %s, %s, %s, %s)",
            ("synthetic-new", "synthetic-new", ("a" * 32) + "$" + ("b" * 64), "new@example.invalid", "Starter Tier ($29)", "STC Pay (QR)",
             "SYNTHETIC-REFERENCE", "storage://subscription-payment-proofs/renewals/synthetic.png"),
        )
        result = cur.fetchone()[0]
        result = json.loads(result) if isinstance(result, str) else result
        assert result["ok"] is True


def _can_run(cur, role, function):
    cur.execute("SELECT has_function_privilege(%s, %s::regprocedure, 'EXECUTE')", (role, function))
    return cur.fetchone()[0]


def test_the_proposal_changes_only_the_pgcrypto_functions(db):
    """A function that is not part of the extension keeps what it had: the file does not close every function in public."""
    with rolled_back(db) as cur:
        cur.execute("CREATE FUNCTION public.synthetic_other_function() RETURNS integer LANGUAGE sql AS 'SELECT 1'")
        before = {(role, fn): _can_run(cur, role, fn) for role in (*ROLES, "service_role") for fn in (*sorted(OUR_FUNCTIONS), "public.synthetic_other_function()")}
        assert before[("anon", "public.synthetic_other_function()")] is True  # the default right of PUBLIC
        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        after = {key: _can_run(cur, *key) for key in before}
        assert after == before


def test_a_function_made_after_the_proposal_can_still_be_run_by_a_browser_role_even_with_a_schema_default_privilege(db):
    """Why the file says it does not cover later functions: ALTER DEFAULT PRIVILEGES ... IN SCHEMA cannot remove the built-in right."""
    with rolled_back(db) as cur:
        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        cur.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated")
        cur.execute("CREATE FUNCTION public.synthetic_later_function() RETURNS integer LANGUAGE sql AS 'SELECT 1'")
        assert _can_run(cur, "anon", "public.synthetic_later_function()") is True
        assert _can_run(cur, "authenticated", "public.synthetic_later_function()") is True
        # The way to close it is in the migration that makes the function, as the Shoir-IE functions do.
        cur.execute("REVOKE EXECUTE ON FUNCTION public.synthetic_later_function() FROM PUBLIC, anon, authenticated")
        assert _can_run(cur, "anon", "public.synthetic_later_function()") is False


def test_the_rollback_gives_the_pgcrypto_functions_back_and_leaves_the_shoir_functions_closed(db):
    with rolled_back(db) as cur:
        cur.execute(
            "SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'"
            " AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid=p.oid AND d.deptype='e')"
        )
        extension_functions = [row[0] for row in cur.fetchall()]

        def open_to(role):
            cur.execute("SELECT count(*) FROM unnest(%s::oid[]) AS f(oid) WHERE has_function_privilege(%s, f.oid, 'EXECUTE')", (extension_functions, role))
            return cur.fetchone()[0]

        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        assert open_to("anon") == 0
        cur.execute(ROLLBACK.read_text(encoding="utf-8"))
        assert open_to("anon") == len(extension_functions) and open_to("authenticated") == len(extension_functions)
        for signature in sorted(OUR_FUNCTIONS):
            for role in ROLES:
                assert _can_run(cur, role, signature) is False, (role, signature)
        # The line that the first version of the file gave as its rollback does open them. This is why it was replaced.
        cur.execute("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC")
        assert _can_run(cur, "anon", "shoir_cleanup_sessions()") is True


def _pgcrypto_made_by_a_role_that_is_not_a_superuser(cur):
    """The layout of a project where a migration role without superuser rights made the extension. pgcrypto is a trusted
    extension, so that is allowed, and its functions then belong to the bootstrap superuser and not to that role. The caller
    rolls everything back. Returns the role's name."""
    cur.execute("DROP EXTENSION pgcrypto")
    cur.execute("CREATE ROLE synthetic_migrator NOLOGIN NOSUPERUSER")
    cur.execute(f'GRANT CREATE ON DATABASE "{DATABASE}" TO synthetic_migrator')
    cur.execute("GRANT USAGE, CREATE ON SCHEMA public TO synthetic_migrator")
    cur.execute("SET LOCAL ROLE synthetic_migrator")
    cur.execute("CREATE EXTENSION pgcrypto SCHEMA public")
    cur.execute("RESET ROLE")
    return "synthetic_migrator"


def _pgcrypto_functions(cur):
    cur.execute(
        "SELECT p.oid, p.proowner::regrole::text FROM pg_proc p JOIN pg_depend d ON d.objid=p.oid AND d.deptype='e'"
        " JOIN pg_extension e ON e.oid=d.refobjid WHERE e.extname='pgcrypto'"
    )
    return cur.fetchall()


def _pgcrypto_open_to(cur, role):
    cur.execute(
        "SELECT count(*) FROM pg_proc p JOIN pg_depend d ON d.objid=p.oid AND d.deptype='e'"
        " JOIN pg_extension e ON e.oid=d.refobjid WHERE e.extname='pgcrypto' AND has_function_privilege(%s, p.oid, 'EXECUTE')",
        (role,),
    )
    return cur.fetchone()[0]


def test_the_proposal_run_by_a_role_that_does_not_own_the_functions_stops_with_an_error_and_changes_nothing(db):
    """Review of e7f6da92, finding S1. REVOKE and GRANT by a role that does not own a function print a warning and change nothing.
    The first version of the file ended without an error and left every function open to anon. The check at its end raises."""
    with rolled_back(db) as cur:
        migrator = _pgcrypto_made_by_a_role_that_is_not_a_superuser(cur)
        functions = _pgcrypto_functions(cur)
        owners = {owner for _, owner in functions}
        total = len(functions)
        assert total >= 30 and len(owners) == 1 and migrator not in owners  # the layout of the finding
        assert _pgcrypto_open_to(cur, "anon") == total and _pgcrypto_open_to(cur, "authenticated") == total  # before

        cur.execute(f"SET LOCAL ROLE {migrator}")
        cur.execute("SAVEPOINT attempt")
        with pytest.raises(psycopg2.errors.RaiseException, match="can still be run by anon or authenticated") as raised:
            cur.execute(PROPOSED.read_text(encoding="utf-8"))
        assert f"owned by {next(iter(owners))}" in str(raised.value)  # the message names the role that has to run it
        cur.execute("ROLLBACK TO SAVEPOINT attempt")
        cur.execute("RESET ROLE")
        assert _pgcrypto_open_to(cur, "anon") == total and _pgcrypto_open_to(cur, "authenticated") == total  # nothing changed

        # Control: on the same layout the owner (here a superuser) can run it, and the check lets that through.
        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        assert _pgcrypto_open_to(cur, "anon") == 0 and _pgcrypto_open_to(cur, "authenticated") == 0
        assert _pgcrypto_open_to(cur, "service_role") == total


def test_the_rollback_run_by_a_role_that_does_not_own_the_functions_also_stops_with_an_error(db):
    """After the forward file a role that does not own the functions holds no right on them, and PostgreSQL itself refuses the
    GRANT. A role that holds EXECUTE without owning them only gets a warning from GRANT, and then the check at the end raises."""
    with rolled_back(db) as cur:
        migrator = _pgcrypto_made_by_a_role_that_is_not_a_superuser(cur)
        total = len(_pgcrypto_functions(cur))
        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        assert _pgcrypto_open_to(cur, "anon") == 0

        # No right on the functions: PostgreSQL refuses, and nothing changes.
        cur.execute(f"SET LOCAL ROLE {migrator}")
        cur.execute("SAVEPOINT attempt")
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cur.execute(ROLLBACK.read_text(encoding="utf-8"))
        cur.execute("ROLLBACK TO SAVEPOINT attempt")
        cur.execute("RESET ROLE")
        assert _pgcrypto_open_to(cur, "anon") == 0

        # EXECUTE without ownership: GRANT only warns ("no privileges were granted"), so the check is what stops it.
        cur.execute("SELECT format('GRANT EXECUTE ON FUNCTION %s TO synthetic_migrator', p.oid::regprocedure) FROM pg_proc p"
                    " JOIN pg_depend d ON d.objid=p.oid AND d.deptype='e' JOIN pg_extension e ON e.oid=d.refobjid WHERE e.extname='pgcrypto'")
        for (statement,) in cur.fetchall():
            cur.execute(statement)
        cur.execute(f"SET LOCAL ROLE {migrator}")
        cur.execute("SAVEPOINT attempt")
        with pytest.raises(psycopg2.errors.RaiseException, match="still cannot be run by anon or authenticated"):
            cur.execute(ROLLBACK.read_text(encoding="utf-8"))
        cur.execute("ROLLBACK TO SAVEPOINT attempt")
        cur.execute("RESET ROLE")
        assert _pgcrypto_open_to(cur, "anon") == 0  # still closed: the failed rollback changed nothing

        cur.execute(ROLLBACK.read_text(encoding="utf-8"))  # control: the owner can give them back
        assert _pgcrypto_open_to(cur, "anon") == total and _pgcrypto_open_to(cur, "authenticated") == total


@pytest.mark.parametrize("browser", ["anon", "authenticated"])
def test_the_proposal_stops_when_one_browser_role_keeps_the_right_through_a_group(db, browser):
    """Review of 1ee3361c, finding 5. The check at the end of the file looks at anon and at authenticated. A group that holds
    EXECUTE and has only one of them as a member leaves the other closed, so only that half of the check can see it."""
    with rolled_back(db) as cur:
        total = len(_pgcrypto_functions(cur))
        cur.execute("CREATE ROLE synthetic_exec_group NOLOGIN")
        cur.execute(f"GRANT synthetic_exec_group TO {browser}")
        cur.execute("SELECT format('GRANT EXECUTE ON FUNCTION %s TO synthetic_exec_group', p.oid::regprocedure) FROM pg_proc p"
                    " JOIN pg_depend d ON d.objid=p.oid AND d.deptype='e' JOIN pg_extension e ON e.oid=d.refobjid WHERE e.extname='pgcrypto'")
        for (statement,) in cur.fetchall():
            cur.execute(statement)
        cur.execute("SAVEPOINT attempt")
        with pytest.raises(psycopg2.errors.RaiseException, match="can still be run by anon or authenticated"):
            cur.execute(PROPOSED.read_text(encoding="utf-8"))
        cur.execute("ROLLBACK TO SAVEPOINT attempt")
        assert _pgcrypto_open_to(cur, browser) == total  # nothing changed: the whole block was rolled back
        other = "authenticated" if browser == "anon" else "anon"
        assert _pgcrypto_open_to(cur, other) == total  # and the other one is still open too, as before


def test_the_proposal_stops_when_service_role_ends_up_without_the_right(db):
    """Review of 1ee3361c, finding 5. Nothing in a plain run takes the grant from service_role again, so this guard could not
    fail. A hook on the project can: here an event trigger takes it back after every GRANT, as a platform hook might."""
    with rolled_back(db) as cur:
        total = len(_pgcrypto_functions(cur))
        cur.execute(
            """CREATE FUNCTION public.synthetic_undo_grant() RETURNS event_trigger LANGUAGE plpgsql AS $$
            DECLARE fn regprocedure;
            BEGIN
              FOR fn IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_depend d ON d.objid = p.oid AND d.deptype = 'e'
                        JOIN pg_extension e ON e.oid = d.refobjid WHERE e.extname = 'pgcrypto'
              LOOP EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM service_role', fn); END LOOP;
            END $$"""
        )
        cur.execute("CREATE EVENT TRIGGER synthetic_undo_grant ON ddl_command_end WHEN TAG IN ('GRANT') EXECUTE FUNCTION public.synthetic_undo_grant()")
        cur.execute("SAVEPOINT attempt")
        with pytest.raises(psycopg2.errors.RaiseException, match="cannot be run by service_role"):
            cur.execute(PROPOSED.read_text(encoding="utf-8"))
        cur.execute("ROLLBACK TO SAVEPOINT attempt")
        assert _pgcrypto_open_to(cur, "anon") == total  # the block was rolled back, so the functions are as they were


def test_the_proposal_takes_the_right_from_every_other_role_that_had_it_through_public(db):
    """Review of 1ee3361c, finding 3. Only service_role gets the right back. A role that ran these functions through PUBLIC
    (a migrator, a reporting role) cannot afterwards, and the file says so before it is run."""
    with rolled_back(db) as cur:
        cur.execute("CREATE ROLE synthetic_reporting NOLOGIN")
        assert _pgcrypto_open_to(cur, "synthetic_reporting") >= 30  # through PUBLIC, before
        cur.execute(PROPOSED.read_text(encoding="utf-8"))
        assert _pgcrypto_open_to(cur, "synthetic_reporting") == 0
        assert _pgcrypto_open_to(cur, "service_role") >= 30


@pytest.mark.parametrize("file", [PROPOSED, ROLLBACK], ids=["proposal", "rollback"])
def test_both_files_say_so_when_pgcrypto_is_not_installed_and_change_nothing(db, file):
    """Review of 1ee3361c, finding 7. Both files used to end successfully with no message, which reads as 'done'."""
    with rolled_back(db) as cur:
        cur.execute("DROP EXTENSION pgcrypto")
        del db.notices[:]  # the driver keeps the last 50 only, so a length taken before the run would not say what is new
        cur.execute(file.read_text(encoding="utf-8"))
        said = " ".join(db.notices)
        assert "pgcrypto is not installed" in said and "Nothing was changed" in said
    # With the extension there the same file says nothing of the kind.
    with rolled_back(db) as cur:
        del db.notices[:]
        cur.execute(file.read_text(encoding="utf-8"))
        assert "pgcrypto is not installed" not in " ".join(db.notices)


def _held_by(cur, role):
    """Every privilege a role holds on a table, view, materialized view or foreign table of public, on any column of one, or on a sequence."""
    # format('%I.%I') always writes the schema, which ::regclass::text leaves off for names on the search path.
    cur.execute(
        "SELECT format('%I.%I', n.nspname, c.relname), c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace"
        " WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f','S') ORDER BY 1"
    )
    held = []
    for name, kind in cur.fetchall():
        if kind == "S":
            for privilege in ("USAGE", "SELECT", "UPDATE"):
                cur.execute("SELECT has_sequence_privilege(%s, %s, %s)", (role, name, privilege))
                if cur.fetchone()[0]:
                    held.append((name, privilege))
            continue
        for privilege in PRIVILEGES:
            cur.execute("SELECT has_table_privilege(%s, %s, %s)", (role, name, privilege))
            if cur.fetchone()[0]:
                held.append((name, privilege))
        for privilege in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
            cur.execute("SELECT has_any_column_privilege(%s, %s, %s)", (role, name, privilege))
            if cur.fetchone()[0]:
                held.append((name, f"column {privilege}"))
    return held


@pytest.mark.parametrize("role", ROLES)
def test_a_browser_role_holds_nothing_on_any_view_column_or_sequence_of_public_either(db, role):
    with rolled_back(db) as cur:
        assert _held_by(cur, role) == []


def test_the_check_above_sees_a_view_a_column_grant_and_a_sequence_grant(db):
    """Control. A view runs with its owner's rights, so a view over an account table that a browser role may read would show
    every account whatever the row policies say. The earlier tests looked at base tables and table-level grants only."""
    with rolled_back(db) as cur:
        cur.execute("CREATE VIEW public.synthetic_leak AS SELECT username FROM public.shoir_accounts")
        cur.execute("GRANT SELECT ON public.synthetic_leak TO anon")
        cur.execute("GRANT SELECT (password_hash) ON public.shoir_accounts TO authenticated")
        cur.execute("SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='S' ORDER BY 1 LIMIT 1")
        sequence = cur.fetchone()[0]
        assert sequence.startswith("public.")
        cur.execute(f"GRANT USAGE ON SEQUENCE {sequence} TO anon")
        held_by_anon, held_by_authenticated = _held_by(cur, "anon"), _held_by(cur, "authenticated")
        assert ("public.synthetic_leak", "SELECT") in held_by_anon
        assert (sequence, "USAGE") in held_by_anon
        assert ("public.shoir_accounts", "column SELECT") in held_by_authenticated
        # The column grant is the only thing given to this role on that table, so no table-level privilege is reported with it.
        assert [held for held in held_by_authenticated if held[0] == "public.shoir_accounts"] == [("public.shoir_accounts", "column SELECT")]
        # And the view does hand the accounts to the browser role, which is why it has to be looked for.
        cur.execute("SET LOCAL ROLE anon")
        cur.execute("SELECT count(*) FROM public.synthetic_leak")
        assert cur.fetchone()[0] == SEEDED["shoir_accounts"]


def _policies_open_to_browser_roles(cur):
    cur.execute("SELECT tablename, policyname, roles, qual, with_check FROM pg_policies WHERE schemaname='public' ORDER BY 1, 2")
    rows = cur.fetchall()

    def reaches_a_browser_role(roles):
        # A policy for a group role also reaches every browser role that is a member of the group. 'MEMBER' counts a member that
        # does not inherit the group's rights (WITH INHERIT FALSE, SET TRUE) as well: it can SET ROLE to the group. 'USAGE'
        # would not. pg_has_role(role, role, 'MEMBER') is true, so a policy named for anon or authenticated itself is found too.
        if "public" in roles:
            return True
        for role in roles:
            for browser in ROLES:
                cur.execute("SELECT pg_has_role(%s, %s, 'MEMBER')", (browser, role))
                if cur.fetchone()[0]:
                    return True
        return False

    return rows, [
        (table, policy) for table, policy, roles, qual, with_check in rows
        if reaches_a_browser_role(roles) and (qual != "false" or with_check not in (None, "false"))
    ]


def test_every_row_policy_that_reaches_a_browser_role_on_any_table_of_public_refuses_everything(db):
    """The attack tests above seed four tables; this looks at the policies of all of them."""
    with rolled_back(db) as cur:
        policies, open_ones = _policies_open_to_browser_roles(cur)
        assert len(policies) >= 11 and {table for table, *_ in policies} <= set(_public_tables(db))
        assert open_ones == []


def test_the_check_above_sees_an_open_policy_on_a_table_that_is_not_seeded(db):
    with rolled_back(db) as cur:
        cur.execute("CREATE POLICY synthetic_open ON public.shoir_subscription_requests FOR ALL TO anon USING (true)")
        _, open_ones = _policies_open_to_browser_roles(cur)
        assert open_ones == [("shoir_subscription_requests", "synthetic_open")]
        cur.execute("CREATE POLICY synthetic_open_to_all ON public.shoir_platform_artifacts FOR SELECT TO public USING (true)")
        assert ("shoir_platform_artifacts", "synthetic_open_to_all") in _policies_open_to_browser_roles(cur)[1]


def test_the_check_above_sees_a_policy_given_to_a_group_role_that_a_browser_role_belongs_to(db):
    """Review of e7f6da92, finding S4. The check used to compare role names, so a policy for a group that anon belongs to was missed."""
    with rolled_back(db) as cur:
        cur.execute("CREATE ROLE synthetic_group NOLOGIN")
        cur.execute("GRANT synthetic_group TO anon")
        cur.execute("CREATE ROLE synthetic_staff NOLOGIN")  # a group that no browser role belongs to
        cur.execute("CREATE POLICY synthetic_group_open ON public.shoir_accounts FOR ALL TO synthetic_group USING (true)")
        cur.execute("CREATE POLICY synthetic_staff_open ON public.shoir_accounts FOR ALL TO synthetic_staff USING (true)")
        open_ones = _policies_open_to_browser_roles(cur)[1]
        assert ("shoir_accounts", "synthetic_group_open") in open_ones
        assert ("shoir_accounts", "synthetic_staff_open") not in open_ones
        # And the group does hand the accounts to anon, which is why the check has to look through it.
        cur.execute("GRANT SELECT ON public.shoir_accounts TO synthetic_group")
        cur.execute("SET LOCAL ROLE anon")
        cur.execute("SELECT count(*) FROM public.shoir_accounts")
        assert cur.fetchone()[0] == SEEDED["shoir_accounts"]


def test_the_check_above_sees_a_policy_given_to_a_group_that_a_browser_role_joined_without_inheriting_it(db):
    """Review of 1ee3361c, finding 6. WITH INHERIT FALSE, SET TRUE keeps the group's rights from flowing to the member, but the
    member can still SET ROLE to the group. The check used pg_has_role(..., 'USAGE'), which needs inheritance, and missed it."""
    with rolled_back(db) as cur:
        cur.execute("CREATE ROLE synthetic_group NOLOGIN")
        cur.execute("GRANT synthetic_group TO anon WITH INHERIT FALSE, SET TRUE")
        cur.execute("SELECT pg_has_role('anon', 'synthetic_group', 'USAGE'), pg_has_role('anon', 'synthetic_group', 'MEMBER')")
        assert cur.fetchone() == (False, True)  # the layout of the finding: a member that does not inherit
        cur.execute("CREATE POLICY synthetic_group_open ON public.shoir_accounts FOR ALL TO synthetic_group USING (true)")
        assert ("shoir_accounts", "synthetic_group_open") in _policies_open_to_browser_roles(cur)[1]


@pytest.mark.parametrize("role", ROLES)
def test_a_browser_role_cannot_create_anything_in_the_public_schema(db, role):
    """Review of e7f6da92, finding S4. With CREATE on the schema a browser role could make a function or a view there."""
    with rolled_back(db) as cur:
        cur.execute("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (role,))
        assert cur.fetchone()[0] is False


def test_the_check_above_sees_a_create_grant_on_the_schema_and_what_it_allows(db):
    with rolled_back(db) as cur:
        cur.execute("GRANT CREATE ON SCHEMA public TO anon")
        cur.execute("SELECT has_schema_privilege('anon', 'public', 'CREATE'), has_schema_privilege('authenticated', 'public', 'CREATE')")
        assert cur.fetchone() == (True, False)
        cur.execute("SET LOCAL ROLE anon")
        cur.execute("CREATE FUNCTION public.synthetic_made_by_anon() RETURNS integer LANGUAGE sql AS 'SELECT 1'")
        cur.execute("SELECT public.synthetic_made_by_anon()")
        assert cur.fetchone()[0] == 1


# The statements of migration 20261104192857 for this rule, as staging has applied them (R2-43).
NOVEMBER_STORAGE_RULE = """
DROP POLICY IF EXISTS private_subscription_payment_proofs_only_server ON storage.objects;
CREATE POLICY private_subscription_payment_proofs_only_server ON storage.objects FOR ALL TO anon, authenticated
  USING (bucket_id <> 'subscription-payment-proofs' AND bucket_id <> 'shoir-industrial-datasets')
  WITH CHECK (bucket_id <> 'subscription-payment-proofs' AND bucket_id <> 'shoir-industrial-datasets');
"""
STORAGE_RULE = PROPOSED.with_name("REVIEW_ONLY_restrictive_storage_policy.sql")
STORAGE_RULE_ROLLBACK = PROPOSED.with_name("REVIEW_ONLY_restrictive_storage_policy_ROLLBACK.sql")


def _files_seen_by(cur, role):
    cur.execute(f"SET LOCAL ROLE {role}")
    cur.execute("SELECT name FROM storage.objects ORDER BY name")
    names = [row[0] for row in cur.fetchall()]
    cur.execute("RESET ROLE")
    return names


@pytest.mark.parametrize("role", ROLES)
def test_the_november_storage_rule_opens_every_other_bucket_and_the_proposal_closes_it(db, role):
    with rolled_back(db) as cur:
        cur.execute("GRANT USAGE ON SCHEMA storage TO anon, authenticated")  # Supabase gives its API roles this
        cur.execute("GRANT ALL ON storage.objects TO anon, authenticated")
        cur.execute(NOVEMBER_STORAGE_RULE)
        assert _files_seen_by(cur, role) == ["other.png"]  # the fault: nothing was meant to open this bucket
        cur.execute("SAVEPOINT attack")
        cur.execute(f"SET LOCAL ROLE {role}")
        cur.execute("DELETE FROM storage.objects WHERE bucket_id='other-bucket'")
        assert cur.rowcount == 1
        cur.execute("ROLLBACK TO SAVEPOINT attack")

        cur.execute(STORAGE_RULE.read_text(encoding="utf-8"))
        assert _files_seen_by(cur, role) == []
        cur.execute(f"SET LOCAL ROLE {role}")
        cur.execute("DELETE FROM storage.objects WHERE bucket_id='other-bucket'")
        assert cur.rowcount == 0
        cur.execute("SAVEPOINT attack")
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cur.execute("INSERT INTO storage.objects (bucket_id, name) VALUES ('other-bucket', 'forged.png')")
        cur.execute("ROLLBACK TO SAVEPOINT attack")


def test_the_storage_rollback_puts_the_november_rule_back(db):
    with rolled_back(db) as cur:
        cur.execute("GRANT USAGE ON SCHEMA storage TO anon, authenticated")
        cur.execute("GRANT ALL ON storage.objects TO anon, authenticated")
        cur.execute(STORAGE_RULE.read_text(encoding="utf-8"))
        cur.execute(STORAGE_RULE_ROLLBACK.read_text(encoding="utf-8"))
        assert _files_seen_by(cur, "anon") == ["other.png"]
