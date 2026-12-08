"""Résumé versions: immutability, lock on sent, edits, restore, diff, export."""

import io
import uuid
from typing import Any

import pdfplumber
import pytest
from docx import Document
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db.session import Database
from tests.app_helpers import seed_company, seed_job
from tests.cv_fixtures import NAME
from tests.cv_helpers import (
    JOB_DESCRIPTION,
    import_and_confirm,
    set_job_description,
    user_client,
)


def _me(client: Any) -> uuid.UUID:
    return uuid.UUID(client.get("/api/v1/me").json()["id"])


def _edit(client: Any, version: dict[str, Any], **changes: Any) -> Any:
    content = dict(version["content"])
    content.update(changes)
    return client.post(
        f"/api/v1/resume-versions/{version['id']}/edit", json={"content": content}
    )


def test_create_edit_restore_and_diff(app: FastAPI) -> None:
    client = user_client(app)
    created = client.post(
        "/api/v1/resumes",
        json={
            "name": "Manual CV",
            "content": {
                "basics": {"name": "Alex Example", "label": "Developer"},
                "skills": [{"name": "Python"}, {"name": "Docker"}],
            },
        },
    )
    assert created.status_code == 201, created.text
    resume = created.json()
    v1_id = resume["versions"][0]["id"]
    v1 = client.get(f"/api/v1/resume-versions/{v1_id}").json()
    assert v1["kind"] == "manual"
    assert all(s["id"].startswith("s_") for s in v1["content"]["skills"])

    r = _edit(client, v1, basics={"name": "Alex Example", "label": "Backend Developer"})
    assert r.status_code == 201
    v2 = r.json()
    assert (v2["version_no"], v2["parent_version_id"]) == (2, v1_id)
    # Same content: no new version.
    assert _edit(client, v2).json()["id"] == v2["id"]
    # The edited version never changes.
    assert client.get(f"/api/v1/resume-versions/{v1_id}").json() == v1

    diff = client.get(f"/api/v1/resume-versions/{v2['id']}/diff").json()
    assert diff["basics"] == [
        {
            "field": "label",
            "before": "Developer",
            "after": "Backend Developer",
            "tokens": [
                {"t": "ins", "text": "Backend"},
                {"t": "equal", "text": "Developer"},
            ],
        }
    ]

    restored = client.post(f"/api/v1/resume-versions/{v1_id}/restore").json()
    assert restored["version_no"] == 3
    assert restored["content"] == v1["content"]
    assert restored["change_notes"]["restored_from"] == v1_id
    detail = client.get(f"/api/v1/resumes/{resume['id']}").json()
    assert [v["version_no"] for v in detail["versions"]] == [3, 2, 1]
    assert detail["latest_version"]["id"] == restored["id"]


def test_versions_are_immutable_in_the_database(
    app: FastAPI, database: Database
) -> None:
    client = user_client(app)
    version = import_and_confirm(client)["version"]
    with database.session(user_id=_me(client)) as db:
        with pytest.raises(DBAPIError) as excinfo:
            db.execute(
                text("update resume_version set content = '{}'::jsonb where id = :id"),
                {"id": version["id"]},
            )
        assert "permission denied" in str(excinfo.value.orig)
    with database.session(user_id=_me(client)) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text("delete from resume_version where id = :id"), {"id": version["id"]}
            )
    with database.session(user_id=_me(client)) as db:
        with pytest.raises(DBAPIError):
            db.execute(
                text("update stored_file set size_bytes = 0 where id = :id"),
                {"id": version["source_file_id"]},
            )


def test_log_sent_locks_the_version_and_edits_fork(
    app: FastAPI, owner_engine: Engine, database: Database
) -> None:
    client = user_client(app)
    version = import_and_confirm(client)["version"]
    company = seed_company(owner_engine, "Fictional Rocket Co")
    job = seed_job(owner_engine, company, "Backend Developer")
    r = client.post(
        "/api/v1/applications/log-sent",
        json={"job_id": job, "channel": "email", "resume_version_id": version["id"]},
    )
    assert r.status_code in (200, 201), r.text
    app_detail = r.json()["application"]
    assert app_detail["resume_version_id"] == version["id"]
    assert app_detail["cv_label"] == "Base CV v1"
    sent = next(e for e in app_detail["events"] if e["type"] == "sent")
    assert sent["resume_version_id"] == version["id"]
    locked = client.get(f"/api/v1/resume-versions/{version['id']}").json()
    assert locked["locked_at"] is not None

    # Locked: even the narrow locked_at grant cannot change it any more.
    with database.session(user_id=_me(client)) as db:
        with pytest.raises(DBAPIError) as excinfo:
            db.execute(
                text("update resume_version set locked_at = now() where id = :id"),
                {"id": version["id"]},
            )
        assert "locked" in str(excinfo.value.orig)

    # Editing a sent version creates a new, unlocked version.
    r = _edit(client, locked, basics={**locked["content"]["basics"], "label": "Dev"})
    assert r.status_code == 201
    fork = r.json()
    assert fork["id"] != version["id"] and fork["locked_at"] is None
    assert client.get(f"/api/v1/resume-versions/{version['id']}").json() == locked


def test_status_change_to_sent_locks_linked_version(
    app: FastAPI, owner_engine: Engine
) -> None:
    client = user_client(app)
    version = import_and_confirm(client)["version"]
    company = seed_company(owner_engine, "Fictional Data Co")
    created = client.post(
        "/api/v1/applications", json={"company_id": company, "title": "Developer"}
    ).json()["application"]
    r = client.patch(
        f"/api/v1/applications/{created['id']}",
        json={"resume_version_id": version["id"]},
    )
    assert r.status_code == 200
    v = client.get(f"/api/v1/resume-versions/{version['id']}").json()
    assert v["locked_at"] is None  # not sent yet
    client.post(f"/api/v1/applications/{created['id']}/status", json={"status": "sent"})
    v = client.get(f"/api/v1/resume-versions/{version['id']}").json()
    assert v["locked_at"] is not None
    r = client.patch(
        f"/api/v1/applications/{created['id']}",
        json={"resume_version_id": "00000000-0000-7000-8000-000000000000"},
    )
    assert r.status_code == 404


def test_pdf_export_is_ats_friendly_with_links(
    app: FastAPI, owner_engine: Engine
) -> None:
    client = user_client(app)
    base = import_and_confirm(client)["version"]
    company = seed_company(owner_engine, "Fictional Rocket Co")
    job = seed_job(owner_engine, company, "Backend Developer")
    t = client.post(
        "/api/v1/tailorings", json={"base_version_id": base["id"], "job_id": job}
    ).json()
    # Materialise a tailored version (hide nothing, just to carry the job).
    content = dict(base["content"])
    content["projects"] = [{**content["projects"][1], "hidden": True}] + [
        content["projects"][0]
    ]
    tailored = client.post(
        f"/api/v1/resume-versions/{base['id']}/edit", json={"content": content}
    ).json()
    assert t["status"] == "open"
    r = client.post(
        f"/api/v1/resume-versions/{tailored['id']}/exports", json={"format": "pdf"}
    )
    assert r.status_code == 201, r.text
    export = r.json()
    assert export["file"]["mime"] == "application/pdf"
    name = export["file"]["original_name"]
    assert name.startswith("Alex_Example_CV_") and name.endswith(".pdf")
    pdf = client.get(export["file"]["download_url"])
    assert pdf.status_code == 200
    with pdfplumber.open(io.BytesIO(pdf.content)) as doc:
        text_ = "\n".join(page.extract_text() or "" for page in doc.pages)
        links = {link["uri"] for page in doc.pages for link in page.hyperlinks}
    assert NAME in text_
    for heading in ("Experience", "Projects", "Education", "Skills", "Languages"):
        assert heading in text_
    assert text_.index("Experience") < text_.index("Education")
    assert "Built REST APIs with FastAPI and PostgreSQL" in text_
    assert "Recipe Box" not in text_  # hidden item omitted
    assert "Route Planner" in text_
    assert "mailto:alex@example.test" in links
    assert "https://linkedin.com/in/alex-example-fictional" in links
    listed = client.get(f"/api/v1/resume-versions/{tailored['id']}/exports").json()
    assert [e["id"] for e in listed] == [export["id"]]


def test_export_filename_includes_company_and_docx_export(
    app: FastAPI, owner_engine: Engine
) -> None:
    client = user_client(app)
    base = import_and_confirm(client)["version"]
    company = seed_company(owner_engine, "Fictional Rocket Co")
    job = seed_job(owner_engine, company, "Backend Developer")
    set_job_description(owner_engine, job, JOB_DESCRIPTION)
    t = client.post(
        "/api/v1/tailorings", json={"base_version_id": base["id"], "job_id": job}
    ).json()
    url = f"/api/v1/tailorings/{t['id']}"
    for p in t["patches"]:
        client.post(f"{url}/patches/{p['id']}/decision", json={"decision": "accepted"})
    tailored = client.post(f"{url}/materialise").json()
    pdf = client.post(
        f"/api/v1/resume-versions/{tailored['id']}/exports", json={"format": "pdf"}
    ).json()
    assert pdf["file"]["original_name"].startswith(
        "Alex_Example_CV_Fictional_Rocket_Co_"
    )
    docx = client.post(
        f"/api/v1/resume-versions/{tailored['id']}/exports", json={"format": "docx"}
    )
    assert docx.status_code == 201
    data = client.get(docx.json()["file"]["download_url"]).content
    paragraphs = [p.text for p in Document(io.BytesIO(data)).paragraphs]
    assert NAME in paragraphs and "Experience" in paragraphs
