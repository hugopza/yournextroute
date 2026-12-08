"""Runtime-role privileges on ``user`` (migration 0007).

The ``ynr_app`` credential must not be able to dump emails/password hashes,
create accounts directly, or rewrite roles and passwords.
"""

import uuid

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.core.security.passwords import hash_password, verify_password
from app.db.session import Database
from tests.helpers import browser, register, setup_owner


@pytest.fixture
def two_users(app: FastAPI) -> tuple[uuid.UUID, uuid.UUID]:
    a = uuid.UUID(str(setup_owner(browser(app))["id"]))
    b = uuid.UUID(str(register(browser(app))["id"]))
    return a, b


def _denied(database: Database, sql: str, user_id: uuid.UUID | None = None) -> None:
    with database.session(user_id=user_id) as db:
        with pytest.raises(DBAPIError) as excinfo:
            db.execute(text(sql))
        assert "permission denied" in str(excinfo.value.orig)


def test_user_rows_hidden_without_context_and_scoped_with_context(
    two_users: tuple[uuid.UUID, uuid.UUID], database: Database, owner_engine: Engine
) -> None:
    a, b = two_users
    with database.session() as db:
        assert db.execute(text('select count(*) from "user"')).scalar_one() == 0
    with database.session(user_id=a) as db:
        assert db.execute(text('select id from "user"')).scalars().all() == [a]
        # Deliberately unfiltered update: only the bound user's row changes.
        db.execute(text("update \"user\" set display_name = 'Fictional'"))
        names = db.execute(text('select display_name from "user"')).scalars().all()
        assert names == ["Fictional"]
        db.commit()
    with owner_engine.connect() as conn:
        renamed = (
            conn.execute(
                text("select id from \"user\" where display_name = 'Fictional'")
            )
            .scalars()
            .all()
        )
    assert renamed == [a]
    with database.session(user_id=b) as db:
        assert db.execute(text('select id from "user"')).scalars().all() == [b]


def test_runtime_role_cannot_read_hashes_or_change_role_or_password(
    two_users: tuple[uuid.UUID, uuid.UUID], database: Database
) -> None:
    a, _ = two_users
    _denied(database, 'select password_hash from "user"', a)
    _denied(database, 'select * from "user"', a)
    _denied(database, "update \"user\" set role = 'owner'", a)
    _denied(database, "update \"user\" set status = 'active'", a)
    _denied(database, "update \"user\" set password_hash = 'x'", a)
    _denied(database, "update \"user\" set email = 'x@example.test'", a)
    _denied(database, 'delete from "user"', a)
    _denied(
        database,
        'insert into "user" (id, email, password_hash) '
        "values (gen_random_uuid(), 'x@example.test', 'x')",
    )


def test_definer_functions_enforce_their_own_rules(
    two_users: tuple[uuid.UUID, uuid.UUID],
    database: Database,
    owner_engine: Engine,
) -> None:
    a, b = two_users
    new_hash = hash_password("another fictional password")
    with database.session() as db:
        # Second owner is impossible once users exist.
        with pytest.raises(DBAPIError):
            db.execute(
                text(
                    "select auth_create_user(gen_random_uuid(), 'o2@example.test', "
                    ":h, null, 'UTC', 'owner')"
                ),
                {"h": new_hash},
            )
    with database.session() as db:
        # Password change needs a user context and only affects that user.
        with pytest.raises(DBAPIError):
            db.execute(text("select auth_set_password_hash(:h)"), {"h": new_hash})
    with database.session(user_id=b) as db:
        with pytest.raises(DBAPIError):  # not an Argon2id hash
            db.execute(text("select auth_set_password_hash('plain')"))
    with database.session(user_id=b) as db:
        db.execute(text("select auth_set_password_hash(:h)"), {"h": new_hash})
        db.commit()
    with owner_engine.connect() as conn:
        rows = conn.execute(text('select id, password_hash from "user"')).all()
    hashes = {row[0]: row[1] for row in rows}
    assert verify_password(hashes[b], "another fictional password")
    assert not verify_password(hashes[a], "another fictional password")


def test_functions_not_executable_by_public(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text(
                "select p.proname, p.prosecdef, "
                "has_function_privilege('public', p.oid, 'execute'), "
                "has_function_privilege('ynr_app', p.oid, 'execute'), "
                "array_to_string(p.proconfig, ',') "
                "from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                "where n.nspname = 'public' and p.prosecdef"
            )
        ).all()
    names = {r[0] for r in rows}
    assert {
        "auth_users_exist",
        "auth_lookup_user",
        "auth_create_user",
        "auth_set_password_hash",
        "app_active_user_ids",
    } <= names
    for name, _definer, public_exec, app_exec, config in rows:
        assert not public_exec, name
        assert app_exec, name
        assert "search_path=public, pg_temp" in (config or ""), name
