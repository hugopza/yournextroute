"""Two-user isolation for application, application_contact,
application_event and follow_up_task (API and RLS layers)."""

import csv
import io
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
from tests.app_helpers import log_sent, seed_company, seed_contact, seed_job
from tests.helpers import browser, register, setup_owner

TABLES = ("application", "application_contact", "application_event", "follow_up_task")


@dataclass
class World:
    a: TestClient
    b: TestClient
    a_id: uuid.UUID
    b_id: uuid.UUID
    company_id: str
    job_id: str
    app_id: str
    event_id: str
    contact_id: str
    follow_up_id: str


@pytest.fixture
def world(app: FastAPI, owner_engine: Engine) -> Iterator[World]:
    a, b = browser(app), browser(app)
    a_user, b_user = setup_owner(a), register(b)
    company = seed_company(owner_engine, "Shared Fictional Co")
    job = seed_job(owner_engine, company, "Shared Fictional Job")
    contact = seed_contact(a, company, "A's Fictional Contact")
    sent = log_sent(
        a,
        job_id=job,
        contact_ids=[contact],
        message="A's private fictional message",
        idempotency_key="shared-key-0001",
    )
    app_id = sent["application"]["id"]
    a.patch(f"/api/v1/applications/{app_id}", json={"notes": "A's private notes"})
    yield World(
        a=a,
        b=b,
        a_id=uuid.UUID(str(a_user["id"])),
        b_id=uuid.UUID(str(b_user["id"])),
        company_id=company,
        job_id=job,
        app_id=app_id,
        event_id=sent["event_id"],
        contact_id=contact,
        follow_up_id=sent["application"]["open_follow_up"]["id"],
    )


def test_b_cannot_read_or_change_a_applications(world: World) -> None:
    b, base = world.b, f"/api/v1/applications/{world.app_id}"
    assert b.get("/api/v1/applications").json()["items"] == []
    board = b.get("/api/v1/applications/board").json()
    assert all(c["count"] == 0 and c["items"] == [] for c in board["columns"])
    assert b.get(base).status_code == 404
    assert b.patch(base, json={"notes": "hijack"}).status_code == 404
    assert b.post(f"{base}/status", json={"status": "closed"}).status_code == 404
    assert (
        b.post(f"{base}/events", json={"type": "note", "text": "x"}).status_code == 404
    )
    assert b.post(f"{base}/events/{world.event_id}/undo").status_code == 404
    assert (
        b.post(f"{base}/contacts", json={"contact_id": world.contact_id}).status_code
        == 404
    )
    assert b.delete(f"{base}/contacts/{world.contact_id}").status_code == 404
    r = b.post(
        "/api/v1/applications/log-sent",
        json={"application_id": world.app_id, "channel": "email"},
    )
    assert r.status_code == 404
    rows = list(csv.reader(io.StringIO(b.get("/api/v1/applications/export.csv").text)))
    assert len(rows) == 1  # header only
    overview = b.get("/api/v1/overview").json()
    personal = {
        k: v for k, v in overview["metrics"].items() if k != "new_opportunities"
    }
    assert all(m["current"] == 0 for m in personal.values())
    assert overview["metrics"]["new_opportunities"]["current"] == 1  # shared job
    assert sum(overview["pipeline"].values()) == 0


def test_b_cannot_touch_a_follow_ups(world: World) -> None:
    b = world.b
    assert b.get("/api/v1/follow-ups").json()["items"] == []
    fu = f"/api/v1/follow-ups/{world.follow_up_id}"
    assert b.post(f"{fu}/complete").status_code == 404
    assert b.post(f"{fu}/cancel").status_code == 404
    assert b.post(f"{fu}/snooze", json={"days": 2}).status_code == 404


def test_b_has_independent_applications(world: World) -> None:
    b = world.b
    # B may apply to the same shared job: the active rule is per user.
    mine = log_sent(b, job_id=world.job_id, idempotency_key="shared-key-0001")
    assert mine["replayed"] is False  # idempotency keys are per user
    b_app = mine["application"]["id"]
    # B cannot attach A's contact to B's own application.
    r = b.post(
        f"/api/v1/applications/{b_app}/contacts", json={"contact_id": world.contact_id}
    )
    assert r.status_code == 404
    r = b.post(
        "/api/v1/applications/log-sent",
        json={
            "job_id": world.job_id,
            "channel": "email",
            "contact_ids": [world.contact_id],
        },
    )
    assert r.status_code == 404
    # B cannot undo A's event through B's own application.
    assert (
        b.post(f"/api/v1/applications/{b_app}/events/{world.event_id}/undo").status_code
        == 404
    )
    a_detail = world.a.get(f"/api/v1/applications/{world.app_id}").json()
    assert a_detail["notes"] == "A's private notes"
    assert a_detail["status"] == "sent"
    assert [c["contact_id"] for c in a_detail["contacts"]] == [world.contact_id]
    assert len(world.a.get("/api/v1/applications").json()["items"]) == 1


def test_rls_hides_application_rows(world: World, database: Database) -> None:
    for user_id, expected in ((world.b_id, 0), (world.a_id, 1)):
        with database.session(user_id=user_id) as db:
            counts = {
                t: db.execute(text(f"select count(*) from {t}")).scalar_one()
                for t in TABLES
            }
        if expected == 0:
            assert counts == dict.fromkeys(TABLES, 0)
        else:
            assert counts["application"] == 1
            assert counts["application_contact"] == 1
            assert counts["application_event"] == 2  # created + sent
            assert counts["follow_up_task"] == 1
    with database.session() as db:  # no user context: fail-closed
        for t in TABLES:
            assert db.execute(text(f"select count(*) from {t}")).scalar_one() == 0


def test_rls_blocks_cross_user_writes(world: World, database: Database) -> None:
    with database.session(user_id=world.b_id) as db:
        # Rows owned by A are invisible, so updates touch nothing.
        touched = db.execute(
            text("update application set notes = 'x' where id = :id returning id"),
            {"id": world.app_id},
        ).all()
        assert touched == []
        touched = db.execute(
            text(
                "update follow_up_task set status = 'done' where id = :id returning id"
            ),
            {"id": world.follow_up_id},
        ).all()
        assert touched == []
        db.rollback()
    with database.session(user_id=world.b_id) as db:
        with pytest.raises(DBAPIError):  # WITH CHECK: cannot write as A
            db.execute(
                text(
                    "insert into application (id, user_id, company_id, kind) "
                    "values (gen_random_uuid(), :u, :c, 'spontaneous')"
                ),
                {"u": world.a_id, "c": world.company_id},
            )
    with database.session(user_id=world.b_id) as db:
        with pytest.raises(DBAPIError):  # composite FK: B's row -> A's application
            db.execute(
                text(
                    "insert into application_event (id, user_id, application_id, type, "
                    "occurred_at, idempotency_key) values (gen_random_uuid(), :u, :a, "
                    "'note', now(), 'k-cross')"
                ),
                {"u": world.b_id, "a": world.app_id},
            )
    with database.session(user_id=world.b_id) as db:
        with pytest.raises(DBAPIError):  # composite FK: B's link -> A's contact
            db.execute(
                text(
                    "insert into application (id, user_id, company_id, kind) "
                    "values ('00000000-0000-7000-8000-000000000001', :u, :c, "
                    "'spontaneous')"
                ),
                {"u": world.b_id, "c": world.company_id},
            )
            db.execute(
                text(
                    "insert into application_contact (id, user_id, application_id, "
                    "contact_id) values (gen_random_uuid(), :u, "
                    "'00000000-0000-7000-8000-000000000001', :c)"
                ),
                {"u": world.b_id, "c": world.contact_id},
            )
