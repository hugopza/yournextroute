"""Deterministic message drafts: channel constraints, placeholders, the
attached-CV rule, editing and mark-used."""

import re
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.messages import templates
from tests.app_helpers import seed_company, seed_contact, seed_job
from tests.cv_helpers import (
    JOB_DESCRIPTION,
    import_and_confirm,
    set_job_description,
    user_client,
)

ATTACH = re.compile(r"attach", re.I)


def _gen(client: TestClient, **body: Any) -> dict[str, Any]:
    r = client.post("/api/v1/messages/generate", json=body)
    assert r.status_code == 201, r.text
    result: dict[str, Any] = r.json()
    return result


def _world(app: FastAPI, owner_engine: Engine) -> dict[str, Any]:
    client = user_client(app)
    cv = import_and_confirm(client, apply_to_profile=True)["version"]
    company = seed_company(owner_engine, "Fictional Rocket Co")
    job = seed_job(owner_engine, company, "Backend Developer")
    set_job_description(owner_engine, job, JOB_DESCRIPTION)
    contact = seed_contact(client, company, "Jamie Placeholder")
    return {
        "client": client,
        "cv": cv,
        "company": company,
        "job": job,
        "contact": contact,
    }


def test_email_for_job_respects_length_and_uses_only_facts(
    app: FastAPI, owner_engine: Engine
) -> None:
    w = _world(app, owner_engine)
    m = _gen(w["client"], channel="email", job_id=w["job"], contact_id=w["contact"])
    body = m["body"]
    n = templates.words(body)
    assert 80 <= n <= 130, (n, body)
    assert body.startswith("Hi Jamie,")
    assert "Backend Developer position at Fictional Rocket Co" in body
    assert "Fictional Labs" in body  # confirmed current role
    assert m["subject"] == "Backend Developer application – Alex Example"
    assert not ATTACH.search(body)  # no CV attached -> never mentioned
    assert "[specific thing you liked about Fictional Rocket Co]" in m["placeholders"]
    assert "verified company detail" in m["missing_info"]
    checks = {c["rule"]: c["ok"] for c in m["checks"]}
    assert checks["email_body_words"] and checks["attached_cv"]
    assert checks["placeholders_resolved"] is False
    assert m["template_version"] == templates.TEMPLATE_VERSION
    assert m["prompt_version"] is None and m["origin"] == "template"


def test_attached_sentence_only_when_cv_attached(
    app: FastAPI, owner_engine: Engine
) -> None:
    w = _world(app, owner_engine)
    with_cv = _gen(
        w["client"],
        channel="email",
        company_id=w["company"],
        attached_cv_version_id=w["cv"]["id"],
        verified_detail="its open-source route planning library",
    )
    assert "I've attached my CV." in with_cv["body"]
    assert "its open-source route planning library" in with_cv["body"]
    assert with_cv["placeholders"] == []
    without = _gen(w["client"], channel="email", company_id=w["company"])
    assert not ATTACH.search(without["body"])
    assert without["body"].startswith("Hello,")  # unknown recipient: generic
    for channel in ("linkedin_message", "cover_letter", "follow_up"):
        m = _gen(w["client"], channel=channel, company_id=w["company"])
        assert not ATTACH.search(m["body"]), channel
        m = _gen(
            w["client"],
            channel=channel,
            company_id=w["company"],
            attached_cv_version_id=w["cv"]["id"],
        )
        assert ATTACH.search(m["body"]), channel


def test_linkedin_invite_limits(app: FastAPI, owner_engine: Engine) -> None:
    w = _world(app, owner_engine)
    m = _gen(
        w["client"], channel="linkedin_invite", job_id=w["job"], contact_id=w["contact"]
    )
    assert len(m["body"]) <= 200 and m["max_chars"] == 200
    assert m["body"].startswith("Hi Jamie,")
    assert "http" not in m["body"] and m["subject"] is None
    short = _gen(w["client"], channel="linkedin_invite", job_id=w["job"], max_chars=90)
    assert len(short["body"]) <= 90
    roomy = _gen(w["client"], channel="linkedin_invite", job_id=w["job"], max_chars=300)
    assert len(roomy["body"]) <= 300
    r = w["client"].post(
        "/api/v1/messages/generate",
        json={"channel": "linkedin_invite", "job_id": w["job"], "max_chars": 301},
    )
    assert r.status_code == 422
    r = w["client"].post(
        "/api/v1/messages/generate",
        json={
            "channel": "linkedin_invite",
            "job_id": w["job"],
            "attached_cv_version_id": w["cv"]["id"],
        },
    )
    assert r.status_code == 422
    # Editing beyond the limit is refused.
    r = w["client"].patch(f"/api/v1/messages/{m['id']}", json={"body": "x" * 201})
    assert r.status_code == 422


def test_invite_limit_from_tone_prefs(app: FastAPI, owner_engine: Engine) -> None:
    w = _world(app, owner_engine)
    me = w["client"].get("/api/v1/me").json()["id"]
    w["client"].get("/api/v1/settings")  # creates the settings row
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "update user_settings set tone_prefs = "
                "'{\"linkedin_invite_max_chars\": 300}'::jsonb where user_id = :u"
            ),
            {"u": me},
        )
    m = _gen(w["client"], channel="linkedin_invite", company_id=w["company"])
    assert m["max_chars"] == 300


def test_follow_up_and_cover_letter(app: FastAPI, owner_engine: Engine) -> None:
    w = _world(app, owner_engine)
    sent = (
        w["client"]
        .post(
            "/api/v1/applications/log-sent",
            json={
                "job_id": w["job"],
                "channel": "email",
                "sent_at": "2026-11-20T10:00:00+00:00",
            },
        )
        .json()
    )
    app_id = sent["application"]["id"]
    m = _gen(w["client"], channel="follow_up", application_id=app_id)
    assert "sent on 20 November 2026" in m["body"]
    assert "Backend Developer position at Fictional Rocket Co" in m["body"]
    assert "ignored" not in m["body"].lower()
    assert m["subject"].startswith("Following up")
    letter = _gen(w["client"], channel="cover_letter", application_id=app_id)
    assert letter["body"].startswith("Dear Hiring Manager,")
    assert (
        "- Built REST APIs with FastAPI and PostgreSQL for 3 internal teams."
        in (letter["body"])
    )
    n = templates.words(letter["body"])
    assert n <= 250


def test_missing_profile_facts_become_placeholders(
    app: FastAPI, owner_engine: Engine
) -> None:
    client = user_client(app, display_name=None)
    company = seed_company(owner_engine, "Fictional Data Co")
    m = _gen(client, channel="email", company_id=company)
    assert "[Your name]" in m["placeholders"]
    assert "[a short description of your current role]" in m["placeholders"]
    assert any("shorter than 80 words" in w for w in m["warnings"])
    assert m["subject"] == "Introduction – [Your name]"


def test_edit_rules_and_mark_used_freezes_and_locks(
    app: FastAPI, owner_engine: Engine
) -> None:
    w = _world(app, owner_engine)
    client = w["client"]
    m = _gen(client, channel="email", company_id=w["company"])
    url = f"/api/v1/messages/{m['id']}"
    r = client.patch(url, json={"body": m["body"] + "\n\nI've attached my CV."})
    assert r.status_code == 422  # no CV attached
    r = client.patch(
        url,
        json={
            "body": m["body"].replace(
                "[specific thing you liked about Fictional Rocket Co]", "its blog"
            )
            + "\n\nI've attached my CV.",
            "attached_cv_version_id": w["cv"]["id"],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["placeholders"] == []
    assert client.patch(url, json={"subject": None}).status_code == 200
    r = client.post(f"{url}/mark-used")
    assert r.status_code == 200
    assert r.json()["status"] == "used" and r.json()["used_at"]
    cv = client.get(f"/api/v1/resume-versions/{w['cv']['id']}").json()
    assert cv["locked_at"] is not None
    assert client.patch(url, json={"body": "changed"}).status_code == 409
    assert client.delete(url).status_code == 409
    assert client.post(f"{url}/mark-used").status_code == 409
    # Drafts can be listed, filtered and deleted.
    other = _gen(client, channel="linkedin_message", company_id=w["company"])
    listed = client.get("/api/v1/messages", params={"status": "draft"}).json()
    assert [i["id"] for i in listed["items"]] == [other["id"]]
    assert client.delete(f"/api/v1/messages/{other['id']}").status_code == 204
    assert client.get(f"/api/v1/messages/{other['id']}").status_code == 404


def test_manual_message_and_subject_rules(app: FastAPI, owner_engine: Engine) -> None:
    w = _world(app, owner_engine)
    client = w["client"]
    r = client.post(
        "/api/v1/messages",
        json={"channel": "linkedin_message", "subject": "Hi", "body": "Hello there."},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/v1/messages",
        json={
            "channel": "email",
            "subject": "Hello",
            "body": "Hello, short note.",
            "company_id": w["company"],
        },
    )
    assert r.status_code == 201
    assert r.json()["origin"] == "manual"
    assert client.get("/api/v1/ai/status").json()["provider"] == "none"
