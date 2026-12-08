"""Helpers for CV/message tests (fictional data only)."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from tests.cv_fixtures import make_docx
from tests.helpers import PASSWORD, SETUP_TOKEN, browser, unique_email

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def user_client(app: FastAPI, display_name: str | None = "Alex Example") -> TestClient:
    client = browser(app)
    body: dict[str, Any] = {"email": unique_email("cv"), "password": PASSWORD}
    if display_name:
        body["display_name"] = display_name
    if client.get("/api/v1/auth/status").json()["setup_required"]:
        body["setup_token"] = SETUP_TOKEN
        response = client.post("/api/v1/auth/setup", json=body)
    else:
        response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201, response.text
    return client


def upload(
    client: TestClient, data: bytes, name: str = "cv.docx", mime: str = DOCX_MIME
) -> Any:
    return client.post("/api/v1/resumes/import", files={"file": (name, data, mime)})


def import_and_confirm(
    client: TestClient, *, apply_to_profile: bool = False, data: bytes | None = None
) -> dict[str, Any]:
    draft = upload(client, data or make_docx())
    assert draft.status_code == 201, draft.text
    body = draft.json()
    response = client.post(
        "/api/v1/resumes/import/confirm",
        json={
            "source_file_id": body["source_file"]["id"],
            "name": "Base CV",
            "content": body["draft"],
            "apply_to_profile": apply_to_profile,
        },
    )
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def set_job_description(owner_engine: Engine, job_id: str, description: str) -> None:
    with owner_engine.begin() as conn:
        conn.execute(
            text("update job set description_text = :d where id = :id"),
            {"d": description, "id": job_id},
        )


JOB_DESCRIPTION = (
    "We are looking for a backend developer. You will build REST APIs with "
    "Python and FastAPI on Postgres, and deploy with Docker. Experience with "
    "Kubernetes is a plus. Our front end uses React.js."
)
