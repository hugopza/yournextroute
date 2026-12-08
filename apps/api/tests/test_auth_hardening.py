"""Auth hardening (T-108): setup token, owner CLI, password change, config
guards, registration limits, log redaction. All identities are fictional."""

import io
import logging
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.core.errors import RedactDatabaseErrorsFilter
from app.db.session import Database
from app.main import create_app
from app.modules.identity.deps import DbSession
from app.scripts import create_owner
from tests.helpers import (
    PASSWORD,
    SETUP_TOKEN,
    TestDatabase,
    browser,
    make_settings,
    register,
    setup_owner,
    unique_email,
)

COOKIE = "ynr_session"
NEW_PASSWORD = "a brand new fictional passphrase"


def _setup_body(token: str) -> dict[str, str]:
    return {"email": unique_email("owner"), "password": PASSWORD, "setup_token": token}


# ------------------------------------------------------------ setup token


def test_setup_rejects_missing_or_wrong_token(
    client: TestClient, owner_engine: Engine
) -> None:
    missing = client.post(
        "/api/v1/auth/setup", json={"email": unique_email(), "password": PASSWORD}
    )
    assert missing.status_code == 422
    wrong = client.post("/api/v1/auth/setup", json=_setup_body("not-the-token"))
    assert wrong.status_code == 403
    assert wrong.json()["detail"] == "Invalid setup token."
    assert COOKIE not in client.cookies
    with owner_engine.connect() as conn:
        assert conn.execute(text('select count(*) from "user"')).scalar_one() == 0
    assert client.get("/api/v1/auth/status").json()["setup_required"] is True

    ok = client.post("/api/v1/auth/setup", json=_setup_body(SETUP_TOKEN))
    assert ok.status_code == 201


def test_generated_setup_token_is_printed_at_startup_and_works(
    test_db: TestDatabase, owner_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(make_settings(test_db, setup_token=None))
    with browser(app) as client:  # runs the lifespan (startup announcement)
        printed = capsys.readouterr().err
        match = re.search(r"Setup token: (\S+)", printed)
        assert match is not None, printed
        token = match.group(1)
        assert len(token) >= 32
        assert (
            client.post("/api/v1/auth/setup", json=_setup_body("x")).status_code == 403
        )
        assert (
            client.post("/api/v1/auth/setup", json=_setup_body(token)).status_code
            == 201
        )
    # Once an account exists, nothing is announced any more.
    other = create_app(make_settings(test_db, setup_token=None))
    with browser(other):
        assert "Setup token" not in capsys.readouterr().err


def test_create_owner_cli(
    test_db: TestDatabase, owner_engine: Engine, app: FastAPI
) -> None:
    database = Database(test_db.app_url)
    email = unique_email("cli-owner")
    answers = iter([PASSWORD, PASSWORD])
    try:
        mismatch = iter([PASSWORD, "different fictional pw"])
        assert (
            create_owner.main(
                ["--email", unique_email()],
                database=database,
                prompt=lambda _p: next(mismatch),
            )
            == 2
        )
        code = create_owner.main(
            ["--email", email, "--timezone", "Europe/Madrid"],
            database=database,
            prompt=lambda _p: next(answers),
        )
        assert code == 0

        def no_prompt(_p: str) -> str:
            raise AssertionError("must not ask for a password")

        again = create_owner.main(
            ["--email", unique_email()], database=database, prompt=no_prompt
        )
        assert again == 1  # an account exists: nothing changes, no prompt
    finally:
        database.dispose()
    with owner_engine.connect() as conn:
        row = conn.execute(text('select email, role, timezone from "user"')).one()
    assert tuple(row) == (email, "owner", "Europe/Madrid")
    web = browser(app)
    assert web.get("/api/v1/auth/status").json()["setup_required"] is False
    login = web.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200


def test_create_owner_cli_password_stdin(
    test_db: TestDatabase, owner_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    database = Database(test_db.app_url)
    try:
        code = create_owner.main(
            ["--email", unique_email(), "--password-stdin"], database=database
        )
    finally:
        database.dispose()
    assert code == 2  # too short: validation error, nothing created
    with owner_engine.connect() as conn:
        assert conn.execute(text('select count(*) from "user"')).scalar_one() == 0


# -------------------------------------------------------- password change


def test_change_password_revokes_other_sessions(
    client: TestClient, app: FastAPI
) -> None:
    email = unique_email("owner")
    setup_owner(client, email)
    other = browser(app)
    assert (
        other.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
        ).status_code
        == 200
    )
    old_token = client.cookies.get(COOKIE)

    wrong = client.post(
        "/api/v1/auth/password",
        json={"current_password": "not my password", "new_password": NEW_PASSWORD},
    )
    assert wrong.status_code == 400
    assert other.get("/api/v1/me").status_code == 200  # nothing revoked

    too_short = client.post(
        "/api/v1/auth/password",
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert too_short.status_code == 422
    assert "short" not in too_short.text.replace("too_short", "")

    changed = client.post(
        "/api/v1/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert changed.status_code == 204
    new_token = client.cookies.get(COOKIE)
    assert new_token and new_token != old_token
    assert client.get("/api/v1/me").status_code == 200  # this browser stays in
    assert other.get("/api/v1/me").status_code == 401  # others are signed out
    stale = browser(app, cookies={COOKIE: old_token or ""})
    assert stale.get("/api/v1/me").status_code == 401

    fresh = browser(app)
    assert (
        fresh.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        fresh.post(
            "/api/v1/auth/login", json={"email": email, "password": NEW_PASSWORD}
        ).status_code
        == 200
    )


def test_change_password_requires_auth_and_is_rate_limited(
    client: TestClient, app: FastAPI
) -> None:
    body = {"current_password": "wrong password!", "new_password": NEW_PASSWORD}
    assert browser(app).post("/api/v1/auth/password", json=body).status_code == 401
    setup_owner(client)
    for _ in range(5):
        assert client.post("/api/v1/auth/password", json=body).status_code == 400
    blocked = client.post(
        "/api/v1/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


# ------------------------------------------------- login / register limits


def test_failed_logins_from_one_client_do_not_lock_out_another(
    client: TestClient, app: FastAPI
) -> None:
    email = unique_email("owner")
    setup_owner(client, email)
    attacker = browser(app, client=("203.0.113.7", 50000))
    for _ in range(5):
        attacker.post("/api/v1/auth/login", json={"email": email, "password": "nope"})
    blocked = attacker.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert blocked.status_code == 429
    owner = browser(app, client=("198.51.100.20", 50000))
    response = owner.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200


def test_registration_is_rate_limited_per_ip(
    test_db: TestDatabase, owner_engine: Engine
) -> None:
    app = create_app(make_settings(test_db, register_max_attempts=2))
    try:
        with browser(app) as client:
            setup_owner(client)
            register(browser(app))
            register(browser(app))
            third = browser(app).post(
                "/api/v1/auth/register",
                json={"email": unique_email(), "password": PASSWORD},
            )
            assert third.status_code == 429
            assert int(third.headers["retry-after"]) > 0
    finally:
        app.state.database.dispose()


# ----------------------------------------------------------- config guards


def test_insecure_cookie_and_open_registration_refused_outside_local() -> None:
    with pytest.raises(ValidationError, match="SESSION_COOKIE_SECURE"):
        Settings(app_env="production", session_cookie_secure=False)
    with pytest.raises(ValidationError, match="REGISTRATION_MODE"):
        Settings(app_env="production", registration_mode="open")
    prod = Settings(app_env="production")
    assert prod.cookie_secure is True
    assert prod.registration_mode == "closed"
    dev = Settings(app_env="development", session_cookie_secure=False)
    assert dev.cookie_secure is False


# --------------------------------------------------------- log redaction


def test_database_errors_are_redacted_in_responses_and_logs(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    # Built at runtime so the traceback's source lines cannot contain it.
    secret = "-".join(["fictional", "pii", "value"])

    def boom(db: DbSession) -> None:
        # The driver message quotes the value: invalid input syntax ... "<v>".
        db.execute(text("select cast(:v as int)"), {"v": secret})

    app.add_api_route("/api/test-db-error", boom, methods=["GET"])
    caplog.set_level(logging.ERROR)
    response = TestClient(app, raise_server_exceptions=False).get("/api/test-db-error")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert secret not in response.text
    assert "sqlstate=22P02" in caplog.text
    assert secret not in caplog.text


def test_log_filter_strips_database_messages() -> None:
    from sqlalchemy.exc import DBAPIError

    class FakeDiag:
        table_name = "user"
        constraint_name = "uq_user_email"

    class FakeDriverError(Exception):
        sqlstate = "23505"
        diag = FakeDiag()

    try:
        raise DBAPIError(
            "insert", None, FakeDriverError("Key (email)=(pii@example.test) exists")
        )
    except DBAPIError:
        import sys

        record = logging.LogRecord(
            "app.modules.sources.sync",
            logging.ERROR,
            __file__,
            1,
            "sync failed for %s",
            ("source-1",),
            sys.exc_info(),
        )
    assert RedactDatabaseErrorsFilter().filter(record)
    formatted = logging.Formatter().format(record)
    assert "pii@example.test" not in formatted
    assert "sync failed for source-1" in formatted
    assert "constraint=uq_user_email" in formatted
    assert "test_log_filter_strips_database_messages" in formatted  # stack kept
