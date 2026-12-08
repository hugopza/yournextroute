from datetime import timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.clock import utcnow
from app.db.session import Database
from app.modules.scheduler.runner import LeaderLock, SyncScheduler
from app.modules.sources.service import SyncRunner, due_source_ids
from tests.api_helpers import InlineExecutor, subscribe
from tests.boards import FakeBoards, gh_job
from tests.helpers import register, setup_owner


def test_only_one_leader(database: Database) -> None:
    first, second = LeaderLock(database), LeaderLock(database)
    try:
        assert first.ensure() is True
        assert first.ensure() is True  # still leader
        assert second.ensure() is False
        first.release()
        assert second.ensure() is True
    finally:
        first.release()
        second.release()


def test_due_sources_follow_active_subscriptions_and_intervals(
    app: FastAPI, database: Database, owner_engine: Engine
) -> None:
    a, b = TestClient(app), TestClient(app)
    setup_owner(a)
    register(b)
    gh = subscribe(a, "greenhouse", "examplecorp", interval_hours=24)
    subscribe(b, "greenhouse", "examplecorp", interval_hours=2)  # shortest wins
    paused = subscribe(a, "ashby", "fictionalabs")
    a.post(f"/api/v1/sources/{paused['id']}/pause")
    subscribe(a, "lever", "fictionalever")  # no connector -> never due

    now = utcnow()
    assert [str(i) for i in due_source_ids(database, now=now)] == [gh["id"]]

    with owner_engine.begin() as conn:
        conn.execute(
            text("update source set last_attempt_at = :t where id = :i"),
            {"t": now - timedelta(hours=1), "i": gh["id"]},
        )
    assert due_source_ids(database, now=now) == []
    assert [str(i) for i in due_source_ids(database, now=now + timedelta(hours=1))] == [
        gh["id"]
    ]

    # Failures back off exponentially: 2 failures -> 4x the interval.
    with owner_engine.begin() as conn:
        conn.execute(
            text("update source set consecutive_failures = 2 where id = :i"),
            {"i": gh["id"]},
        )
    assert due_source_ids(database, now=now + timedelta(hours=5)) == []
    assert len(due_source_ids(database, now=now + timedelta(hours=8))) == 1


def test_tick_syncs_due_sources_once(
    app: FastAPI, database: Database, owner_engine: Engine
) -> None:
    boards = FakeBoards()
    boards.set_greenhouse("examplecorp", [gh_job(1, "Backend Engineer")])
    client = TestClient(app)
    setup_owner(client)
    source = subscribe(client, "greenhouse", "examplecorp")

    runner = SyncRunner(database, InlineExecutor(), boards.connector_factory())
    scheduler = SyncScheduler(database, runner)
    try:
        assert scheduler.tick() == {source["id"]: "succeeded"}
        assert scheduler.tick() == {}  # not due again for 6 hours
    finally:
        scheduler.shutdown()
    with owner_engine.connect() as conn:
        run = conn.execute(text("select trigger, status from sync_run")).one()
    assert tuple(run) == ("schedule", "succeeded")


def test_standby_does_not_sync(app: FastAPI, database: Database) -> None:
    boards = FakeBoards()
    client = TestClient(app)
    setup_owner(client)
    subscribe(client, "greenhouse", "examplecorp")
    leader = LeaderLock(database)
    runner = SyncRunner(database, InlineExecutor(), boards.connector_factory())
    standby = SyncScheduler(database, runner)
    try:
        assert leader.ensure()
        assert standby.tick() == {}
        assert boards.requests == 0
    finally:
        leader.release()
        standby.shutdown()


def test_scheduler_starts_and_stops_with_the_app(test_db: object) -> None:
    from tests.helpers import TestDatabase, make_settings

    assert isinstance(test_db, TestDatabase)
    from app.main import create_app

    app = create_app(
        make_settings(test_db, scheduler_enabled=True, scheduler_tick_seconds=3600)
    )
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
    app.state.database.dispose()
