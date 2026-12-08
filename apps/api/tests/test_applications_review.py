"""Regression tests for review R-111 (T-113): idempotency reservation,
backdated events, follow-up races, effective-signal metrics, DB guards,
CSV and input validation. Concurrency is exercised with two real
transactions on the runtime role. All data is fictional."""

import csv
import io
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, TypeVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.session import Database
from app.modules.applications import service
from app.modules.applications.repo import ApplicationRepo
from app.modules.applications.schemas import (
    ApplicationMutation,
    EventCreate,
    LogSent,
    StatusChange,
)
from tests.app_helpers import (
    add_event,
    create_app,
    days_ago,
    log_sent,
    ok,
    seed_company,
    seed_job,
    set_status,
    undo,
)
from tests.helpers import register, setup_owner

T = TypeVar("T")
BLOCK_WAIT = 0.6  # seconds the second transaction is given to block


@pytest.fixture
def owner(client: TestClient) -> uuid.UUID:
    return uuid.UUID(str(setup_owner(client)["id"]))


@pytest.fixture
def company(owner_engine: Engine, owner: uuid.UUID) -> str:
    return seed_company(owner_engine, "Reviewcorp Fictional")


@pytest.fixture
def job(owner_engine: Engine, company: str) -> str:
    return seed_job(owner_engine, company, "Fictional Platform Engineer")


@pytest.fixture
def pool() -> Iterator[ThreadPoolExecutor]:
    with ThreadPoolExecutor(max_workers=2) as executor:
        yield executor


def in_session(
    database: Database, user_id: uuid.UUID, fn: Callable[[ApplicationRepo], T]
) -> T:
    with database.session(user_id=user_id) as db:
        result = fn(ApplicationRepo(db, user_id))
        db.commit()
        return result


def race(
    database: Database,
    user_id: uuid.UUID,
    pool: ThreadPoolExecutor,
    first: Callable[[ApplicationRepo], Any],
    second: Callable[[ApplicationRepo], T],
) -> tuple[Any, Future[T]]:
    """Run ``first`` in an open transaction, start ``second`` in another
    thread (it must block on a lock), then commit ``first``."""
    db: Session = database.session(user_id=user_id)
    try:
        first_result = first(ApplicationRepo(db, user_id))
        future = pool.submit(in_session, database, user_id, second)
        time.sleep(BLOCK_WAIT)
        assert not future.done(), "second transaction did not block"
        db.commit()
    finally:
        db.close()
    future.result(timeout=30)
    return first_result, future


def detail(client: TestClient, app_id: str) -> dict[str, Any]:
    return ok(client.get(f"/api/v1/applications/{app_id}"))


# ------------------------------------------------------------ idempotency


def test_key_reuse_with_different_payload_is_rejected(
    client: TestClient, job: str
) -> None:
    body = {"job_id": job, "channel": "email", "idempotency_key": "fp-key-00001"}
    first = client.post("/api/v1/applications/log-sent", json=body)
    assert first.status_code == 201
    other = client.post(
        "/api/v1/applications/log-sent", json={**body, "channel": "linkedin"}
    )
    assert other.status_code == 422
    assert "different request" in other.json()["detail"]
    replay = client.post("/api/v1/applications/log-sent", json=body)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert replay.json()["event_id"] == first.json()["event_id"]
    # A failed request does not burn its key.
    bad = client.post(
        "/api/v1/applications/log-sent",
        json={
            "company_id": str(uuid.uuid4()),
            "channel": "email",
            "idempotency_key": "fp-key-00002",
        },
    )
    assert bad.status_code == 404
    retry = client.post(
        "/api/v1/applications/log-sent",
        json={"job_id": job, "channel": "web", "idempotency_key": "fp-key-00002"},
    )
    assert retry.status_code == 200 or retry.status_code == 201
    assert retry.json()["replayed"] is False


def test_concurrent_identical_log_sent_returns_same_application(
    owner: uuid.UUID, job: str, database: Database, pool: ThreadPoolExecutor
) -> None:
    body = LogSent(
        job_id=uuid.UUID(job), channel="email", idempotency_key="race-key-0001"
    )
    first, future = race(
        database,
        owner,
        pool,
        lambda repo: service.log_sent(repo, body),
        lambda repo: service.log_sent(repo, body),
    )
    second: ApplicationMutation = future.result()
    assert second.replayed is True
    assert second.application.id == first.application.id
    assert second.event_id == first.event_id


def test_concurrent_unkeyed_log_sent_for_new_job_shares_application(
    owner: uuid.UUID, job: str, database: Database, pool: ThreadPoolExecutor
) -> None:
    first, future = race(
        database,
        owner,
        pool,
        lambda repo: service.log_sent(
            repo, LogSent(job_id=uuid.UUID(job), channel="email")
        ),
        lambda repo: service.log_sent(
            repo, LogSent(job_id=uuid.UUID(job), channel="linkedin")
        ),
    )
    second = future.result()
    assert second.application.id == first.application.id  # no 409
    assert second.application.channels == ["email", "linkedin"]


# ------------------------------------------------------------- projection


def test_backdated_sent_after_creation_ends_sent_with_follow_up(
    client: TestClient, job: str
) -> None:
    created = create_app(client, job_id=job)
    app = log_sent(client, application_id=created["id"], sent_at=days_ago(1))[
        "application"
    ]
    assert app["status"] == "sent"
    assert app["applied_at"] is not None
    assert app["open_follow_up"] is not None


def test_status_change_to_sent_schedules_follow_up_and_counts(
    client: TestClient, owner_engine: Engine, company: str
) -> None:
    other = seed_company(owner_engine, "Second Fictional Co")
    moved = create_app(client, company_id=company, status="preparing")
    app = set_status(client, moved["id"], "sent")["application"]
    assert app["open_follow_up"] is not None
    assert app["applied_at"] is not None
    log_sent(client, company_id=other)
    metrics = ok(client.get("/api/v1/overview"))["metrics"]
    assert metrics["applications_sent"]["current"] == 2
    assert metrics["companies_contacted"]["current"] == 2


def test_undone_sent_invalidates_automatic_reply_in_metrics(
    client: TestClient, owner: uuid.UUID, job: str, database: Database
) -> None:
    app_id = create_app(client, job_id=job)["id"]
    sent = set_status(client, app_id, "sent")
    in_session(
        database,
        owner,
        lambda repo: service.change_status(
            repo, uuid.UUID(app_id), StatusChange(status="replied"), origin="gmail"
        ),
    )
    assert (
        ok(client.get("/api/v1/overview"))["metrics"]["human_replies"]["current"] == 1
    )
    app = undo(client, app_id, sent["event_id"])["application"]
    assert app["status"] == "saved"
    metrics = ok(client.get("/api/v1/overview"))["metrics"]
    assert metrics["human_replies"]["current"] == 0
    assert metrics["applications_sent"]["current"] == 0


def test_concurrent_status_changes_apply_in_lock_order(
    client: TestClient,
    owner: uuid.UUID,
    job: str,
    database: Database,
    pool: ThreadPoolExecutor,
) -> None:
    app_id = uuid.UUID(create_app(client, job_id=job)["id"])
    race(
        database,
        owner,
        pool,
        lambda repo: service.change_status(
            repo, app_id, StatusChange(status="rejected")
        ),
        lambda repo: service.change_status(repo, app_id, StatusChange(status="offer")),
    )
    assert detail(client, str(app_id))["status"] == "offer"


def test_concurrent_log_sent_keeps_both_channels(
    client: TestClient,
    owner: uuid.UUID,
    job: str,
    database: Database,
    pool: ThreadPoolExecutor,
) -> None:
    app_id = uuid.UUID(create_app(client, job_id=job)["id"])
    race(
        database,
        owner,
        pool,
        lambda repo: service.log_sent(
            repo, LogSent(application_id=app_id, channel="email")
        ),
        lambda repo: service.log_sent(
            repo, LogSent(application_id=app_id, channel="web")
        ),
    )
    assert detail(client, str(app_id))["channels"] == ["email", "web"]


# ------------------------------------------------------------- follow-ups


def test_reply_racing_user_completion_never_overwrites_done(
    client: TestClient,
    owner: uuid.UUID,
    job: str,
    database: Database,
    pool: ThreadPoolExecutor,
) -> None:
    sent = log_sent(client, job_id=job)["application"]
    app_id, fu_id = uuid.UUID(sent["id"]), uuid.UUID(sent["open_follow_up"]["id"])
    # User completes first (holding the locks); the reply waits, then must
    # not touch the done task.
    race(
        database,
        owner,
        pool,
        lambda repo: service.complete_follow_up(repo, fu_id),
        lambda repo: service.add_event(repo, app_id, EventCreate(type="reply_human")),
    )
    app = detail(client, str(app_id))
    assert app["status"] == "replied"
    assert [f["status"] for f in app["follow_ups"]] == ["done"]
    reply = next(e for e in app["events"] if e["type"] == "reply_human")
    app = undo(client, str(app_id), reply["id"])["application"]
    assert app["status"] == "sent"
    assert [f["status"] for f in app["follow_ups"]] == ["done"]  # not reopened
    assert app["open_follow_up"] is None


def test_user_completion_racing_reply_gets_conflict(
    client: TestClient,
    owner: uuid.UUID,
    job: str,
    database: Database,
    pool: ThreadPoolExecutor,
) -> None:
    sent = log_sent(client, job_id=job)["application"]
    app_id, fu_id = uuid.UUID(sent["id"]), uuid.UUID(sent["open_follow_up"]["id"])

    def complete(repo: ApplicationRepo) -> str:
        try:
            service.complete_follow_up(repo, fu_id)
        except service.ConflictError:
            return "conflict"
        return "done"

    _, future = race(
        database,
        owner,
        pool,
        lambda repo: service.add_event(repo, app_id, EventCreate(type="reply_human")),
        complete,
    )
    assert future.result() == "conflict"
    task = detail(client, str(app_id))["follow_ups"][0]
    assert (task["status"], task["cancel_reason"]) == ("cancelled", "reply_received")


def test_undo_reply_does_not_reopen_user_cancelled_task(
    client: TestClient, job: str
) -> None:
    sent = log_sent(client, job_id=job)["application"]
    ok(client.post(f"/api/v1/follow-ups/{sent['open_follow_up']['id']}/cancel"))
    reply = add_event(client, sent["id"], type="reply_human")
    app = undo(client, sent["id"], reply["event_id"])["application"]
    assert app["open_follow_up"] is None
    assert app["follow_ups"][0]["cancel_reason"] == "user"


# -------------------------------------------------------------- DB guards


def test_event_references_must_stay_within_application(
    client: TestClient, owner: uuid.UUID, company: str, database: Database
) -> None:
    a = log_sent(client, company_id=company)
    b = create_app(client, company_id=company, status="preparing")
    with database.session(user_id=owner) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text(
                    "insert into application_event (id, user_id, application_id, type, "
                    "occurred_at, idempotency_key, reverts_event_id) values "
                    "(gen_random_uuid(), :u, :b, 'reverted', now(), 'x-app', :e)"
                ),
                {"u": owner, "b": b["id"], "e": a["event_id"]},
            )
    with database.session(user_id=owner) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text(
                    "insert into follow_up_task (id, user_id, application_id, "
                    "source_event_id, due_at, original_due_at) values "
                    "(gen_random_uuid(), :u, :b, :e, now(), now())"
                ),
                {"u": owner, "b": b["id"], "e": a["event_id"]},
            )


def test_application_cannot_reference_another_users_private_catalog(
    app: Any,
    client: TestClient,
    owner: uuid.UUID,
    owner_engine: Engine,
    database: Database,
) -> None:
    from tests.helpers import browser

    other = browser(app)
    other_id = uuid.UUID(str(register(other)["id"]))
    private_company = seed_company(
        owner_engine, "Private To Other", owner_user_id=other_id
    )
    private_job = seed_job(owner_engine, None, "Private Job", owner_user_id=other_id)
    shared = seed_company(owner_engine, "Shared For Guard")
    with database.session(user_id=owner) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text(
                    "insert into application (id, user_id, company_id, kind) "
                    "values (gen_random_uuid(), :u, :c, 'spontaneous')"
                ),
                {"u": owner, "c": private_company},
            )
    with database.session(user_id=owner) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text(
                    "insert into application (id, user_id, company_id, job_id, kind) "
                    "values (gen_random_uuid(), :u, :c, :j, 'posted')"
                ),
                {"u": owner, "c": shared, "j": private_job},
            )
    # The API refuses too (404), and a shared reference is fine.
    r = client.post("/api/v1/applications", json={"company_id": private_company})
    assert r.status_code == 404
    assert create_app(client, company_id=shared)["company"]["id"] == shared


# --------------------------------------------------------- CSV and inputs


def test_csv_escapes_lf_fullwidth_and_leading_space(
    client: TestClient, company: str
) -> None:
    create_app(client, company_id=company, notes="\n=cmd")
    create_app(client, company_id=company, notes="＝SUM(A1)")
    create_app(client, company_id=company, notes="  @cmd")
    create_app(client, company_id=company, notes="plain - text")
    rows = list(
        csv.reader(io.StringIO(client.get("/api/v1/applications/export.csv").text))
    )
    notes = {r[rows[0].index("notes")] for r in rows[1:]}
    assert notes == {"'\n=cmd", "'＝SUM(A1)", "'  @cmd", "plain - text"}


def test_nul_and_naive_datetimes_are_rejected(client: TestClient, job: str) -> None:
    app_id = create_app(client, job_id=job)["id"]
    r = client.post(
        f"/api/v1/applications/{app_id}/events", json={"type": "note", "text": "a\x00b"}
    )
    assert r.status_code == 422
    r = client.patch(f"/api/v1/applications/{app_id}", json={"notes": "x\x00"})
    assert r.status_code == 422
    r = client.post(
        f"/api/v1/applications/{app_id}/events",
        json={"type": "interview_scheduled", "scheduled_at": "2026-12-20T10:00:00"},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/v1/applications/log-sent",
        json={"job_id": job, "channel": "email", "sent_at": "2026-12-01T10:00:00"},
    )
    assert r.status_code == 422


def test_sort_by_status_pages_without_duplicates(
    client: TestClient, company: str
) -> None:
    ids = {create_app(client, company_id=company)["id"] for _ in range(5)}
    seen: list[str] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"sort": "status", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = ok(client.get("/api/v1/applications", params=params))
        seen += [a["id"] for a in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert sorted(seen) == sorted(ids)
