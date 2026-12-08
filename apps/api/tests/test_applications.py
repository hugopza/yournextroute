"""Applications API against real Postgres: transitions, undo, idempotent log
sent, follow-ups, one-active-per-job, spontaneous, contacts/channels, CSV,
event immutability. All data is fictional."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db.session import Database
from app.modules.applications import service
from app.modules.applications.repo import ApplicationRepo
from app.modules.applications.schemas import EventCreate, StatusChange
from tests.app_helpers import (
    add_event,
    create_app,
    days_ago,
    log_sent,
    ok,
    seed_company,
    seed_contact,
    seed_job,
    set_status,
    undo,
)
from tests.helpers import setup_owner


@pytest.fixture
def owner(client: TestClient) -> uuid.UUID:
    return uuid.UUID(str(setup_owner(client)["id"]))


@pytest.fixture
def company(owner_engine: Engine, owner: uuid.UUID) -> str:
    return seed_company(owner_engine, "Examplecorp Fictional")


@pytest.fixture
def job(owner_engine: Engine, company: str) -> str:
    return seed_job(owner_engine, company, "Junior Backend Engineer")


def detail(client: TestClient, app_id: str) -> dict[str, Any]:
    return ok(client.get(f"/api/v1/applications/{app_id}"))


def open_follow_up(app: dict[str, Any]) -> dict[str, Any] | None:
    value: dict[str, Any] | None = app["open_follow_up"]
    return value


def test_applications_require_auth(app: Any) -> None:
    from tests.helpers import browser

    c = browser(app)
    assert c.get("/api/v1/applications").status_code == 401
    assert c.get("/api/v1/overview").status_code == 401
    assert c.get("/api/v1/follow-ups").status_code == 401


def test_create_from_job_and_spontaneous(
    client: TestClient, company: str, job: str
) -> None:
    posted = create_app(client, job_id=job)
    assert posted["kind"] == "posted"
    assert posted["status"] == "saved"
    assert posted["title"] == "Junior Backend Engineer"
    assert posted["company"]["id"] == company
    assert posted["job"]["id"] == job
    assert [e["type"] for e in posted["events"]] == ["created"]
    assert posted["events"][0]["reversible"] is False

    spont = create_app(
        client, company_id=company, title="Backend (spontaneous)", status="preparing"
    )
    assert spont["kind"] == "spontaneous" and spont["job"] is None
    assert spont["status"] == "preparing"
    assert spont["other_active_at_company"] == 1  # multiple per company allowed

    missing = client.post("/api/v1/applications", json={})
    assert missing.status_code == 422
    unknown = client.post(
        "/api/v1/applications", json={"company_id": str(uuid.uuid4())}
    )
    assert unknown.status_code == 404


def test_one_active_application_per_job(
    client: TestClient, company: str, job: str
) -> None:
    first = create_app(client, job_id=job)
    dup = client.post("/api/v1/applications", json={"job_id": job})
    assert dup.status_code == 409
    set_status(client, first["id"], "rejected")
    second = create_app(client, job_id=job)  # re-apply after a terminal status
    assert second["id"] != first["id"]
    # Re-opening the rejected one would make two active applications: 409.
    reopen = client.post(
        f"/api/v1/applications/{first['id']}/status", json={"status": "sent"}
    )
    assert reopen.status_code == 409
    assert detail(client, first["id"])["status"] == "rejected"


def test_manual_changes_go_anywhere_and_are_events(
    client: TestClient, job: str
) -> None:
    app_id = create_app(client, job_id=job)["id"]
    for status in ("offer", "saved", "closed", "interview", "preparing"):
        result = set_status(client, app_id, status)
        assert result["application"]["status"] == status
        assert result["event_id"] is not None
        assert result["application"]["status_origin"] == "manual"
    events = detail(client, app_id)["events"]
    changes = [
        (e["from_status"], e["to_status"])
        for e in events
        if e["type"] == "status_changed"
    ]
    assert changes[0] == ("interview", "preparing")  # newest first
    assert len(changes) == 5
    same = set_status(client, app_id, "preparing")
    assert same["event_id"] is None  # no-op appends nothing


def test_undo_status_change_recomputes_projection(client: TestClient, job: str) -> None:
    app_id = create_app(client, job_id=job)["id"]
    sent = set_status(client, app_id, "sent")
    rejected = set_status(client, app_id, "rejected")
    result = undo(client, app_id, rejected["event_id"])
    assert result["application"]["status"] == "sent"
    events = result["application"]["events"]
    assert events[0]["type"] == "reverted"
    assert events[0]["reverts_event_id"] == rejected["event_id"]
    target = next(e for e in events if e["id"] == rejected["event_id"])
    assert target["reverted_by_event_id"] == events[0]["id"]
    assert target["reversible"] is False
    # Undo twice: replay, no second reverted event.
    again = undo(client, app_id, rejected["event_id"])
    assert again["replayed"] is True
    assert sum(e["type"] == "reverted" for e in again["application"]["events"]) == 1
    # Undo the earlier change too: back to saved.
    assert undo(client, app_id, sent["event_id"])["application"]["status"] == "saved"
    # A reverted event or the created event cannot be undone.
    created = next(e for e in again["application"]["events"] if e["type"] == "created")
    assert (
        client.post(
            f"/api/v1/applications/{app_id}/events/{created['id']}/undo"
        ).status_code
        == 409
    )
    revert_id = events[0]["id"]
    assert (
        client.post(
            f"/api/v1/applications/{app_id}/events/{revert_id}/undo"
        ).status_code
        == 409
    )
    # Unknown event / event of another application: 404.
    other = create_app(client, company_id=detail(client, app_id)["company"]["id"])
    assert (
        client.post(
            f"/api/v1/applications/{other['id']}/events/{sent['event_id']}/undo"
        ).status_code
        == 404
    )


def test_log_sent_creates_everything_in_one_call(
    client: TestClient, company: str, job: str
) -> None:
    jane = seed_contact(client, company, "Jane Fictional")
    result = log_sent(
        client,
        job_id=job,
        channel="email",
        contact_ids=[jane],
        cv_label="CV v2 fictional",
        message="Hello, fictional message.",
        idempotency_key="log-sent-key-0001",
    )
    assert result["created_application"] is True and result["replayed"] is False
    app = result["application"]
    assert app["status"] == "sent"
    assert app["channels"] == ["email"]
    assert app["cv_label"] == "CV v2 fictional"
    assert [c["contact_id"] for c in app["contacts"]] == [jane]
    assert app["applied_at"] is not None
    sent_event = next(e for e in app["events"] if e["type"] == "sent")
    assert sent_event["id"] == result["event_id"]
    assert sent_event["payload"]["message"] == "Hello, fictional message."
    fu = open_follow_up(app)
    assert fu is not None
    due = datetime.fromisoformat(fu["due_at"])
    sent_at = datetime.fromisoformat(sent_event["occurred_at"])
    assert due - sent_at == timedelta(days=7)


def test_log_sent_is_idempotent(client: TestClient, company: str, job: str) -> None:
    body = {"job_id": job, "channel": "linkedin", "idempotency_key": "dbl-click-0001"}
    first = client.post("/api/v1/applications/log-sent", json=body)
    second = client.post("/api/v1/applications/log-sent", json=body)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert second.json()["event_id"] == first.json()["event_id"]
    items = ok(client.get("/api/v1/applications"))["items"]
    assert len(items) == 1
    app = detail(client, items[0]["id"])
    assert sum(e["type"] == "sent" for e in app["events"]) == 1
    assert len(app["follow_ups"]) == 1
    # The same key for a different action is a conflict.
    reuse = client.post(
        f"/api/v1/applications/{items[0]['id']}/events",
        json={"type": "note", "text": "x", "idempotency_key": "dbl-click-0001"},
    )
    assert reuse.status_code == 409


def test_log_sent_reuses_active_application_and_supports_multiple_contacts(
    client: TestClient, company: str, job: str
) -> None:
    a = seed_contact(client, company, "Alice Fictional")
    b = seed_contact(client, company, "Bob Fictional")
    created = create_app(client, job_id=job, status="preparing")
    first = log_sent(client, job_id=job, channel="email", contact_ids=[a])
    assert first["created_application"] is False
    assert first["application"]["id"] == created["id"]
    second = log_sent(
        client, application_id=created["id"], channel="linkedin", contact_ids=[a, b]
    )
    app = second["application"]
    assert app["channels"] == ["email", "linkedin"]
    assert sorted(c["name"] for c in app["contacts"]) == [
        "Alice Fictional",
        "Bob Fictional",
    ]
    assert sum(e["type"] == "sent" for e in app["events"]) == 2
    # Only one open follow-up, for the latest message.
    fus = app["follow_ups"]
    assert [f["status"] for f in fus].count("open") == 1
    assert open_follow_up(app)["source_event_id"] == second["event_id"]  # type: ignore[index]
    assert ok(client.get("/api/v1/applications"))["items"].__len__() == 1


def test_log_sent_spontaneous_without_job(client: TestClient, company: str) -> None:
    result = log_sent(
        client, company_id=company, channel="email", title="Platform role"
    )
    app = result["application"]
    assert app["kind"] == "spontaneous" and app["job"] is None
    assert app["status"] == "sent" and app["title"] == "Platform role"
    # Another spontaneous log at the same company (already sent) -> new application.
    again = log_sent(client, company_id=company, channel="other")
    assert again["created_application"] is True
    assert again["application"]["id"] != app["id"]
    # A prepared (unsent) spontaneous application is reused.
    prepared = create_app(client, company_id=company, status="preparing")
    third = log_sent(client, company_id=company, channel="web")
    assert third["application"]["id"] == prepared["id"]


def test_log_sent_validation(client: TestClient, company: str) -> None:
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    r = client.post(
        "/api/v1/applications/log-sent",
        json={"company_id": company, "channel": "email", "sent_at": future},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/v1/applications/log-sent",
        json={"company_id": company, "channel": "fax"},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/v1/applications/log-sent",
        json={
            "company_id": company,
            "channel": "email",
            "contact_ids": [str(uuid.uuid4())],
        },
    )
    assert r.status_code == 404
    assert ok(client.get("/api/v1/applications"))["items"] == []  # nothing half-done


def test_follow_up_cancelled_on_reply_and_restored_on_undo(
    client: TestClient, job: str
) -> None:
    sent = log_sent(client, job_id=job)
    app_id = sent["application"]["id"]
    auto = add_event(
        client, app_id, type="reply_auto", text="We received your application"
    )
    assert auto["application"]["status"] == "sent"  # auto-ack changes nothing
    assert open_follow_up(auto["application"]) is not None
    bounce = add_event(client, app_id, type="bounce")
    assert bounce["application"]["status"] == "sent"
    reply = add_event(client, app_id, type="reply_human", channel="email")
    app = reply["application"]
    assert app["status"] == "replied"
    assert app["last_human_reply_at"] is not None
    assert open_follow_up(app) is None
    cancelled = app["follow_ups"][0]
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancel_reason"] == "reply_received"
    assert cancelled["cancelled_by_event_id"] == reply["event_id"]
    restored = undo(client, app_id, reply["event_id"])["application"]
    assert restored["status"] == "sent"
    assert restored["last_human_reply_at"] is None
    assert open_follow_up(restored)["id"] == cancelled["id"]  # type: ignore[index]


@pytest.mark.parametrize(
    ("action", "reason"),
    [
        (
            {
                "type": "interview_scheduled",
                "scheduled_at": "2026-12-20T10:00:00+00:00",
            },
            "interview",
        ),
        ({"status": "offer"}, "offer"),
        ({"status": "rejected"}, "rejected"),
        ({"status": "withdrawn"}, "withdrawn"),
        ({"status": "closed"}, "closed"),
    ],
)
def test_follow_up_auto_cancel_reasons(
    client: TestClient, job: str, action: dict[str, Any], reason: str
) -> None:
    app_id = log_sent(client, job_id=job)["application"]["id"]
    if "status" in action:
        app = set_status(client, app_id, action["status"])["application"]
    else:
        app = add_event(client, app_id, **action)["application"]
    assert open_follow_up(app) is None
    assert app["follow_ups"][0]["cancel_reason"] == reason


def test_undo_sent_cancels_follow_up_and_status(client: TestClient, job: str) -> None:
    created = create_app(client, job_id=job, status="preparing")
    sent = log_sent(client, application_id=created["id"])
    app = undo(client, created["id"], sent["event_id"])["application"]
    assert app["status"] == "preparing"
    assert app["applied_at"] is None
    assert open_follow_up(app) is None
    assert app["follow_ups"][0]["cancel_reason"] == "sent_reverted"


def test_follow_up_days_from_settings(client: TestClient, job: str) -> None:
    r = client.patch("/api/v1/settings", json={"followup_days": 3})
    assert r.status_code == 200, r.text
    result = log_sent(client, job_id=job, sent_at=days_ago(1))
    fu = open_follow_up(result["application"])
    assert fu is not None
    sent_at = datetime.fromisoformat(
        next(e for e in result["application"]["events"] if e["type"] == "sent")[
            "occurred_at"
        ]
    )
    assert datetime.fromisoformat(fu["due_at"]) - sent_at == timedelta(days=3)


def test_follow_up_list_complete_snooze_cancel(
    client: TestClient, owner_engine: Engine, company: str
) -> None:
    overdue = log_sent(client, company_id=company, sent_at=days_ago(10))
    upcoming = log_sent(client, company_id=company, channel="linkedin")
    listed = ok(client.get("/api/v1/follow-ups", params={"due": "overdue"}))["items"]
    assert [f["application_id"] for f in listed] == [overdue["application"]["id"]]
    assert listed[0]["overdue"] is True
    assert listed[0]["company"]["name"] == "Examplecorp Fictional"
    upcoming_items = ok(client.get("/api/v1/follow-ups", params={"due": "upcoming"}))[
        "items"
    ]
    assert [f["application_id"] for f in upcoming_items] == [
        upcoming["application"]["id"]
    ]

    fu_id = listed[0]["id"]
    snoozed = ok(client.post(f"/api/v1/follow-ups/{fu_id}/snooze", json={"days": 3}))
    assert datetime.fromisoformat(snoozed["due_at"]) > datetime.now(UTC) + timedelta(
        days=2
    )
    assert snoozed["original_due_at"] != snoozed["due_at"]
    assert client.post(f"/api/v1/follow-ups/{fu_id}/snooze", json={}).status_code == 422
    assert (
        client.post(
            f"/api/v1/follow-ups/{fu_id}/snooze", json={"until": days_ago(1)}
        ).status_code
        == 422
    )
    done = ok(client.post(f"/api/v1/follow-ups/{fu_id}/complete"))
    assert done["status"] == "done" and done["completed_at"]
    assert client.post(f"/api/v1/follow-ups/{fu_id}/complete").status_code == 409

    other_id = upcoming_items[0]["id"]
    cancelled = ok(client.post(f"/api/v1/follow-ups/{other_id}/cancel"))
    assert cancelled["cancel_reason"] == "user"
    # A user-cancelled follow-up is not restored by later rebuilds.
    app_id = upcoming["application"]["id"]
    note = add_event(client, app_id, type="note", text="fictional note")
    assert open_follow_up(note["application"]) is None
    assert ok(client.get("/api/v1/follow-ups"))["items"] == []  # default: open only
    assert client.post(f"/api/v1/follow-ups/{uuid.uuid4()}/cancel").status_code == 404


def test_silence_never_rejects(client: TestClient, job: str) -> None:
    app_id = log_sent(client, job_id=job, sent_at=days_ago(60))["application"]["id"]
    app = add_event(client, app_id, type="note", text="still nothing")["application"]
    assert app["status"] == "sent"
    assert app["follow_up_due"] is True
    board = ok(client.get("/api/v1/applications/board"))
    rejected = next(c for c in board["columns"] if c["status"] == "rejected")
    assert rejected["count"] == 0


def test_interview_requires_date_and_moves_forward_only(
    client: TestClient, job: str
) -> None:
    app_id = create_app(client, job_id=job)["id"]
    r = client.post(
        f"/api/v1/applications/{app_id}/events", json={"type": "interview_scheduled"}
    )
    assert r.status_code == 422
    set_status(client, app_id, "offer")
    app = add_event(
        client,
        app_id,
        type="interview_scheduled",
        scheduled_at="2026-12-20T10:00:00+00:00",
    )["application"]
    assert app["status"] == "offer"  # implied moves never go backwards
    set_status(client, app_id, "rejected")
    app = add_event(client, app_id, type="reply_human")["application"]
    assert app["status"] == "rejected"  # nor out of a terminal status


def test_automatic_changes_only_forward(
    client: TestClient, owner: uuid.UUID, job: str, database: Database
) -> None:
    app_id = uuid.UUID(log_sent(client, job_id=job)["application"]["id"])
    with database.session(user_id=owner) as db:
        repo = ApplicationRepo(db, owner)
        with pytest.raises(service.ConflictError):
            service.change_status(
                repo, app_id, StatusChange(status="withdrawn"), origin="gmail"
            )
        with pytest.raises(service.ConflictError):
            service.change_status(
                repo, app_id, StatusChange(status="offer"), origin="ai"
            )
        result = service.change_status(
            repo,
            app_id,
            StatusChange(status="replied"),
            origin="gmail",
            explanation="Human reply detected (fictional)",
        )
        assert result.application.status == "replied"
        assert result.application.status_origin == "gmail"
        with pytest.raises(service.ConflictError):
            service.change_status(
                repo, app_id, StatusChange(status="sent"), origin="gmail"
            )
        # An automatic auto-ack never changes status.
        auto = service.add_event(
            repo, app_id, EventCreate(type="reply_auto"), origin="gmail"
        )
        assert auto.application.status == "replied"
        db.commit()
    # The user can always correct an automatic change.
    app = set_status(client, str(app_id), "sent")["application"]
    assert app["status"] == "sent" and app["status_origin"] == "manual"


def test_projection_ignores_automatic_event_invalidated_by_undo(
    client: TestClient, owner: uuid.UUID, job: str, database: Database
) -> None:
    app_id = create_app(client, job_id=job)["id"]
    manual_sent = set_status(client, app_id, "sent")
    with database.session(user_id=owner) as db:
        repo = ApplicationRepo(db, owner)
        service.change_status(
            repo, uuid.UUID(app_id), StatusChange(status="rejected"), origin="gmail"
        )
        db.commit()
    # Undo the manual Sent: from saved, gmail may not move to rejected.
    app = undo(client, app_id, manual_sent["event_id"])["application"]
    assert app["status"] == "saved"


def test_list_filters_sort_and_board(
    client: TestClient, owner_engine: Engine, company: str, job: str
) -> None:
    other_company = seed_company(owner_engine, "Fictionalabs")
    posted = create_app(client, job_id=job)
    spont = log_sent(client, company_id=other_company, channel="linkedin", title="Data")
    prep = create_app(client, company_id=company, status="preparing", notes="100%_odd")

    def ids(**params: Any) -> list[str]:
        return [
            a["id"]
            for a in ok(client.get("/api/v1/applications", params=params))["items"]
        ]

    assert set(ids()) == {posted["id"], spont["application"]["id"], prep["id"]}
    assert ids(status=["saved", "preparing"], sort="created") == [
        prep["id"],
        posted["id"],
    ]
    assert ids(kind="spontaneous", status="sent") == [spont["application"]["id"]]
    assert ids(company_id=other_company) == [spont["application"]["id"]]
    assert ids(channel="linkedin") == [spont["application"]["id"]]
    assert ids(has_open_follow_up=True) == [spont["application"]["id"]]
    assert set(ids(has_open_follow_up=False)) == {posted["id"], prep["id"]}
    assert ids(q="fictionalabs") == [spont["application"]["id"]]
    assert ids(q="%_") == [prep["id"]]  # LIKE wildcards are literal
    assert ids(q="junior backend") == [posted["id"]]
    assert (
        ids(sort="company")[0] == posted["id"] or ids(sort="company")[0] == prep["id"]
    )
    page = ok(client.get("/api/v1/applications", params={"limit": 2}))
    assert len(page["items"]) == 2 and page["next_cursor"]
    rest = ok(
        client.get(
            "/api/v1/applications", params={"limit": 2, "cursor": page["next_cursor"]}
        )
    )
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None
    assert (
        client.get("/api/v1/applications", params={"cursor": "bad!"}).status_code == 422
    )

    board = ok(client.get("/api/v1/applications/board"))
    assert [c["status"] for c in board["columns"]] == [
        "saved",
        "preparing",
        "sent",
        "replied",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
        "closed",
    ]
    counts = {c["status"]: c["count"] for c in board["columns"]}
    assert counts["saved"] == counts["preparing"] == counts["sent"] == 1
    sent_col = next(c for c in board["columns"] if c["status"] == "sent")
    assert sent_col["items"][0]["open_follow_up"] is not None
    filtered = ok(client.get("/api/v1/applications/board", params={"kind": "posted"}))
    assert sum(c["count"] for c in filtered["columns"]) == 1


def test_patch_fields_and_contacts(client: TestClient, company: str, job: str) -> None:
    app_id = create_app(client, job_id=job)["id"]
    patched = ok(
        client.patch(
            f"/api/v1/applications/{app_id}",
            json={
                "notes": "fictional notes",
                "cv_label": "CV v1",
                "channels": ["web", "email", "web"],
            },
        )
    )
    assert patched["notes"] == "fictional notes"
    assert patched["channels"] == ["email", "web"]
    assert (
        client.patch(
            f"/api/v1/applications/{app_id}", json={"status": "offer"}
        ).status_code
        == 422
    )

    contact = seed_contact(client, company, "Carol Fictional")
    attached = ok(
        client.post(
            f"/api/v1/applications/{app_id}/contacts",
            json={"contact_id": contact, "role": "hiring_manager"},
        ),
        201,
    )
    assert attached["contacts"][0]["role"] == "hiring_manager"
    assert attached["contacts_count"] == 1
    dup = client.post(
        f"/api/v1/applications/{app_id}/contacts", json={"contact_id": contact}
    )
    assert dup.status_code == 409
    missing = client.post(
        f"/api/v1/applications/{app_id}/contacts",
        json={"contact_id": str(uuid.uuid4())},
    )
    assert missing.status_code == 404
    r = client.delete(f"/api/v1/applications/{app_id}/contacts/{contact}")
    assert r.status_code == 204
    assert (
        client.delete(f"/api/v1/applications/{app_id}/contacts/{contact}").status_code
        == 404
    )
    events = [e["type"] for e in detail(client, app_id)["events"]]
    assert events[:2] == ["contact_removed", "contact_added"]


def test_event_rows_are_immutable(
    client: TestClient,
    job: str,
    database: Database,
    owner: uuid.UUID,
    owner_engine: Engine,
) -> None:
    app_id = log_sent(client, job_id=job)["application"]["id"]
    with database.session(user_id=owner) as db:
        with pytest.raises(DBAPIError):  # no UPDATE grant for the runtime role
            db.execute(text("update application_event set type = 'note'"))
    with database.session(user_id=owner) as db:
        with pytest.raises(DBAPIError):  # no DELETE grant
            db.execute(text("delete from application_event"))
    with owner_engine.connect() as conn:  # even the owner hits the trigger
        with pytest.raises(DBAPIError):
            conn.execute(text("update application_event set payload = '{}'::jsonb"))
    assert len(detail(client, app_id)["events"]) == 2


def test_csv_export_escapes_formulas(
    client: TestClient, owner_engine: Engine, owner: uuid.UUID
) -> None:
    evil = seed_company(owner_engine, '=HYPERLINK("http://evil.test")')
    log_sent(client, company_id=evil, title="+SUM(A1:A2)", channel="email")
    create_app(client, company_id=evil, notes="-2+3", status="preparing")
    create_app(client, company_id=evil, notes="@cmd", title='Normal, "quoted" title')
    r = client.get("/api/v1/applications/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    header, body = rows[0], rows[1:]
    assert header[:5] == ["id", "company", "title", "kind", "status"]
    assert len(body) == 3
    for row in body:
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@")), cell
    companies = {row[1] for row in body}
    assert companies == {'\'=HYPERLINK("http://evil.test")'}
    titles = {row[2] for row in body}
    assert "'+SUM(A1:A2)" in titles and 'Normal, "quoted" title' in titles
    notes = {row[header.index("notes")] for row in body}
    assert {"'-2+3", "'@cmd"} <= notes
    only_sent = client.get("/api/v1/applications/export.csv", params={"status": "sent"})
    assert len(list(csv.reader(io.StringIO(only_sent.text)))) == 2


def test_dates_must_be_timezone_aware(client: TestClient, job: str) -> None:
    app_id = create_app(client, job_id=job)["id"]
    r = client.post(
        f"/api/v1/applications/{app_id}/status",
        json={"status": "sent", "occurred_at": "2026-12-01T10:00:00"},
    )
    assert r.status_code == 422
