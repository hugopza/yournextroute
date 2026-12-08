"""Overview metrics against real Postgres (fictional data)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from tests.app_helpers import (
    add_event,
    create_app,
    days_ago,
    log_sent,
    ok,
    seed_company,
    seed_job,
    undo,
)
from tests.helpers import setup_owner


def overview(client: TestClient, period: str = "7d") -> dict[str, Any]:
    return ok(client.get("/api/v1/overview", params={"period": period}))


def metric(data: dict[str, Any], name: str) -> tuple[int, int | None]:
    m = data["metrics"][name]
    return m["current"], m["previous"]


def test_empty_overview(client: TestClient, owner_engine: Engine) -> None:
    setup_owner(client)
    data = overview(client)
    assert all(m["current"] == 0 for m in data["metrics"].values())
    assert data["pipeline"] == dict.fromkeys(
        [
            "saved",
            "preparing",
            "sent",
            "replied",
            "interview",
            "offer",
            "rejected",
            "withdrawn",
            "closed",
        ],
        0,
    )
    assert data["pending_actions"] == []
    assert data["sync"] == {
        "last_sync_at": None,
        "last_success_at": None,
        "sources_total": 0,
        "failing_sources": [],
    }
    assert client.get("/api/v1/overview", params={"period": "1y"}).status_code == 422


def test_overview_metrics(client: TestClient, owner_engine: Engine) -> None:
    user_id = uuid.UUID(str(setup_owner(client)["id"]))
    now = datetime.now(UTC)
    acme = seed_company(owner_engine, "Acme Fictional")
    bravo = seed_company(owner_engine, "Bravo Fictional")
    job1 = seed_job(owner_engine, acme, "Backend Engineer")  # seen now
    seed_job(owner_engine, acme, "Data Engineer", first_seen_at=now - timedelta(days=3))
    seed_job(owner_engine, bravo, "Old Role", first_seen_at=now - timedelta(days=10))
    dismissed = seed_job(owner_engine, bravo, "Dismissed Role")
    r = client.patch(
        f"/api/v1/jobs/{dismissed}/user-state", json={"state": "dismissed"}
    )
    assert r.status_code == 200, r.text

    # app1 @ Acme: two messages (email + LinkedIn) -> one application sent.
    app1 = log_sent(client, job_id=job1, sent_at=days_ago(1))["application"]["id"]
    log_sent(client, application_id=app1, channel="linkedin", sent_at=days_ago(0.5))
    add_event(client, app1, type="reply_auto")  # never a human reply
    add_event(
        client,
        app1,
        type="interview_scheduled",
        scheduled_at=(now + timedelta(days=3)).isoformat(),
    )
    # app2 @ Acme (spontaneous): same company -> companies contacted stays 1.
    app2 = log_sent(client, company_id=acme, sent_at=days_ago(2))["application"]["id"]
    add_event(client, app2, type="reply_human", occurred_at=days_ago(1))
    # app3 @ Bravo: sent in the previous period, follow-up now overdue.
    app3 = log_sent(client, company_id=bravo, sent_at=days_ago(10))["application"]
    # app4 @ Bravo: preparing -> pending action.
    app4 = create_app(client, company_id=bravo, status="preparing", title="Prep")
    # app5 @ Bravo: sent then undone -> not counted anywhere.
    job5 = seed_job(
        owner_engine, bravo, "Undone Role", first_seen_at=now - timedelta(days=40)
    )
    app5 = log_sent(client, job_id=job5, channel="web")
    undo(client, app5["application"]["id"], app5["event_id"])

    data = overview(client)
    assert metric(data, "applications_sent") == (2, 1)
    assert metric(data, "companies_contacted") == (1, 1)
    assert metric(data, "human_replies") == (1, 0)
    assert metric(data, "interviews") == (1, 0)
    assert metric(data, "new_opportunities") == (2, 1)
    assert data["pipeline"]["interview"] == 1
    assert data["pipeline"]["replied"] == 1
    assert data["pipeline"]["sent"] == 1
    assert data["pipeline"]["preparing"] == 1
    assert data["pipeline"]["saved"] == 1  # app5 after the undo
    actions = {(a["type"], a["application_id"]) for a in data["pending_actions"]}
    assert ("follow_up_overdue", app3["id"]) in actions
    assert ("preparing", app4["id"]) in actions
    assert len(actions) == 2
    assert data["period"]["previous_end"] == data["period"]["start"]

    everything = overview(client, "all")
    assert metric(everything, "applications_sent") == (3, None)
    assert metric(everything, "companies_contacted") == (2, None)
    assert everything["period"]["start"] is None
    month = overview(client, "30d")
    assert metric(month, "applications_sent") == (3, 0)
    assert metric(month, "new_opportunities") == (3, 1)  # job5: 40 days ago

    # Undoing the human reply moves the metric (event-derived, not status).
    reply = next(
        e
        for e in ok(client.get(f"/api/v1/applications/{app2}"))["events"]
        if e["type"] == "reply_human"
    )
    undo(client, app2, reply["id"])
    assert metric(overview(client), "human_replies") == (0, 0)

    # A manual drag to Replied counts as a human reply; an auto-ack does not.
    client.post(f"/api/v1/applications/{app3['id']}/status", json={"status": "replied"})
    assert metric(overview(client), "human_replies") == (1, 0)
    _ = user_id


def test_overview_sync_status(client: TestClient, owner_engine: Engine) -> None:
    user_id = uuid.UUID(str(setup_owner(client)["id"]))
    now = datetime.now(UTC)
    with owner_engine.begin() as conn:
        for name, health, attempt in (
            ("Okay Board", "ok", now - timedelta(hours=1)),
            ("Broken Board", "failing", now - timedelta(minutes=5)),
        ):
            source_id = uuid.uuid4()
            conn.execute(
                text(
                    "insert into source (id, source_type, board_token, name, health, "
                    "last_attempt_at, last_success_at, consecutive_failures, last_error) "
                    "values (:id, 'greenhouse', :t, :n, :h, :a, :s, :f, :e)"
                ),
                {
                    "id": source_id,
                    "t": name.lower().replace(" ", ""),
                    "n": name,
                    "h": health,
                    "a": attempt,
                    "s": attempt if health == "ok" else None,
                    "f": 3 if health == "failing" else 0,
                    "e": "HTTP 403" if health == "failing" else None,
                },
            )
            conn.execute(
                text(
                    "insert into source_subscription (id, user_id, source_id, status) "
                    "values (gen_random_uuid(), :u, :s, 'active')"
                ),
                {"u": user_id, "s": source_id},
            )
    sync = overview(client)["sync"]
    assert sync["sources_total"] == 2
    assert datetime.fromisoformat(sync["last_sync_at"]) > now - timedelta(minutes=6)
    assert datetime.fromisoformat(sync["last_success_at"]) < now - timedelta(minutes=59)
    assert [s["name"] for s in sync["failing_sources"]] == ["Broken Board"]
    assert sync["failing_sources"][0]["last_error"] == "HTTP 403"
