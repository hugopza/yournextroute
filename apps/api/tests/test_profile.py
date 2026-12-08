"""Profile CRUD and versioning. All profile content below is fictional."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db.session import Database, set_context
from app.modules.profile.service import content_hash
from tests.helpers import TestDatabase, setup_owner

EMPTY_FACTS: dict[str, Any] = {
    "headline": None,
    "summary": None,
    "experience": [],
    "education": [],
    "projects": [],
    "languages": [],
    "skills": [],
}
EMPTY_PREFERENCES: dict[str, Any] = {
    "locations": [],
    "open_to_relocation": None,
    "target_roles": [],
    "seniority": [],
    "company_types": [],
    "sectors": [],
    "work_modes": [],
    "work_authorization": None,
}


def fictional_profile(headline: str = "Fictional Engineer") -> dict[str, Any]:
    return {
        "facts": {
            "headline": headline,
            "summary": "Fictional summary for tests.",
            "experience": [
                {
                    "title": "Software Engineer",
                    "company": "Example Corp (fictional)",
                    "start_date": "2020-01",
                    "current": True,
                    "highlights": ["Built a fictional thing"],
                    "skills": ["Python"],
                }
            ],
            "education": [
                {"institution": "Example University (fictional)", "end_date": "2019"}
            ],
            "projects": [{"name": "Demo project", "url": "https://example.test/demo"}],
            "languages": [{"language": "English", "level": "C1"}],
            "skills": [{"name": "Python", "years": 5}],
        },
        "preferences": {
            "locations": ["Example City"],
            "target_roles": ["Backend Engineer"],
            "seniority": ["mid", "senior"],
            "company_types": ["startup"],
            "work_modes": ["remote", "hybrid"],
        },
    }


def test_new_profile_is_empty(client: TestClient) -> None:
    setup_owner(client)
    response = client.get("/api/v1/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["facts"] == EMPTY_FACTS
    assert body["preferences"] == EMPTY_PREFERENCES
    assert body["current_version"] is None
    versions = client.get("/api/v1/profile/versions").json()
    assert versions == {"items": [], "next_cursor": None}


def test_update_creates_versions(client: TestClient) -> None:
    setup_owner(client)
    first = client.put("/api/v1/profile", json=fictional_profile())
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["facts"]["headline"] == "Fictional Engineer"
    assert body["facts"]["experience"][0]["confirmed"] is True
    assert body["preferences"]["work_authorization"] is None  # never assumed
    v1 = body["current_version"]
    assert v1["version_no"] == 1 and v1["origin"] == "manual"
    assert v1["content_hash"] == content_hash(body["facts"], body["preferences"])

    # Identical content: no new version.
    same = client.put("/api/v1/profile", json=fictional_profile()).json()
    assert same["current_version"]["id"] == v1["id"]

    second = client.put(
        "/api/v1/profile", json=fictional_profile("Changed headline")
    ).json()
    v2 = second["current_version"]
    assert v2["version_no"] == 2 and v2["content_hash"] != v1["content_hash"]
    assert (
        client.get("/api/v1/profile").json()["facts"]["headline"] == "Changed headline"
    )

    listed = client.get("/api/v1/profile/versions").json()
    assert [v["version_no"] for v in listed["items"]] == [2, 1]

    snapshot = client.get(f"/api/v1/profile/versions/{v1['id']}").json()
    assert snapshot["facts"]["headline"] == "Fictional Engineer"  # old snapshot kept
    assert snapshot["version_no"] == 1


def test_versions_pagination(client: TestClient) -> None:
    setup_owner(client)
    for i in range(5):
        client.put("/api/v1/profile", json=fictional_profile(f"Headline {i}"))
    page1 = client.get("/api/v1/profile/versions", params={"limit": 2}).json()
    assert [v["version_no"] for v in page1["items"]] == [5, 4]
    page2 = client.get(
        "/api/v1/profile/versions", params={"limit": 2, "cursor": page1["next_cursor"]}
    ).json()
    assert [v["version_no"] for v in page2["items"]] == [3, 2]
    page3 = client.get(
        "/api/v1/profile/versions", params={"limit": 2, "cursor": page2["next_cursor"]}
    ).json()
    assert [v["version_no"] for v in page3["items"]] == [1]
    assert page3["next_cursor"] is None
    bad = client.get("/api/v1/profile/versions", params={"cursor": "abc"})
    assert bad.status_code == 422


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p["facts"].update(unknown_field=1),
        lambda p: p["facts"]["experience"][0].update(start_date="2020-13"),
        lambda p: p["facts"]["experience"][0].update(title=""),
        lambda p: p["preferences"].update(work_modes=["sometimes"]),
        lambda p: p["facts"]["projects"][0].update(url="javascript:alert(1)"),
        lambda p: p.pop("preferences"),
    ],
)
def test_update_validation(client: TestClient, mutate: Any) -> None:
    setup_owner(client)
    payload = fictional_profile()
    mutate(payload)
    response = client.put("/api/v1/profile", json=payload)
    assert response.status_code == 422
    assert client.get("/api/v1/profile").json()["current_version"] is None


def test_unknown_version_is_404(client: TestClient) -> None:
    setup_owner(client)
    response = client.get(
        "/api/v1/profile/versions/0190f0f0-0000-7000-8000-000000000000"
    )
    assert response.status_code == 404


def test_profile_versions_are_immutable_in_db(
    client: TestClient, test_db: TestDatabase, owner_engine: Engine
) -> None:
    user = setup_owner(client)
    client.put("/api/v1/profile", json=fictional_profile())

    database = Database(test_db.app_url)
    try:
        # Runtime role: no UPDATE / DELETE privilege on profile_version.
        for statement in (
            "update profile_version set facts = '{}'::jsonb",
            "delete from profile_version",
        ):
            with database.session() as db:
                set_context(db, user_id=uuid.UUID(str(user["id"])))
                with pytest.raises(DBAPIError):
                    db.execute(text(statement))
    finally:
        database.dispose()

    # Even the owner role cannot rewrite a snapshot (trigger).
    with pytest.raises(DBAPIError, match="immutable"):
        with owner_engine.begin() as conn:
            conn.execute(text("update profile_version set facts = '{}'::jsonb"))
