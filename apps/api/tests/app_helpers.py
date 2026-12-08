"""Helpers for application tests: fictional catalog rows inserted directly
(owner connection) and small API wrappers."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine


def seed_company(
    owner_engine: Engine, name: str, *, owner_user_id: uuid.UUID | None = None
) -> str:
    company_id = uuid.uuid4()
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "insert into company (id, owner_user_id, name, name_norm) "
                "values (:id, :o, :n, :nn)"
            ),
            {"id": company_id, "o": owner_user_id, "n": name, "nn": name.lower()},
        )
    return str(company_id)


def seed_job(
    owner_engine: Engine,
    company_id: str | None,
    title: str,
    *,
    first_seen_at: datetime | None = None,
    owner_user_id: uuid.UUID | None = None,
) -> str:
    job_id = uuid.uuid4()
    seen = first_seen_at or datetime.now(UTC)
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "insert into job (id, owner_user_id, company_id, title, canonical_url, "
                "canonical_url_hash, first_seen_at, last_seen_at, content_hash) "
                "values (:id, :o, :c, :t, :u, :h, :s, :s, 'c')"
            ),
            {
                "id": job_id,
                "o": owner_user_id,
                "c": company_id,
                "t": title,
                "u": f"https://jobs.example.test/{job_id}",
                "h": job_id.hex,
                "s": seen,
            },
        )
    return str(job_id)


def seed_contact(client: TestClient, company_id: str, name: str) -> str:
    response = client.post(
        "/api/v1/contacts",
        json={"company_id": company_id, "kind": "person", "name": name},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def ok(response: Any, status: int = 200) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


def create_app(client: TestClient, **body: Any) -> dict[str, Any]:
    app: dict[str, Any] = ok(client.post("/api/v1/applications", json=body), 201)[
        "application"
    ]
    return app


def log_sent(client: TestClient, **body: Any) -> dict[str, Any]:
    body.setdefault("channel", "email")
    response = client.post("/api/v1/applications/log-sent", json=body)
    assert response.status_code in (200, 201), response.text
    result: dict[str, Any] = response.json()
    return result


def set_status(
    client: TestClient, app_id: str, status: str, **extra: Any
) -> dict[str, Any]:
    return ok(
        client.post(
            f"/api/v1/applications/{app_id}/status", json={"status": status, **extra}
        )
    )


def add_event(client: TestClient, app_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/v1/applications/{app_id}/events", json=body)
    assert response.status_code in (200, 201), response.text
    result: dict[str, Any] = response.json()
    return result


def undo(client: TestClient, app_id: str, event_id: str) -> dict[str, Any]:
    return ok(client.post(f"/api/v1/applications/{app_id}/events/{event_id}/undo"))


def days_ago(n: float) -> str:
    return (datetime.now(UTC) - timedelta(days=n)).isoformat()
