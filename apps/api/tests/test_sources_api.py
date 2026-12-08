from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.api_helpers import subscribe, sync, use_fake_boards
from tests.boards import FakeBoards, ashby_job, gh_job
from tests.helpers import browser, register, setup_owner


def test_sources_require_auth(client: TestClient) -> None:
    assert client.get("/api/v1/sources").status_code == 401
    response = client.post(
        "/api/v1/sources", json={"source_type": "greenhouse", "board_token": "x"}
    )
    assert response.status_code == 401


def test_cross_site_mutation_is_rejected(client: TestClient) -> None:
    setup_owner(client)
    response = client.post(
        "/api/v1/sources",
        json={"source_type": "greenhouse", "board_token": "examplecorp"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_subscribe_lifecycle(client: TestClient) -> None:
    setup_owner(client)
    created = subscribe(client, "greenhouse", "examplecorp", company_name="Examplecorp")
    assert created["name"] == "Examplecorp"
    assert created["syncable"] is True
    assert created["subscription"]["status"] == "active"
    assert created["subscription"]["interval_hours"] == 6
    assert created["last_run"] is None
    source_id = created["id"]

    again = subscribe(client, "greenhouse", "examplecorp", interval_hours=12)
    assert again["id"] == source_id
    assert again["subscription"]["interval_hours"] == 12
    assert len(client.get("/api/v1/sources").json()["items"]) == 1

    paused = client.post(f"/api/v1/sources/{source_id}/pause").json()
    assert paused["subscription"]["status"] == "paused"
    resumed = client.post(f"/api/v1/sources/{source_id}/resume").json()
    assert resumed["subscription"]["status"] == "active"
    patched = client.patch(
        f"/api/v1/sources/{source_id}", json={"interval_hours": 24, "status": "paused"}
    ).json()
    assert patched["subscription"] == {
        **patched["subscription"],
        "interval_hours": 24,
        "status": "paused",
    }
    assert (
        client.patch(
            f"/api/v1/sources/{source_id}", json={"interval_hours": 0}
        ).status_code
        == 422
    )

    assert client.delete(f"/api/v1/sources/{source_id}").status_code == 204
    assert client.get(f"/api/v1/sources/{source_id}").status_code == 404
    assert client.get("/api/v1/sources").json()["items"] == []
    # Re-subscribing reactivates the same shared source.
    assert subscribe(client, "greenhouse", "examplecorp")["id"] == source_id


def test_invalid_board_token_is_rejected(client: TestClient) -> None:
    setup_owner(client)
    for token in ("", "bad token", "../etc", "x" * 129):
        response = client.post(
            "/api/v1/sources", json={"source_type": "greenhouse", "board_token": token}
        )
        assert response.status_code == 422
    response = client.post(
        "/api/v1/sources", json={"source_type": "workday", "board_token": "x"}
    )
    assert response.status_code == 422


def test_source_is_shared_between_users(app: FastAPI) -> None:
    a, b = browser(app), browser(app)
    setup_owner(a)
    register(b)
    a_source = subscribe(a, "ashby", "fictionalabs")
    b_source = subscribe(b, "ashby", "fictionalabs")
    assert a_source["id"] == b_source["id"]
    b.post(f"/api/v1/sources/{b_source['id']}/pause")
    assert (
        a.get(f"/api/v1/sources/{a_source['id']}").json()["subscription"]["status"]
        == "active"
    )


def test_sync_now_and_runs(app: FastAPI, client: TestClient) -> None:
    boards = FakeBoards()
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    use_fake_boards(app, boards)
    setup_owner(client)
    source = subscribe(client, "greenhouse", "examplecorp")

    run = sync(client, source["id"])
    assert run["status"] == "succeeded"
    assert run["trigger"] == "manual"
    assert run["triggered_by_me"] is True
    assert run["created_count"] == 1

    detail = client.get(f"/api/v1/sources/{source['id']}").json()
    assert detail["health"] == "ok"
    assert detail["last_run"]["id"] == run["id"]
    runs = client.get(f"/api/v1/sources/{source['id']}/runs").json()["items"]
    assert [r["id"] for r in runs] == [run["id"]]

    boards.set_greenhouse("examplecorp", 503)
    failed = sync(client, source["id"])
    assert failed["status"] == "failed"
    assert failed["error_code"] == "http_error"
    jobs = client.get("/api/v1/jobs").json()["items"]
    assert [j["status"] for j in jobs] == ["open"]


def test_sync_conflicts(app: FastAPI, client: TestClient) -> None:
    from app.modules.sources.locks import source_sync_lock

    use_fake_boards(app, FakeBoards())
    setup_owner(client)
    lever = subscribe(client, "lever", "fictionalever")
    assert lever["syncable"] is False
    assert client.post(f"/api/v1/sources/{lever['id']}/sync").status_code == 409

    source = subscribe(client, "greenhouse", "examplecorp")
    with source_sync_lock(app.state.database.engine, source["id"]):
        response = client.post(f"/api/v1/sources/{source['id']}/sync")
    assert response.status_code == 409
    assert "already running" in response.json()["detail"]


def test_sync_all_queues_active_syncable_sources(
    app: FastAPI, client: TestClient
) -> None:
    boards = FakeBoards()
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    boards.set_ashby("fictionalabs", [ashby_job("ab-1", "Frontend Engineer")])
    use_fake_boards(app, boards)
    setup_owner(client)
    gh = subscribe(client, "greenhouse", "examplecorp")
    ashby = subscribe(client, "ashby", "fictionalabs", company_name="Fictionalabs")
    lever = subscribe(client, "lever", "fictionalever")
    paused = subscribe(client, "greenhouse", "pausedcorp")
    client.post(f"/api/v1/sources/{paused['id']}/pause")

    response = client.post("/api/v1/sources/sync")
    assert response.status_code == 202
    body = response.json()
    assert sorted(body["queued_source_ids"]) == sorted([gh["id"], ashby["id"]])
    assert body["skipped_source_ids"] == [lever["id"]]
    titles = sorted(j["title"] for j in client.get("/api/v1/jobs").json()["items"])
    assert titles == ["Backend Engineer", "Frontend Engineer"]


def test_link_to_private_company_is_refused(client: TestClient) -> None:
    setup_owner(client)
    company = client.post("/api/v1/companies", json={"name": "Private Fictional Ltd"})
    response = client.post(
        "/api/v1/sources",
        json={
            "source_type": "greenhouse",
            "board_token": "examplecorp",
            "company_id": company.json()["id"],
        },
    )
    assert response.status_code == 404
