import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.api_helpers import subscribe, sync, use_fake_boards
from tests.boards import FakeBoards, ashby_job, gh_job
from tests.helpers import browser, setup_owner


@pytest.fixture
def seeded(app: FastAPI, client: TestClient) -> Iterator[dict[str, Any]]:
    boards = FakeBoards()
    boards.set_greenhouse(
        "examplecorp",
        [
            gh_job(
                1,
                "Junior Python Developer",
                location="Dublin, Ireland",
                content="<p>Django<script>alert('x')</script></p><img src=x onerror=y>",
            ),
            gh_job(2, "Senior Platform Engineer", location="Cork, Ireland"),
            gh_job(3, "Graduate Software Engineer", location="Remote"),
            gh_job(4, "Data Analyst 100%_match", location="Galway, Ireland"),
        ],
    )
    boards.set_ashby(
        "fictionalabs",
        [ashby_job("ab-1", "Frontend Engineer (React)", location="Limerick, Ireland")],
    )
    use_fake_boards(app, boards)
    setup_owner(client)
    gh = subscribe(client, "greenhouse", "examplecorp")
    ashby = subscribe(client, "ashby", "fictionalabs", company_name="Fictionalabs")
    sync(client, gh["id"])
    sync(client, ashby["id"])
    yield {"boards": boards, "gh": gh, "ashby": ashby}


def titles(client: TestClient, **params: Any) -> list[str]:
    response = client.get("/api/v1/jobs", params=params)
    assert response.status_code == 200, response.text
    return sorted(j["title"] for j in response.json()["items"])


def test_jobs_require_auth(app: FastAPI) -> None:
    assert browser(app).get("/api/v1/jobs").status_code == 401


def test_list_filters(client: TestClient, seeded: dict[str, Any]) -> None:
    assert len(titles(client)) == 5
    assert titles(client, q="python") == ["Junior Python Developer"]
    assert titles(client, q="django") == ["Junior Python Developer"]  # description
    assert titles(client, q="100%_") == ["Data Analyst 100%_match"]  # literal LIKE
    assert titles(client, q="%") == ["Data Analyst 100%_match"]
    assert titles(client, company="fictiona") == ["Frontend Engineer (React)"]
    assert titles(client, location="cork") == ["Senior Platform Engineer"]
    assert titles(client, workplace="remote") == ["Graduate Software Engineer"]
    assert titles(client, workplace="hybrid") == ["Frontend Engineer (React)"]
    assert titles(client, seniority="junior") == ["Junior Python Developer"]
    assert titles(client, seniority="graduate") == ["Graduate Software Engineer"]
    assert titles(client, source_id=seeded["ashby"]["id"]) == [
        "Frontend Engineer (React)"
    ]
    assert len(titles(client, status="open")) == 5
    assert titles(client, status="closed_evidence") == []
    company_id = client.get("/api/v1/jobs", params={"q": "python"}).json()["items"][0][
        "company_id"
    ]
    assert len(titles(client, company_id=company_id)) == 4


def test_invalid_filters_are_422(client: TestClient, seeded: dict[str, Any]) -> None:
    for params in (
        {"workplace": "moon"},
        {"status": "expired"},
        {"sort": "random"},
        {"limit": 0},
        {"limit": 101},
        {"cursor": "not-a-cursor"},
        {"source_id": "nope"},
    ):
        assert client.get("/api/v1/jobs", params=params).status_code == 422, params


def test_sort_and_pagination(client: TestClient, seeded: dict[str, Any]) -> None:
    first = client.get("/api/v1/jobs", params={"sort": "title", "limit": 2}).json()
    assert [j["title"] for j in first["items"]] == [
        "Data Analyst 100%_match",
        "Frontend Engineer (React)",
    ]
    assert first["next_cursor"]
    second = client.get(
        "/api/v1/jobs",
        params={"sort": "title", "limit": 2, "cursor": first["next_cursor"]},
    ).json()
    third = client.get(
        "/api/v1/jobs",
        params={"sort": "title", "limit": 2, "cursor": second["next_cursor"]},
    ).json()
    assert [j["title"] for j in second["items"]] == [
        "Graduate Software Engineer",
        "Junior Python Developer",
    ]
    assert [j["title"] for j in third["items"]] == ["Senior Platform Engineer"]
    assert third["next_cursor"] is None


def test_detail_serves_only_sanitised_html(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    job = client.get("/api/v1/jobs", params={"q": "python"}).json()["items"][0]
    detail = client.get(f"/api/v1/jobs/{job['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert "description_html" not in body
    assert "<script" not in detail.text and "onerror" not in detail.text
    assert "alert" not in body["description_html_safe"]
    assert "<p>Django</p>" in body["description_html_safe"]
    assert body["description_text"].startswith("Django")
    assert body["sources"][0]["source_type"] == "greenhouse"
    assert body["sources"][0]["external_id"] == "1"
    assert body["state"] == "new" and body["notes"] is None
    assert client.get(f"/api/v1/jobs/{uuid.uuid4()}").status_code == 404


def test_save_dismiss_and_notes(client: TestClient, seeded: dict[str, Any]) -> None:
    items = client.get("/api/v1/jobs", params={"sort": "title"}).json()["items"]
    saved_id, dismissed_id = items[0]["id"], items[1]["id"]

    r = client.patch(
        f"/api/v1/jobs/{saved_id}/user-state",
        json={"state": "saved", "notes": "Fictional note"},
    )
    assert r.status_code == 200
    assert r.json()["state"] == "saved" and r.json()["state_changed_at"]
    client.patch(f"/api/v1/jobs/{dismissed_id}/user-state", json={"state": "dismissed"})

    assert titles(client, state="saved") == [items[0]["title"]]
    assert titles(client, state="dismissed") == [items[1]["title"]]
    assert items[1]["title"] not in titles(client)  # dismissed hidden by default
    assert len(titles(client, include_dismissed=True)) == 5
    assert len(titles(client, state="new")) == 3

    # Notes-only update keeps the state; null clears notes.
    r = client.patch(f"/api/v1/jobs/{saved_id}/user-state", json={"notes": None})
    assert r.json()["state"] == "saved" and r.json()["notes"] is None
    detail = client.get(f"/api/v1/jobs/{saved_id}").json()
    assert detail["state"] == "saved" and detail["has_notes"] is False

    assert (
        client.patch(
            f"/api/v1/jobs/{uuid.uuid4()}/user-state", json={"state": "saved"}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/jobs/{saved_id}/user-state", json={"state": "applied"}
        ).status_code
        == 422
    )


def test_closed_jobs_are_filterable(client: TestClient, seeded: dict[str, Any]) -> None:
    seeded["boards"].set_ashby("fictionalabs", [])
    sync(client, seeded["ashby"]["id"])
    assert titles(client, status="closed_evidence") == ["Frontend Engineer (React)"]
    closed = client.get("/api/v1/jobs", params={"status": "closed_evidence"}).json()
    assert closed["items"][0]["closed_at"] is not None
