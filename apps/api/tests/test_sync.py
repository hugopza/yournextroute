"""Sync service against a real Postgres with fictional boards (no network)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.session import Database
from app.modules.sources import service as sources
from app.modules.sources.locks import source_sync_lock
from app.modules.sources.sync import (
    SourceNotSyncableError,
    SyncAlreadyRunningError,
    sync_source,
)
from tests.api_helpers import InlineExecutor
from tests.boards import FakeBoards, ashby_job, gh_job


def make_source(
    database: Database,
    source_type: str,
    token: str,
    *,
    name: str | None = None,
) -> uuid.UUID:
    with database.session() as db:
        source = sources.get_or_create_source(
            db, source_type=source_type, board_token=token, name=name, company_id=None
        )
        db.commit()
        return source.id


def run(database: Database, boards: FakeBoards, source_id: uuid.UUID) -> dict[str, Any]:
    outcome = sync_source(
        database,
        source_id,
        trigger="manual",
        connector_factory=boards.connector_factory(),
    )
    with database.session() as db:
        row = (
            db.execute(
                text("select * from sync_run where id = :id"), {"id": outcome.run_id}
            )
            .mappings()
            .one()
        )
        return dict(row)


def jobs(owner_engine: Engine) -> list[dict[str, Any]]:
    with owner_engine.connect() as conn:
        return [
            dict(r)
            for r in conn.execute(
                text("select * from job order by first_seen_at, title")
            ).mappings()
        ]


@pytest.fixture
def boards() -> FakeBoards:
    return FakeBoards()


def test_first_sync_creates_jobs_and_sanitises_html(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse(
        "examplecorp",
        [
            gh_job(
                101,
                "Junior Backend Engineer",
                content='<p onclick="steal()">Hello<script>alert(1)</script>'
                '<a href="javascript:alert(2)">x</a></p>',
            ),
            gh_job(102, "Frontend Engineer", location="Remote"),
        ],
    )
    source_id = make_source(database, "greenhouse", "examplecorp")
    result = run(database, boards, source_id)

    assert result["status"] == "succeeded"
    assert result["is_full_listing"] is True
    assert (result["fetched_count"], result["created_count"]) == (2, 2)
    rows = jobs(owner_engine)
    assert len(rows) == 2
    junior = next(r for r in rows if r["title"] == "Junior Backend Engineer")
    assert junior["status"] == "open"
    assert junior["seniority"] == "junior"
    assert junior["company_name"] == "Examplecorp"
    assert junior["company_id"] is not None
    assert "<script>" in junior["description_html"]  # raw kept, never served
    safe = junior["description_html_safe"]
    assert "script" not in safe and "alert" not in safe
    assert "onclick" not in safe and "javascript:" not in safe
    assert "Hello" in safe

    with owner_engine.connect() as conn:
        source = conn.execute(
            text(
                "select health, company_id, last_success_at from source where id = :i"
            ),
            {"i": source_id},
        ).one()
    assert source.health == "ok"
    assert source.company_id == junior["company_id"]
    assert source.last_success_at is not None


def test_resync_is_idempotent(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "Data Engineer")])
    source_id = make_source(database, "greenhouse", "examplecorp")
    run(database, boards, source_id)
    first_seen = jobs(owner_engine)[0]["last_seen_at"]

    again = run(database, boards, source_id)
    assert again["status"] == "succeeded"
    assert (again["created_count"], again["updated_count"]) == (0, 0)
    assert again["unchanged_count"] == 1
    rows = jobs(owner_engine)
    assert len(rows) == 1
    assert rows[0]["last_seen_at"] >= first_seen
    with owner_engine.connect() as conn:
        assert conn.execute(text("select count(*) from job_source")).scalar_one() == 1
        assert conn.execute(text("select count(*) from company")).scalar_one() == 1


def test_changed_content_counts_as_update(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "Data Engineer")])
    source_id = make_source(database, "greenhouse", "examplecorp")
    run(database, boards, source_id)
    boards.set_greenhouse("examplecorp", [gh_job(1, "Senior Data Engineer")])
    result = run(database, boards, source_id)
    assert result["updated_count"] == 1
    assert jobs(owner_engine)[0]["title"] == "Senior Data Engineer"


def test_job_absent_from_full_listing_is_closed_with_evidence_and_can_reopen(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse(
        "examplecorp", [gh_job(1, "Platform Engineer"), gh_job(2, "QA Engineer")]
    )
    source_id = make_source(database, "greenhouse", "examplecorp")
    run(database, boards, source_id)

    boards.set_greenhouse("examplecorp", [gh_job(1, "Platform Engineer")])
    result = run(database, boards, source_id)
    assert result["closed_count"] == 1
    qa = next(r for r in jobs(owner_engine) if r["title"] == "QA Engineer")
    assert qa["status"] == "closed_evidence"
    assert qa["closed_at"] is not None
    assert qa["closed_evidence"]["rule"] == "absent_from_full_listing"
    assert qa["closed_evidence"]["sync_run_id"] == str(result["id"])

    boards.set_greenhouse(
        "examplecorp", [gh_job(1, "Platform Engineer"), gh_job(2, "QA Engineer")]
    )
    result = run(database, boards, source_id)
    assert result["reopened_count"] == 1
    qa = next(r for r in jobs(owner_engine) if r["title"] == "QA Engineer")
    assert (qa["status"], qa["closed_at"], qa["closed_evidence"]) == (
        "open",
        None,
        None,
    )


def test_failed_fetch_never_closes_jobs(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "SRE")])
    source_id = make_source(database, "greenhouse", "examplecorp")
    run(database, boards, source_id)

    for status in (503, 404):
        boards.set_greenhouse("examplecorp", status)
        result = run(database, boards, source_id)
        assert result["status"] == "failed"
        assert result["error_code"] in {"http_error", "unknown_board"}
        assert result["closed_count"] == 0

    row = jobs(owner_engine)[0]
    assert row["status"] == "open"
    with owner_engine.connect() as conn:
        missing = conn.execute(
            text("select missing_runs, gone_at from job_source")
        ).one()
        source = conn.execute(
            text("select health, consecutive_failures from source")
        ).one()
    assert (missing.missing_runs, missing.gone_at) == (0, None)
    assert source.consecutive_failures == 2
    assert source.health == "degraded"


def test_partial_fetch_upserts_but_never_closes(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse(
        "examplecorp", [gh_job(1, "Backend Engineer"), gh_job(2, "Mobile Engineer")]
    )
    source_id = make_source(database, "greenhouse", "examplecorp")
    run(database, boards, source_id)

    broken = gh_job(3, "x")
    broken["title"] = None  # malformed item -> connector reports incomplete
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer"), broken])
    result = run(database, boards, source_id)
    assert result["status"] == "partial"
    assert result["is_full_listing"] is False
    assert result["item_error_count"] == 1
    assert result["closed_count"] == 0
    assert all(r["status"] == "open" for r in jobs(owner_engine))


def test_empty_successful_listing_closes_all(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    source_id = make_source(database, "greenhouse", "examplecorp")
    run(database, boards, source_id)
    boards.set_greenhouse("examplecorp", [])
    result = run(database, boards, source_id)
    assert result["status"] == "succeeded"
    assert jobs(owner_engine)[0]["status"] == "closed_evidence"


def test_same_canonical_url_from_two_sources_links_provenance(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    gh = gh_job(7, "Cloud Engineer")
    boards.set_greenhouse("examplecorp", [gh])
    boards.set_ashby(
        "fictionalabs",
        [ashby_job("ab-7", "Cloud Engineer", url=gh["absolute_url"] + "?utm_source=x")],
    )
    run(database, boards, make_source(database, "greenhouse", "examplecorp"))
    ashby_id = make_source(database, "ashby", "fictionalabs", name="Examplecorp")
    result = run(database, boards, ashby_id)
    assert result["created_count"] == 0 and result["updated_count"] == 1
    assert len(jobs(owner_engine)) == 1
    with owner_engine.connect() as conn:
        assert conn.execute(text("select count(*) from job_source")).scalar_one() == 2

    # Only one source drops it: still listed elsewhere, so it stays open.
    boards.set_ashby("fictionalabs", [])
    run(database, boards, ashby_id)
    assert jobs(owner_engine)[0]["status"] == "open"


def test_distinct_external_ids_on_one_board_are_never_merged(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse(
        "examplecorp",
        [gh_job(1, "Software Engineer"), gh_job(2, "Software Engineer")],
    )
    run(database, boards, make_source(database, "greenhouse", "examplecorp"))
    rows = jobs(owner_engine)
    assert len(rows) == 2
    assert all(r["possible_duplicate_of_id"] is None for r in rows)
    assert rows[0]["fingerprint"] == rows[1]["fingerprint"]


def test_fingerprint_match_across_sources_is_flagged_not_merged(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    boards.set_ashby(
        "fictionalabs",
        [
            ashby_job(
                "ab-1", "Backend Engineer", location="Dublin, Ireland", workplace=""
            )
        ],
    )
    run(database, boards, make_source(database, "greenhouse", "examplecorp"))
    run(
        database,
        boards,
        make_source(database, "ashby", "fictionalabs", name="Examplecorp"),
    )
    rows = jobs(owner_engine)
    assert len(rows) == 2
    original, candidate = rows
    assert candidate["possible_duplicate_of_id"] == original["id"]


def test_one_sync_per_source_at_a_time(database: Database, boards: FakeBoards) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    source_id = make_source(database, "greenhouse", "examplecorp")
    with source_sync_lock(database.engine, source_id) as held:
        assert held
        with pytest.raises(SyncAlreadyRunningError):
            run(database, boards, source_id)
    assert run(database, boards, source_id)["status"] == "succeeded"


def test_stale_running_row_is_failed_on_next_run(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    source_id = make_source(database, "greenhouse", "examplecorp")
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "insert into sync_run (id, source_id, trigger, status, started_at) "
                "values (gen_random_uuid(), :s, 'schedule', 'running', now())"
            ),
            {"s": source_id},
        )
    assert run(database, boards, source_id)["status"] == "succeeded"
    with owner_engine.connect() as conn:
        statuses = conn.execute(
            text("select status, error_code from sync_run order by started_at")
        ).all()
    assert [tuple(s) for s in statuses] == [("failed", "stale"), ("succeeded", None)]


def test_unsupported_source_type_is_not_synced(
    database: Database, boards: FakeBoards
) -> None:
    source_id = make_source(database, "lever", "fictionalever")
    with pytest.raises(SourceNotSyncableError):
        run(database, boards, source_id)
    assert boards.requests == 0


def test_errors_in_one_source_do_not_affect_another(
    database: Database, owner_engine: Engine, boards: FakeBoards
) -> None:
    boards.set_greenhouse("examplecorp", 500)
    boards.set_ashby("fictionalabs", [ashby_job("ab-1", "Backend Engineer")])
    bad = make_source(database, "greenhouse", "examplecorp")
    good = make_source(database, "ashby", "fictionalabs", name="Fictionalabs")
    runner = sources.SyncRunner(
        database,
        executor=InlineExecutor(),
        connector_factory=boards.connector_factory(),
    )
    outcomes = runner.run_many([bad, good], trigger="schedule", user_id=None)
    assert outcomes == {bad: "failed", good: "succeeded"}
    assert len(jobs(owner_engine)) == 1
