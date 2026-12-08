import uuid
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import Database
from app.scripts.import_companies import import_companies
from tests.api_helpers import subscribe, sync, use_fake_boards
from tests.boards import FakeBoards, gh_job
from tests.helpers import setup_owner, unique_email
from tests.test_import_companies import entries


def seed(app: FastAPI, client: TestClient, database: Database) -> dict[str, Any]:
    email = unique_email("owner")
    setup_owner(client, email)
    import_companies(database, entries(), user_email=email)
    boards = FakeBoards()
    boards.set_greenhouse(
        "examplecorp",
        [gh_job(1, "Backend Engineer"), gh_job(2, "Frontend Engineer")],
    )
    use_fake_boards(app, boards)
    source = next(
        s
        for s in client.get("/api/v1/sources").json()["items"]
        if s["board_token"] == "examplecorp"
    )
    sync(client, source["id"])
    companies = client.get("/api/v1/companies").json()["items"]
    return {c["name"]: c for c in companies}


def names(client: TestClient, **params: Any) -> list[str]:
    response = client.get("/api/v1/companies", params=params)
    assert response.status_code == 200, response.text
    return sorted(c["name"] for c in response.json()["items"])


def test_company_filters(app: FastAPI, client: TestClient, database: Database) -> None:
    by_name = seed(app, client, database)
    assert by_name["Examplecorp"]["open_jobs_count"] == 2
    assert by_name["Fictionalabs"]["open_jobs_count"] == 0
    # Jobs synced from the board were linked to the imported company.
    assert len(by_name) == 4

    assert names(client, is_startup=True) == sorted(by_name)
    assert names(client, is_startup=False) == []
    assert names(client, city="cork") == ["Fictionalabs"]
    assert names(client, sector="fin") == ["Fictionalabs"]
    assert names(client, has_open_roles=True) == ["Examplecorp"]
    assert "Examplecorp" not in names(client, has_open_roles=False)
    assert names(client, q="scheduling") == ["Examplecorp"]
    sorted_by_jobs = client.get(
        "/api/v1/companies", params={"sort": "open_jobs"}
    ).json()
    assert sorted_by_jobs["items"][0]["name"] == "Examplecorp"
    page = client.get("/api/v1/companies", params={"limit": 3}).json()
    assert len(page["items"]) == 3 and page["next_cursor"]
    rest = client.get(
        "/api/v1/companies", params={"limit": 3, "cursor": page["next_cursor"]}
    ).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None


def test_company_detail_watch_and_notes(
    app: FastAPI, client: TestClient, database: Database
) -> None:
    company = seed(app, client, database)["Examplecorp"]
    detail = client.get(f"/api/v1/companies/{company['id']}").json()
    assert detail["open_jobs_count"] == 2
    assert {c["kind"] for c in detail["contacts"]} == {"generic_email", "person"}
    assert detail["provenance_urls"] == ["https://www.examplecorp.test/about"]
    assert detail["watching"] is False

    r = client.patch(
        f"/api/v1/companies/{company['id']}/user-state",
        json={"watching": True, "notes": "Fictional note"},
    )
    assert r.status_code == 200 and r.json()["watching"] is True
    assert names(client, watching=True) == ["Examplecorp"]
    r = client.patch(
        f"/api/v1/companies/{company['id']}/user-state", json={"notes": None}
    )
    assert r.json() == {**r.json(), "watching": True, "notes": None}
    assert client.get(f"/api/v1/companies/{uuid.uuid4()}").status_code == 404
    assert (
        client.patch(
            f"/api/v1/companies/{uuid.uuid4()}/user-state", json={"watching": True}
        ).status_code
        == 404
    )


def test_private_company_and_contacts_crud(client: TestClient) -> None:
    setup_owner(client)
    created = client.post(
        "/api/v1/companies",
        json={"name": "Private Fictional Ltd", "website": "https://private.test"},
    )
    assert created.status_code == 201
    company = created.json()
    assert company["is_private"] is True and company["domain"] == "private.test"

    contact = client.post(
        "/api/v1/contacts",
        json={
            "company_id": company["id"],
            "kind": "generic_email",
            "email": "Hello@private.test",
            "verification": "inferred",
            "confidence": "low",
        },
    )
    assert contact.status_code == 201, contact.text
    contact_id = contact.json()["id"]
    assert contact.json()["verification"] == "inferred"

    duplicate = client.post(
        "/api/v1/contacts",
        json={
            "company_id": company["id"],
            "kind": "generic_email",
            "email": "hello@PRIVATE.test",
        },
    )
    assert duplicate.status_code == 409
    nameless = client.post(
        "/api/v1/contacts", json={"company_id": company["id"], "kind": "person"}
    )
    assert nameless.status_code == 409
    bad_email = client.post(
        "/api/v1/contacts",
        json={"company_id": company["id"], "kind": "generic_email", "email": "x"},
    )
    assert bad_email.status_code == 422
    missing_company = client.post(
        "/api/v1/contacts",
        json={"company_id": str(uuid.uuid4()), "kind": "person", "name": "Sam"},
    )
    assert missing_company.status_code == 404

    updated = client.patch(
        f"/api/v1/contacts/{contact_id}",
        json={"name": "Sam Fictional", "verification": "verified", "notes": "n"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Sam Fictional"
    assert updated.json()["email"] == "Hello@private.test"
    assert client.get(f"/api/v1/contacts/{contact_id}").json()["notes"] == "n"
    listed = client.get("/api/v1/contacts", params={"company_id": company["id"]})
    assert [c["id"] for c in listed.json()["items"]] == [contact_id]
    clear_both = client.patch(
        f"/api/v1/contacts/{contact_id}", json={"email": None, "name": None}
    )
    assert clear_both.status_code == 409

    assert client.delete(f"/api/v1/contacts/{contact_id}").status_code == 204
    assert client.get(f"/api/v1/contacts/{contact_id}").status_code == 404
    assert client.delete(f"/api/v1/contacts/{contact_id}").status_code == 404


def test_companies_from_sync_without_import(app: FastAPI, client: TestClient) -> None:
    boards = FakeBoards()
    boards.set_greenhouse("syncedcorp", [gh_job(1, "SRE", company="Syncedcorp")])
    use_fake_boards(app, boards)
    setup_owner(client)
    source = subscribe(client, "greenhouse", "syncedcorp")
    sync(client, source["id"])
    company = client.get("/api/v1/companies").json()["items"][0]
    assert company["name"] == "Syncedcorp"
    assert company["is_startup"] is False
    assert company["open_jobs_count"] == 1
