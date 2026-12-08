from datetime import timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.security.tokens import hash_token
from app.main import create_app
from tests.helpers import (
    PASSWORD,
    SETUP_TOKEN,
    TestDatabase,
    browser,
    make_settings,
    setup_owner,
    unique_email,
)

COOKIE = "ynr_session"


def _set_cookie_header(response: object) -> str:
    headers = getattr(response, "headers")
    value: str = headers.get("set-cookie", "")
    return value


def test_status_reports_setup_required_then_done(client: TestClient) -> None:
    assert client.get("/api/v1/auth/status").json() == {
        "setup_required": True,
        "registration_open": True,
    }
    setup_owner(client)
    assert client.get("/api/v1/auth/status").json()["setup_required"] is False


def test_setup_creates_owner_and_signs_in(
    client: TestClient, owner_engine: Engine
) -> None:
    email = unique_email("owner")
    response = client.post(
        "/api/v1/auth/setup",
        json={
            "email": email.upper(),
            "password": PASSWORD,
            "display_name": "Fictional Owner",
            "setup_token": SETUP_TOKEN,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == email  # normalised to lower case
    assert body["role"] == "owner"
    assert "password" not in response.text and "password_hash" not in body

    cookie = _set_cookie_header(response)
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie or "SameSite=Lax" in cookie
    assert f"Max-Age={30 * 24 * 3600}" in cookie
    assert "Secure" not in cookie  # test env = plain-HTTP localhost

    me = client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["id"] == body["id"]

    with owner_engine.connect() as conn:
        pw_hash = conn.execute(text('select password_hash from "user"')).scalar_one()
        token_hash = conn.execute(text("select token_hash from session")).scalar_one()
    assert pw_hash.startswith("$argon2id$")
    token = client.cookies.get(COOKIE)
    assert token is not None
    assert token_hash == hash_token(token) and token_hash != token


def test_setup_only_once(client: TestClient, app: FastAPI) -> None:
    setup_owner(client)
    other = browser(app)
    response = other.post(
        "/api/v1/auth/setup",
        json={
            "email": unique_email(),
            "password": PASSWORD,
            "setup_token": SETUP_TOKEN,
        },
    )
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert COOKIE not in other.cookies


def test_registration_closed_by_default(
    test_db: TestDatabase, owner_engine: Engine
) -> None:
    settings = make_settings(test_db)
    settings_closed = settings.model_copy(update={"registration_mode": "closed"})
    assert Settings.model_fields["registration_mode"].default == "closed"
    app = create_app(settings_closed)
    try:
        with browser(app) as client:
            setup_owner(client)
            response = browser(app).post(
                "/api/v1/auth/register",
                json={"email": unique_email(), "password": PASSWORD},
            )
            assert response.status_code == 403
            assert (
                client.get("/api/v1/auth/status").json()["registration_open"] is False
            )
    finally:
        app.state.database.dispose()


def test_register_requires_setup_first(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register", json={"email": unique_email(), "password": PASSWORD}
    )
    assert response.status_code == 409


def test_login_logout_flow(
    client: TestClient, app: FastAPI, owner_engine: Engine
) -> None:
    email = unique_email("owner")
    setup_owner(client, email)

    web = browser(app)
    assert web.get("/api/v1/me").status_code == 401

    bad = web.post(
        "/api/v1/auth/login", json={"email": email, "password": "wrong-password"}
    )
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Invalid email or password."

    unknown = web.post(
        "/api/v1/auth/login",
        json={"email": unique_email("nobody"), "password": PASSWORD},
    )
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == bad.json()["detail"]  # no account enumeration

    ok = web.post(
        "/api/v1/auth/login", json={"email": email.upper(), "password": PASSWORD}
    )
    assert ok.status_code == 200
    assert web.get("/api/v1/me").json()["email"] == email

    token = web.cookies.get(COOKIE)
    assert token is not None
    out = web.post("/api/v1/auth/logout")
    assert out.status_code == 204
    assert f'{COOKIE}=""' in _set_cookie_header(
        out
    ) or "Max-Age=0" in _set_cookie_header(out)

    # Server-side revocation: replaying the old token fails.
    replay = browser(app, cookies={COOKIE: token})
    assert replay.get("/api/v1/me").status_code == 401
    with owner_engine.connect() as conn:
        remaining = conn.execute(
            text("select count(*) from session where token_hash = :h"),
            {"h": hash_token(token)},
        ).scalar_one()
    assert remaining == 0

    # Logout without a session is harmless.
    assert browser(app).post("/api/v1/auth/logout").status_code == 204


def test_garbage_cookie_is_rejected(app: FastAPI) -> None:
    assert browser(app, cookies={COOKIE: "x" * 40}).get("/api/v1/me").status_code == 401
    assert (
        browser(app, cookies={COOKIE: "x" * 5000}).get("/api/v1/me").status_code == 401
    )


def test_session_expiry(client: TestClient, owner_engine: Engine) -> None:
    setup_owner(client)
    assert client.get("/api/v1/me").status_code == 200
    with owner_engine.begin() as conn:
        conn.execute(
            text("update session set expires_at = now() - interval '1 second'")
        )
    assert client.get("/api/v1/me").status_code == 401


def test_sliding_expiry_extends_session(
    client: TestClient, owner_engine: Engine
) -> None:
    setup_owner(client)
    stale = utcnow() - timedelta(days=10)
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "update session set last_seen_at = :t, expires_at = :t + interval '30 days'"
            ),
            {"t": stale},
        )
    response = client.get("/api/v1/me")
    assert response.status_code == 200
    assert "Max-Age=" in _set_cookie_header(response)  # cookie re-issued
    with owner_engine.connect() as conn:
        expires_at = conn.execute(text("select expires_at from session")).scalar_one()
    assert expires_at > utcnow() + timedelta(days=29)

    # A fresh session is not rewritten on every request.
    assert "set-cookie" not in client.get("/api/v1/me").headers


def test_disabled_user_cannot_log_in_or_use_session(
    client: TestClient, app: FastAPI, owner_engine: Engine
) -> None:
    email = unique_email("owner")
    setup_owner(client, email)
    with owner_engine.begin() as conn:
        conn.execute(text("update \"user\" set status = 'disabled'"))
    assert client.get("/api/v1/me").status_code == 401
    response = browser(app).post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 401


def test_login_rate_limited(client: TestClient, app: FastAPI) -> None:
    email = unique_email("owner")
    setup_owner(client, email)
    web = browser(app)
    for _ in range(5):
        r = web.post(
            "/api/v1/auth/login", json={"email": email, "password": "wrong-password"}
        )
        assert r.status_code == 401
    blocked = web.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert COOKIE not in web.cookies


def test_validation_errors_do_not_echo_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/setup", json={"email": "not-an-email", "password": "short-pw1"}
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "short-pw1" not in response.text
    fields = {tuple(e["loc"]) for e in response.json()["errors"]}
    assert ("body", "email") in fields and ("body", "password") in fields


def test_csrf_origin_check(client: TestClient, app: FastAPI) -> None:
    email = unique_email("owner")
    setup_owner(client, email)
    creds = {"email": email, "password": PASSWORD}

    evil = TestClient(app).post(
        "/api/v1/auth/login", json=creds, headers={"Origin": "https://evil.example"}
    )
    assert evil.status_code == 403

    cross = TestClient(app).post(
        "/api/v1/auth/login", json=creds, headers={"Sec-Fetch-Site": "cross-site"}
    )
    assert cross.status_code == 403

    # Mutations from the signed-in browser are also protected.
    patched = client.patch(
        "/api/v1/settings",
        json={"theme": "dark"},
        headers={"Origin": "https://evil.example"},
    )
    assert patched.status_code == 403
    assert client.get("/api/v1/settings").json()["theme"] == "system"

    trusted = TestClient(app).post(
        "/api/v1/auth/login",
        json=creds,
        headers={"Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-site"},
    )
    assert trusted.status_code == 200
    same_origin = TestClient(app).post(
        "/api/v1/auth/login", json=creds, headers={"Origin": "http://testserver"}
    )
    assert same_origin.status_code == 200
    # Non-browser client without a session cookie: no headers needed.
    assert TestClient(app).post("/api/v1/auth/login", json=creds).status_code == 200


def test_csrf_cookie_authenticated_mutation_needs_origin_or_fetch_site(
    client: TestClient, app: FastAPI
) -> None:
    setup_owner(client)
    token = client.cookies.get(COOKIE)
    assert token is not None
    bare = TestClient(app, cookies={COOKIE: token})
    assert bare.get("/api/v1/settings").status_code == 200  # reads are fine
    rejected = bare.patch("/api/v1/settings", json={"theme": "dark"})
    assert rejected.status_code == 403
    assert bare.post("/api/v1/auth/logout").status_code == 403
    assert bare.get("/api/v1/me").status_code == 200  # session not revoked

    same_site_only = bare.patch(
        "/api/v1/settings",
        json={"theme": "dark"},
        headers={"Sec-Fetch-Site": "same-site"},
    )
    assert same_site_only.status_code == 403
    same_origin = bare.patch(
        "/api/v1/settings",
        json={"theme": "dark"},
        headers={"Sec-Fetch-Site": "same-origin"},
    )
    assert same_origin.status_code == 200


def test_csrf_vite_proxy_and_dns_rebinding(client: TestClient, app: FastAPI) -> None:
    setup_owner(client)
    token = client.cookies.get(COOKIE)
    assert token is not None
    # Vite dev proxy (no changeOrigin): Host and Origin are the dev server's.
    vite = TestClient(app, base_url="http://localhost:5173", cookies={COOKIE: token})
    response = vite.patch(
        "/api/v1/settings",
        json={"theme": "dark"},
        headers={"Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-origin"},
    )
    assert response.status_code == 200
    # A rebinding host name matches its own Origin but is not an allowed host.
    rebinding = TestClient(app, base_url="http://attacker.example:8000")
    response = rebinding.post(
        "/api/v1/auth/logout", headers={"Origin": "http://attacker.example:8000"}
    )
    assert response.status_code == 403


def test_settings_defaults_and_update(client: TestClient) -> None:
    setup_owner(client)
    settings = client.get("/api/v1/settings").json()
    assert settings["theme"] == "system"
    assert settings["followup_days"] == 7
    assert settings["sync_interval_hours"] == 6
    assert settings["ai_enabled"] is False
    assert settings["ai_monthly_budget_microusd"] == 0

    updated = client.patch(
        "/api/v1/settings", json={"theme": "dark", "followup_days": 10}
    )
    assert updated.status_code == 200
    assert updated.json()["theme"] == "dark" and updated.json()["followup_days"] == 10
    assert updated.json()["sync_interval_hours"] == 6

    assert (
        client.patch("/api/v1/settings", json={"followup_days": 0}).status_code == 422
    )
    assert client.patch("/api/v1/settings", json={"unknown": 1}).status_code == 422


def test_private_endpoints_require_auth(app: FastAPI) -> None:
    anon = browser(app)
    empty_profile: dict[str, object] = {"facts": {}, "preferences": {}}
    for method, path, body in [
        ("GET", "/api/v1/me", None),
        ("GET", "/api/v1/settings", None),
        ("PATCH", "/api/v1/settings", {}),
        ("GET", "/api/v1/profile", None),
        ("PUT", "/api/v1/profile", empty_profile),
        ("GET", "/api/v1/profile/versions", None),
    ]:
        response = anon.request(method, path, json=body)
        assert response.status_code == 401, (method, path)
        assert response.headers["content-type"].startswith("application/problem+json")
