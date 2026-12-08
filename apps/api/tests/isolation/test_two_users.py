"""Two-user isolation suite (ADR 0002).

API layer: user B can never read or modify user A's private resources; another
user's resource is a 404, never a 403.
DB layer: with the runtime role, RLS hides other users' rows even when a query
"forgets" its user filter, and rejects writes of rows owned by someone else.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import Database, set_context
from tests.helpers import TestDatabase, register, setup_owner
from tests.test_profile import fictional_profile

PRIVATE_TABLES = ("session", "user_settings", "user_profile", "profile_version")


@dataclass
class Pair:
    a: TestClient
    b: TestClient
    a_id: uuid.UUID
    b_id: uuid.UUID
    a_version_id: str


@pytest.fixture
def pair(app: FastAPI) -> Iterator[Pair]:
    a, b = TestClient(app), TestClient(app)
    a_user = setup_owner(a)
    b_user = register(b)
    a.patch("/api/v1/settings", json={"theme": "dark", "followup_days": 14})
    version = a.put(
        "/api/v1/profile", json=fictional_profile("A's fictional headline")
    ).json()
    yield Pair(
        a=a,
        b=b,
        a_id=uuid.UUID(str(a_user["id"])),
        b_id=uuid.UUID(str(b_user["id"])),
        a_version_id=version["current_version"]["id"],
    )


@pytest.fixture
def database(test_db: TestDatabase) -> Iterator[Database]:
    db = Database(test_db.app_url)
    yield db
    db.dispose()


# ---------------------------------------------------------------- API layer


def test_me_is_per_user(pair: Pair) -> None:
    assert pair.a.get("/api/v1/me").json()["id"] == str(pair.a_id)
    assert pair.b.get("/api/v1/me").json()["id"] == str(pair.b_id)


def test_b_cannot_read_a_profile(pair: Pair) -> None:
    b_profile = pair.b.get("/api/v1/profile").json()
    assert b_profile["facts"]["headline"] is None
    assert b_profile["current_version"] is None
    assert pair.b.get("/api/v1/profile/versions").json()["items"] == []
    response = pair.b.get(f"/api/v1/profile/versions/{pair.a_version_id}")
    assert response.status_code == 404


def test_b_updates_do_not_touch_a(pair: Pair) -> None:
    b_put = pair.b.put(
        "/api/v1/profile", json=fictional_profile("B's fictional headline")
    )
    assert b_put.json()["current_version"]["version_no"] == 1  # B's own numbering
    pair.b.patch("/api/v1/settings", json={"theme": "light"})

    a_profile = pair.a.get("/api/v1/profile").json()
    assert a_profile["facts"]["headline"] == "A's fictional headline"
    assert a_profile["current_version"]["id"] == pair.a_version_id
    assert pair.a.get("/api/v1/settings").json()["theme"] == "dark"
    assert pair.b.get("/api/v1/settings").json()["followup_days"] == 7


def test_b_cannot_use_a_cookie_after_a_logs_out(pair: Pair, app: FastAPI) -> None:
    token = pair.a.cookies.get("ynr_session")
    pair.a.post("/api/v1/auth/logout")
    assert (
        TestClient(app, cookies={"ynr_session": token or ""})
        .get("/api/v1/me")
        .status_code
        == 401
    )
    assert pair.b.get("/api/v1/me").status_code == 200


# ----------------------------------------------------------------- DB layer


def test_rls_hides_other_users_rows_from_unfiltered_queries(
    pair: Pair, database: Database
) -> None:
    for user_id in (pair.a_id, pair.b_id):
        with database.session(user_id=user_id) as db:
            for table in PRIVATE_TABLES:
                owners = (
                    db.execute(text(f"select distinct user_id from {table}"))
                    .scalars()
                    .all()
                )
                assert set(owners) <= {user_id}, table
            # Deliberately buggy query: asks for the other user's profile by id.
            other = pair.b_id if user_id == pair.a_id else pair.a_id
            leaked = db.execute(
                text("select facts from user_profile where user_id = :u"), {"u": other}
            ).all()
            assert leaked == []


def test_rls_without_context_sees_nothing(pair: Pair, database: Database) -> None:
    with database.session() as db:
        for table in PRIVATE_TABLES:
            count = db.execute(text(f"select count(*) from {table}")).scalar_one()
            assert count == 0, table


def test_rls_blocks_cross_user_writes(pair: Pair, database: Database) -> None:
    with database.session(user_id=pair.b_id) as db:
        updated = db.connection().execute(
            text("update user_profile set facts = '{}'::jsonb where user_id = :a"),
            {"a": pair.a_id},
        )
        assert updated.rowcount == 0
        updated = db.connection().execute(
            text("update user_settings set theme = 'light'")
        )
        assert updated.rowcount == 1  # only B's own row
        deleted = db.connection().execute(
            text("delete from session where user_id = :a"), {"a": pair.a_id}
        )
        assert deleted.rowcount == 0
        db.rollback()

    with database.session(user_id=pair.b_id) as db:
        with pytest.raises(DBAPIError, match="row-level security"):
            db.execute(
                text(
                    "insert into profile_version (id, user_id, version_no, facts, preferences, "
                    "content_hash) values (gen_random_uuid(), :a, 99, '{}', '{}', 'x')"
                ),
                {"a": pair.a_id},
            )

    with database.session(user_id=pair.b_id) as db:
        with pytest.raises(DBAPIError, match="row-level security"):
            db.execute(
                text("update user_profile set user_id = :a where user_id = :b"),
                {"a": pair.a_id, "b": pair.b_id},
            )

    # A's data is intact.
    assert (
        pair.a.get("/api/v1/profile").json()["facts"]["headline"]
        == "A's fictional headline"
    )
    assert pair.a.get("/api/v1/settings").json()["theme"] == "dark"


def test_composite_fk_blocks_pointing_at_another_users_version(
    pair: Pair, database: Database
) -> None:
    with database.session(user_id=pair.b_id) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text("update user_profile set current_version_id = :v"),
                {"v": pair.a_version_id},
            )


def test_session_rows_only_visible_with_matching_token(
    pair: Pair, database: Database
) -> None:
    with database.session() as db:
        set_context(db, token_hash="0" * 64)
        assert db.execute(text("select count(*) from session")).scalar_one() == 0
