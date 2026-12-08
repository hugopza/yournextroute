"""Shared test helpers. All identities are fictional (reserved .test domain)."""

import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings

PASSWORD = "correct horse battery staple"
SETUP_TOKEN = "fictional-setup-token-for-tests"
# What a browser on the API's own origin sends with every mutation (CSRF).
BROWSER_HEADERS = {"Origin": "http://testserver"}


@dataclass(frozen=True)
class TestDatabase:
    __test__ = False  # not a pytest test class

    owner_url: str
    app_url: str


def make_settings(test_db: TestDatabase, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "database_url": test_db.owner_url,
        "app_database_url": test_db.app_url,
        "registration_mode": "open",
        "cors_origins": ["http://localhost:5173"],
        "allowed_hosts": ["testserver", "localhost", "127.0.0.1"],
        "setup_token": SETUP_TOKEN,
    }
    values.update(overrides)
    return Settings.model_validate(values)


def browser(app: FastAPI, **kwargs: Any) -> TestClient:
    """A client that behaves like the SPA in a browser (sends ``Origin``)."""
    headers = {**BROWSER_HEADERS, **kwargs.pop("headers", {})}
    return TestClient(app, headers=headers, **kwargs)


def new_client(app: FastAPI) -> TestClient:
    return browser(app)


def unique_email(prefix: str = "user") -> str:
    # Fictional addresses on the reserved example.test domain.
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.test"


def setup_owner(client: TestClient, email: str | None = None) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/setup",
        json={
            "email": email or unique_email("owner"),
            "password": PASSWORD,
            "setup_token": SETUP_TOKEN,
        },
    )
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def register(client: TestClient, email: str | None = None) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email or unique_email(), "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body
