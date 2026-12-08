"""Schema guards: a new private table without RLS, or an unsafe runtime role,
fails CI."""

import uuid

import pytest
from sqlalchemy import make_url, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db.base import Base
from app.db.rls import APP_ROLE
from app.db.session import Database, UnsafeDatabaseRoleError
from tests.helpers import TestDatabase


def test_every_table_with_user_id_has_rls_and_owner_policy(
    owner_engine: Engine,
) -> None:
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select c.relname, c.relrowsecurity,
                       coalesce(array_agg(p.polname) filter (where p.polname is not null), '{}'),
                       coalesce(bool_and(
                           pg_get_expr(p.polqual, p.polrelid) like '%app_current_user_id()%'
                           and pg_get_expr(p.polwithcheck, p.polrelid)
                               like '%app_current_user_id()%'
                       ), false)
                from pg_class c
                join pg_namespace n on n.oid = c.relnamespace and n.nspname = 'public'
                join pg_attribute a on a.attrelid = c.oid and a.attname = 'user_id'
                     and not a.attisdropped
                left join pg_policy p on p.polrelid = c.oid
                where c.relkind in ('r', 'p')
                group by c.relname, c.relrowsecurity
                order by c.relname
                """
            )
        ).all()
    tables = {r[0] for r in rows}
    assert {
        "session",
        "user_settings",
        "user_profile",
        "profile_version",
        "source_subscription",
        "user_job",
        "user_company",
        "contact",
        "application",
        "application_contact",
        "application_event",
        "follow_up_task",
        "idempotency_request",
    } <= tables
    for name, rls_enabled, policies, policies_scoped in rows:
        assert rls_enabled, f"{name}: row level security is not enabled"
        assert policies, f"{name}: has no RLS policy"
        assert policies_scoped, (
            f"{name}: policy does not scope by app_current_user_id()"
        )


def test_models_with_user_id_match_migrated_private_tables(
    owner_engine: Engine,
) -> None:
    model_tables = {
        t.name for t in Base.metadata.sorted_tables if "user_id" in t.columns
    }
    with owner_engine.connect() as conn:
        db_tables = set(
            conn.execute(
                text(
                    "select table_name from information_schema.columns "
                    "where table_schema = 'public' and column_name = 'user_id'"
                )
            ).scalars()
        )
    assert model_tables == db_tables


def test_runtime_role_cannot_bypass_rls(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        row = conn.execute(
            text(
                "select rolsuper, rolbypassrls, rolcreaterole, rolcreatedb "
                "from pg_roles where rolname = :r"
            ),
            {"r": APP_ROLE},
        ).one()
        owned = conn.execute(
            text(
                "select count(*) from pg_tables where schemaname = 'public' and tableowner = :r"
            ),
            {"r": APP_ROLE},
        ).scalar_one()
    assert tuple(row) == (False, False, False, False)
    assert owned == 0


def test_api_refuses_a_role_that_bypasses_rls(test_db: TestDatabase) -> None:
    database = Database(test_db.owner_url)  # owner/superuser URL
    try:
        with pytest.raises(UnsafeDatabaseRoleError):
            with database.session() as db:
                db.execute(text("select 1"))
    finally:
        database.dispose()


def test_catalog_tables_with_owner_have_visibility_policy(owner_engine: Engine) -> None:
    """Every table with ``owner_user_id`` (shared catalog with private rows)
    has RLS and a policy limiting rows to shared or the current user's."""
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select c.relname, c.relrowsecurity,
                       coalesce(bool_and(
                           pg_get_expr(p.polqual, p.polrelid) like '%owner_user_id IS NULL%'
                           and pg_get_expr(p.polqual, p.polrelid)
                               like '%app_current_user_id()%'
                           and pg_get_expr(p.polwithcheck, p.polrelid)
                               like '%app_current_user_id()%'
                       ), false)
                from pg_class c
                join pg_namespace n on n.oid = c.relnamespace and n.nspname = 'public'
                join pg_attribute a on a.attrelid = c.oid and a.attname = 'owner_user_id'
                     and not a.attisdropped
                left join pg_policy p on p.polrelid = c.oid
                where c.relkind in ('r', 'p')
                group by c.relname, c.relrowsecurity
                """
            )
        ).all()
    assert {r[0] for r in rows} == {"company", "job"}
    for name, rls_enabled, scoped in rows:
        assert rls_enabled, name
        assert scoped, name


def test_runtime_role_cannot_delete_catalog_rows(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        for table in ("company", "source", "job", "job_source", "sync_run"):
            can_delete = conn.execute(
                text("select has_table_privilege(:r, :t, 'DELETE')"),
                {"r": APP_ROLE, "t": table},
            ).scalar_one()
            assert can_delete is False, table


@pytest.mark.parametrize("via", ["bypassrls", "table_owner"])
def test_api_refuses_a_role_that_inherits_bypass(
    test_db: TestDatabase, owner_engine: Engine, via: str
) -> None:
    """Indirect membership (two hops) in a BYPASSRLS role or in the owner of a
    public table is as dangerous as having the attribute directly."""
    suffix = uuid.uuid4().hex[:8]
    top, middle, login = (f"ynr_t_{n}_{suffix}" for n in ("top", "mid", "login"))
    password = uuid.uuid4().hex
    table = f"t_owned_{suffix}"
    with owner_engine.begin() as conn:
        attrs = "BYPASSRLS" if via == "bypassrls" else ""
        conn.execute(text(f"CREATE ROLE {top} NOLOGIN {attrs}"))
        conn.execute(text(f"CREATE ROLE {middle} NOLOGIN IN ROLE {top}"))
        conn.execute(
            text(f"CREATE ROLE {login} LOGIN PASSWORD '{password}' IN ROLE {middle}")
        )
        if via == "table_owner":
            conn.execute(text(f"CREATE TABLE public.{table} (id int)"))
            conn.execute(text(f"ALTER TABLE public.{table} OWNER TO {top}"))
    url = make_url(test_db.app_url).set(username=login, password=password)
    database = Database(url.render_as_string(hide_password=False))
    try:
        with pytest.raises(UnsafeDatabaseRoleError):
            with database.session() as db:
                db.execute(text("select 1"))
    finally:
        database.dispose()
        with owner_engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS public.{table}"))
            for role in (login, middle, top):
                conn.execute(text(f"DROP ROLE IF EXISTS {role}"))


def test_engine_hides_bound_parameters(test_db: TestDatabase) -> None:
    database = Database(test_db.app_url)
    try:
        with database.session() as db:
            with pytest.raises(DBAPIError) as excinfo:
                db.execute(
                    text("select cast(:v as text), 1 / 0"),
                    {"v": "fictional-secret-value"},
                )
        assert "division by zero" in str(excinfo.value)
        assert "fictional-secret-value" not in str(excinfo.value)
    finally:
        database.dispose()
