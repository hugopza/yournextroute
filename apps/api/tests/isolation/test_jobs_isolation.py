"""Two-user isolation for the T-107 private tables (source_subscription,
user_job, user_company, contact) and privately owned catalog rows (company,
job with owner_user_id)."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db.session import Database
from tests.api_helpers import subscribe, sync, use_fake_boards
from tests.boards import FakeBoards, gh_job
from tests.helpers import browser, register, setup_owner

PRIVATE_TABLES = ("source_subscription", "user_job", "user_company", "contact")


@dataclass
class World:
    a: TestClient
    b: TestClient
    a_id: uuid.UUID
    b_id: uuid.UUID
    source_id: str
    job_id: str
    shared_company_id: str
    private_company_id: str
    contact_id: str


@pytest.fixture
def world(app: FastAPI, owner_engine: Engine) -> Iterator[World]:
    boards = FakeBoards()
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    use_fake_boards(app, boards)
    a, b = browser(app), browser(app)
    a_user, b_user = setup_owner(a), register(b)

    source = subscribe(a, "greenhouse", "examplecorp")
    sync(a, source["id"])
    job = a.get("/api/v1/jobs").json()["items"][0]
    a.patch(
        f"/api/v1/jobs/{job['id']}/user-state",
        json={"state": "saved", "notes": "A's fictional job note"},
    )
    shared = job["company_id"]
    a.patch(
        f"/api/v1/companies/{shared}/user-state",
        json={"watching": True, "notes": "A's fictional company note"},
    )
    private = a.post("/api/v1/companies", json={"name": "A Private Fictional"}).json()
    contact = a.post(
        "/api/v1/contacts",
        json={
            "company_id": shared,
            "kind": "person",
            "name": "Fictional Person",
            "email": "person@examplecorp.test",
        },
    ).json()
    # A privately owned job (as a manual import would create).
    a_id = uuid.UUID(str(a_user["id"]))
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "insert into job (id, owner_user_id, title, canonical_url, "
                "canonical_url_hash, first_seen_at, last_seen_at, content_hash) "
                "values (gen_random_uuid(), :u, 'A private fictional job', "
                "'https://private.test/job', 'h', now(), now(), 'c')"
            ),
            {"u": a_id},
        )
    yield World(
        a=a,
        b=b,
        a_id=a_id,
        b_id=uuid.UUID(str(b_user["id"])),
        source_id=source["id"],
        job_id=job["id"],
        shared_company_id=shared,
        private_company_id=private["id"],
        contact_id=contact["id"],
    )


# ---------------------------------------------------------------- API layer


def test_b_does_not_see_a_subscriptions(world: World) -> None:
    b = world.b
    assert b.get("/api/v1/sources").json()["items"] == []
    assert b.get(f"/api/v1/sources/{world.source_id}").status_code == 404
    assert b.get(f"/api/v1/sources/{world.source_id}/runs").status_code == 404
    assert b.post(f"/api/v1/sources/{world.source_id}/sync").status_code == 404
    assert b.post(f"/api/v1/sources/{world.source_id}/pause").status_code == 404
    assert (
        b.patch(
            f"/api/v1/sources/{world.source_id}", json={"status": "paused"}
        ).status_code
        == 404
    )
    assert b.delete(f"/api/v1/sources/{world.source_id}").status_code == 404
    assert b.post("/api/v1/sources/sync").json()["queued_source_ids"] == []
    a_view = world.a.get(f"/api/v1/sources/{world.source_id}").json()
    assert a_view["subscription"]["status"] == "active"


def test_b_job_state_is_independent(world: World) -> None:
    b = world.b
    jobs = b.get("/api/v1/jobs").json()["items"]
    assert [j["id"] for j in jobs] == [world.job_id]  # shared job, not A's private
    assert jobs[0]["state"] == "new" and jobs[0]["has_notes"] is False
    assert b.get("/api/v1/jobs", params={"state": "saved"}).json()["items"] == []
    detail = b.get(f"/api/v1/jobs/{world.job_id}").json()
    assert detail["notes"] is None
    b.patch(f"/api/v1/jobs/{world.job_id}/user-state", json={"state": "dismissed"})
    a_detail = world.a.get(f"/api/v1/jobs/{world.job_id}").json()
    assert (a_detail["state"], a_detail["notes"]) == ("saved", "A's fictional job note")
    assert len(world.a.get("/api/v1/jobs").json()["items"]) == 2  # incl. private


def test_b_cannot_reach_a_private_company_or_job(world: World) -> None:
    b = world.b
    assert b.get(f"/api/v1/companies/{world.private_company_id}").status_code == 404
    assert (
        b.patch(
            f"/api/v1/companies/{world.private_company_id}/user-state",
            json={"watching": True},
        ).status_code
        == 404
    )
    names = [c["name"] for c in b.get("/api/v1/companies").json()["items"]]
    assert "A Private Fictional" not in names
    assert (
        b.post(
            "/api/v1/contacts",
            json={
                "company_id": world.private_company_id,
                "kind": "person",
                "name": "x",
            },
        ).status_code
        == 404
    )
    titles = [j["title"] for j in b.get("/api/v1/jobs").json()["items"]]
    assert "A private fictional job" not in titles


def test_b_cannot_see_or_change_a_company_state_and_contacts(world: World) -> None:
    b = world.b
    shared = b.get(f"/api/v1/companies/{world.shared_company_id}").json()
    assert shared["watching"] is False and shared["notes"] is None
    assert shared["contacts"] == []
    assert b.get("/api/v1/contacts").json()["items"] == []
    url = f"/api/v1/contacts/{world.contact_id}"
    assert b.get(url).status_code == 404
    assert b.patch(url, json={"name": "hijack"}).status_code == 404
    assert b.delete(url).status_code == 404
    # B can create a contact with the same email: contacts are per user.
    same = b.post(
        "/api/v1/contacts",
        json={
            "company_id": world.shared_company_id,
            "kind": "person",
            "name": "B's own entry",
            "email": "person@examplecorp.test",
        },
    )
    assert same.status_code == 201
    a_contact = world.a.get(url).json()
    assert a_contact["name"] == "Fictional Person"
    a_company = world.a.get(f"/api/v1/companies/{world.shared_company_id}").json()
    assert a_company["watching"] is True
    assert [c["id"] for c in a_company["contacts"]] == [world.contact_id]


# ----------------------------------------------------------------- DB layer


def test_rls_hides_other_users_private_rows(world: World, database: Database) -> None:
    world.b.patch(f"/api/v1/jobs/{world.job_id}/user-state", json={"state": "saved"})
    for user_id, other in ((world.a_id, world.b_id), (world.b_id, world.a_id)):
        with database.session(user_id=user_id) as db:
            for table in PRIVATE_TABLES:
                owners = set(
                    db.execute(text(f"select distinct user_id from {table}")).scalars()
                )
                assert owners <= {user_id}, table
            for table in ("company", "job"):
                owners = set(
                    db.execute(
                        text(f"select distinct owner_user_id from {table}")
                    ).scalars()
                )
                assert other not in owners, table


def test_rls_without_context_sees_no_private_rows(
    world: World, database: Database
) -> None:
    with database.session() as db:
        for table in PRIVATE_TABLES:
            assert db.execute(text(f"select count(*) from {table}")).scalar_one() == 0
        for table in ("company", "job"):
            private = db.execute(
                text(f"select count(*) from {table} where owner_user_id is not null")
            ).scalar_one()
            assert private == 0, table


def test_rls_blocks_cross_user_writes(world: World, database: Database) -> None:
    with database.session(user_id=world.b_id) as db:
        for table in PRIVATE_TABLES:
            result = db.connection().execute(
                text(f"delete from {table} where user_id = :a"), {"a": world.a_id}
            )
            assert result.rowcount == 0, table
        updated = db.connection().execute(
            text("update company set name = 'hijack' where owner_user_id = :a"),
            {"a": world.a_id},
        )
        assert updated.rowcount == 0
        db.rollback()

    for statement in (
        "insert into contact (id, user_id, company_id, kind, name) "
        "values (gen_random_uuid(), :a, :c, 'person', 'x')",
        "insert into user_job (id, user_id, job_id) values (gen_random_uuid(), :a, :j)",
        "insert into company (id, owner_user_id, name, name_norm) "
        "values (gen_random_uuid(), :a, 'x', 'x')",
    ):
        with database.session(user_id=world.b_id) as db:
            with pytest.raises(DBAPIError, match="row-level security"):
                db.execute(
                    text(statement),
                    {"a": world.a_id, "c": world.shared_company_id, "j": world.job_id},
                )
    assert world.a.get(f"/api/v1/contacts/{world.contact_id}").status_code == 200
