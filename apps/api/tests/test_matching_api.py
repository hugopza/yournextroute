"""Match data on the jobs API: fit filter, sort, per-user isolation. Fictional data."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.matching.service import clear_cache
from tests.helpers import browser, register
from tests.test_jobs_api import seeded, titles  # noqa: F401  (fixture re-use)

PROFILE: dict[str, Any] = {
    "facts": {
        "skills": [{"name": "Python"}, {"name": "Django"}, {"name": "React"}],
        "experience": [
            {
                "title": "Software Developer",
                "company": "Fictional Works",
                "start_date": "2025-12",
                "current": True,
                "skills": ["Python"],
            }
        ],
    },
    "preferences": {
        "seniority": ["junior"],
        "target_roles": ["Python Developer", "Software Engineer"],
        "locations": ["Dublin", "Remote"],
    },
}


def put_profile(client: TestClient, body: dict[str, Any] = PROFILE) -> None:
    response = client.put("/api/v1/profile", json=body)
    assert response.status_code == 200, response.text


def by_title(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/v1/jobs", params={"limit": 100, **params})
    assert response.status_code == 200, response.text
    return {j["title"]: j for j in response.json()["items"]}


def test_default_list_is_unchanged_but_carries_match(
    client: TestClient,
    seeded: dict[str, Any],  # noqa: F811
) -> None:
    clear_cache()
    put_profile(client)
    assert len(titles(client)) == 5  # fit=all by default
    jobs = by_title(client)
    junior = jobs["Junior Python Developer"]["match"]
    assert junior["score"] is not None and junior["label"] in ("strong", "good")
    assert junior["rules_version"]
    assert junior["hard_flags"] == []
    senior = jobs["Senior Platform Engineer"]["match"]
    assert senior["blocks_recommended"] is True
    assert senior["score"] <= 40
    assert senior["hard_flags"][0]["message"] == "Senior-level title"


def test_fit_filter_partitions_jobs(
    client: TestClient,
    seeded: dict[str, Any],  # noqa: F811
) -> None:
    put_profile(client)
    recommended = titles(client, fit="recommended")
    low = titles(client, fit="low")
    assert "Junior Python Developer" in recommended
    assert "Senior Platform Engineer" in low
    assert "Senior Platform Engineer" not in recommended
    assert sorted(recommended + low) == titles(client)  # nothing is dropped
    strict = titles(client, fit="recommended", min_score=100)
    assert set(strict) <= set(recommended)


def test_sort_by_match_orders_by_score(
    client: TestClient,
    seeded: dict[str, Any],  # noqa: F811
) -> None:
    put_profile(client)
    response = client.get("/api/v1/jobs", params={"sort": "match", "limit": 100})
    scores = [j["match"]["score"] for j in response.json()["items"]]
    assert scores == sorted(scores, reverse=True)
    page1 = client.get("/api/v1/jobs", params={"sort": "match", "limit": 2}).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"]
    page2 = client.get(
        "/api/v1/jobs",
        params={"sort": "match", "limit": 2, "cursor": page1["next_cursor"]},
    ).json()
    assert page2["items"][0]["match"]["score"] <= page1["items"][-1]["match"]["score"]


def test_empty_profile_does_not_hide_jobs(
    client: TestClient,
    seeded: dict[str, Any],  # noqa: F811
) -> None:
    jobs = by_title(client)
    match = jobs["Senior Platform Engineer"]["match"]
    assert match["score"] is None and match["profile_empty"] is True
    assert len(titles(client, fit="recommended")) == 5
    assert titles(client, fit="low") == []


def test_detail_has_match_and_invalid_fit_is_422(
    client: TestClient,
    seeded: dict[str, Any],  # noqa: F811
) -> None:
    put_profile(client)
    job = by_title(client)["Senior Platform Engineer"]
    detail = client.get(f"/api/v1/jobs/{job['id']}").json()
    assert detail["match"]["hard_flags"]
    assert client.get("/api/v1/jobs", params={"fit": "nope"}).status_code == 422
    assert client.get("/api/v1/jobs", params={"min_score": 101}).status_code == 422


def test_profile_change_recomputes_and_match_is_per_user(
    app: FastAPI,
    client: TestClient,
    seeded: dict[str, Any],  # noqa: F811
) -> None:
    put_profile(client)
    mine = by_title(client)["Senior Platform Engineer"]["match"]
    assert mine["blocks_recommended"] is True

    # The owner now targets senior roles: the same job is no longer flagged.
    senior_profile = {
        "facts": PROFILE["facts"],
        "preferences": {**PROFILE["preferences"], "seniority": ["senior"]},
    }
    put_profile(client, senior_profile)
    flagged = by_title(client)["Senior Platform Engineer"]["match"][
        "blocks_recommended"
    ]
    assert flagged is False

    # Another user sees the shared catalog scored against their own (empty) profile.
    other = browser(app)
    register(other)
    theirs = by_title(other)["Senior Platform Engineer"]["match"]
    assert theirs["profile_empty"] is True and theirs["score"] is None
    put_profile(other, PROFILE)
    assert by_title(other)["Senior Platform Engineer"]["match"]["blocks_recommended"]
    # ... and the owner's result is unaffected by the other user's profile.
    assert not by_title(client)["Senior Platform Engineer"]["match"][
        "blocks_recommended"
    ]
