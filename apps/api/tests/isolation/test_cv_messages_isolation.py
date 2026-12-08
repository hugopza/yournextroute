"""Two-user isolation for stored_file, resume, resume_version,
resume_tailoring, resume_export and draft_message (API and RLS layers)."""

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
from tests.app_helpers import seed_company, seed_job
from tests.cv_helpers import (
    JOB_DESCRIPTION,
    import_and_confirm,
    set_job_description,
    user_client,
)

TABLES = (
    "stored_file",
    "resume",
    "resume_version",
    "resume_tailoring",
    "resume_export",
    "draft_message",
)


@dataclass
class World:
    a: TestClient
    b: TestClient
    a_id: uuid.UUID
    b_id: uuid.UUID
    resume_id: str
    version_id: str
    upload_file_id: str
    tailoring_id: str
    patch_id: str
    export_file_id: str
    message_id: str
    company_id: str
    job_id: str


@pytest.fixture
def world(app: FastAPI, owner_engine: Engine) -> Iterator[World]:
    a, b = user_client(app), user_client(app)
    imported = import_and_confirm(a)
    version = imported["version"]
    company = seed_company(owner_engine, "Shared Fictional Co")
    job = seed_job(owner_engine, company, "Shared Python Developer")
    set_job_description(owner_engine, job, JOB_DESCRIPTION)
    tailoring = a.post(
        "/api/v1/tailorings", json={"base_version_id": version["id"], "job_id": job}
    ).json()
    export = a.post(
        f"/api/v1/resume-versions/{version['id']}/exports", json={"format": "pdf"}
    ).json()
    message = a.post(
        "/api/v1/messages/generate",
        json={
            "channel": "email",
            "company_id": company,
            "attached_cv_version_id": version["id"],
        },
    ).json()
    yield World(
        a=a,
        b=b,
        a_id=uuid.UUID(a.get("/api/v1/me").json()["id"]),
        b_id=uuid.UUID(b.get("/api/v1/me").json()["id"]),
        resume_id=imported["resume"]["id"],
        version_id=version["id"],
        upload_file_id=version["source_file_id"],
        tailoring_id=tailoring["id"],
        patch_id=tailoring["patches"][0]["id"],
        export_file_id=export["file"]["id"],
        message_id=message["id"],
        company_id=company,
        job_id=job,
    )


def test_b_cannot_read_or_change_a_resumes(world: World) -> None:
    b = world.b
    assert b.get("/api/v1/resumes").json() == []
    assert b.get(f"/api/v1/resumes/{world.resume_id}").status_code == 404
    assert (
        b.patch(f"/api/v1/resumes/{world.resume_id}", json={"name": "x"}).status_code
        == 404
    )
    v = f"/api/v1/resume-versions/{world.version_id}"
    assert b.get(v).status_code == 404
    assert b.post(f"{v}/edit", json={"content": {}}).status_code == 404
    assert b.post(f"{v}/restore").status_code == 404
    assert b.get(f"{v}/diff").status_code == 404
    assert b.post(f"{v}/exports", json={"format": "pdf"}).status_code == 404
    assert b.get(f"{v}/exports").status_code == 404
    for file_id in (world.upload_file_id, world.export_file_id):
        assert b.get(f"/api/v1/files/{file_id}").status_code == 404
        assert world.a.get(f"/api/v1/files/{file_id}").status_code == 200


def test_b_cannot_touch_a_tailorings(world: World) -> None:
    b = world.b
    t = f"/api/v1/tailorings/{world.tailoring_id}"
    assert b.get("/api/v1/tailorings").json() == []
    assert b.get(t).status_code == 404
    assert (
        b.post(
            f"{t}/patches/{world.patch_id}/decision", json={"decision": "accepted"}
        ).status_code
        == 404
    )
    assert (
        b.post(
            f"{t}/patches",
            json={"op": "hide", "section": "skills", "target_id": "s_x0000000"},
        ).status_code
        == 404
    )
    assert b.post(f"{t}/materialise").status_code == 404
    assert b.post(f"{t}/discard").status_code == 404
    # B cannot tailor, attach or send A's version.
    r = b.post(
        "/api/v1/tailorings",
        json={"base_version_id": world.version_id, "job_id": world.job_id},
    )
    assert r.status_code == 404


def test_b_cannot_touch_a_messages_or_use_a_cv(world: World) -> None:
    b = world.b
    m = f"/api/v1/messages/{world.message_id}"
    assert b.get("/api/v1/messages").json()["items"] == []
    assert b.get(m).status_code == 404
    assert b.patch(m, json={"body": "hijack"}).status_code == 404
    assert b.delete(m).status_code == 404
    assert b.post(f"{m}/mark-used").status_code == 404
    r = b.post(
        "/api/v1/messages/generate",
        json={
            "channel": "email",
            "company_id": world.company_id,
            "attached_cv_version_id": world.version_id,
        },
    )
    assert r.status_code == 404
    r = b.post(
        "/api/v1/applications/log-sent",
        json={
            "company_id": world.company_id,
            "channel": "email",
            "resume_version_id": world.version_id,
        },
    )
    assert r.status_code == 404
    assert world.a.get(m).json()["status"] == "draft"
    v = world.a.get(f"/api/v1/resume-versions/{world.version_id}").json()
    assert v["locked_at"] is None


def test_rls_hides_rows(world: World, database: Database) -> None:
    with database.session(user_id=world.b_id) as db:
        for t in TABLES:
            assert db.execute(text(f"select count(*) from {t}")).scalar_one() == 0, t
    with database.session(user_id=world.a_id) as db:
        counts = {
            t: db.execute(text(f"select count(*) from {t}")).scalar_one()
            for t in TABLES
        }
    assert counts == {
        "stored_file": 2,
        "resume": 1,
        "resume_version": 1,
        "resume_tailoring": 1,
        "resume_export": 1,
        "draft_message": 1,
    }
    with database.session() as db:  # no user context: fail-closed
        for t in TABLES:
            assert db.execute(text(f"select count(*) from {t}")).scalar_one() == 0


def test_rls_blocks_cross_user_writes(world: World, database: Database) -> None:
    with database.session(user_id=world.b_id) as db:
        touched = db.execute(
            text("update draft_message set body = 'x' where id = :id returning id"),
            {"id": world.message_id},
        ).all()
        assert touched == []
        touched = db.execute(
            text("update resume set name = 'x' where id = :id returning id"),
            {"id": world.resume_id},
        ).all()
        assert touched == []
        db.rollback()
    with database.session(user_id=world.b_id) as db:
        with pytest.raises(DBAPIError):  # WITH CHECK: cannot write rows as A
            db.execute(
                text(
                    "insert into resume (id, user_id, name) "
                    "values (gen_random_uuid(), :u, 'x')"
                ),
                {"u": world.a_id},
            )
    with database.session(user_id=world.b_id) as db:
        with pytest.raises(DBAPIError):  # composite FK: B's message -> A's CV
            db.execute(
                text(
                    "insert into draft_message (id, user_id, channel, body, "
                    "attached_cv_version_id) values (gen_random_uuid(), :u, 'email', "
                    "'x', :v)"
                ),
                {"u": world.b_id, "v": world.version_id},
            )
    with database.session(user_id=world.b_id) as db:
        with pytest.raises(DBAPIError):  # composite FK: B's resume row -> A's file
            db.execute(
                text(
                    "insert into resume (id, user_id, name) values "
                    "('00000000-0000-7000-8000-0000000000aa', :u, 'b')"
                ),
                {"u": world.b_id},
            )
            db.execute(
                text(
                    "insert into resume_version (id, user_id, resume_id, version_no, "
                    "kind, content, content_hash, source_file_id) values "
                    "(gen_random_uuid(), :u, '00000000-0000-7000-8000-0000000000aa', "
                    "1, 'manual', '{}'::jsonb, 'h', :f)"
                ),
                {"u": world.b_id, "f": world.upload_file_id},
            )
