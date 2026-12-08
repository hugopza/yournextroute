"""Test harness against a real PostgreSQL.

A dedicated database (``<dev db>_test`` by default, or ``TEST_DATABASE_NAME``)
is dropped, recreated and migrated once per session using the owner URL
(``DATABASE_URL``). The API under test connects with the runtime role from
``APP_DATABASE_URL`` pointed at the same test database, so RLS applies exactly
as in production. Tables are truncated between tests. The dev database is never
touched.

If ``DATABASE_URL`` / ``APP_DATABASE_URL`` are not configured, database tests
are skipped (set ``REQUIRE_DB_TESTS=1`` to make that an error instead).
"""

import os
from collections.abc import Iterator

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import Engine

from alembic import command
from app.core.config import Settings
from app.db.session import Database
from app.main import create_app
from tests.helpers import TestDatabase, make_settings

API_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE_TABLES_TRUNCATE = (
    '"user", session, user_settings, user_profile, profile_version, '
    "source_subscription, user_job, user_company, contact, "
    "sync_run, job_source, job, source, company"
)


def _test_urls() -> TestDatabase | None:
    base = Settings()
    if not base.database_url or not base.app_database_url:
        if os.environ.get("REQUIRE_DB_TESTS") == "1":
            raise RuntimeError(
                "DATABASE_URL and APP_DATABASE_URL are required for tests."
            )
        return None
    owner = make_url(base.database_url)
    name = os.environ.get("TEST_DATABASE_NAME") or f"{owner.database}_test"
    if name == owner.database:
        raise RuntimeError("The test database must differ from the dev database.")
    app = make_url(base.app_database_url).set(database=name)
    return TestDatabase(
        owner_url=owner.set(database=name).render_as_string(hide_password=False),
        app_url=app.render_as_string(hide_password=False),
    )


@pytest.fixture(scope="session")
def test_db() -> Iterator[TestDatabase]:
    urls = _test_urls()
    if urls is None:
        pytest.skip("DATABASE_URL / APP_DATABASE_URL not configured")
    owner = make_url(urls.owner_url)
    admin = create_engine(owner.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{owner.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{owner.database}"'))
    admin.dispose()

    cfg = Config(os.path.join(API_ROOT, "alembic.ini"))
    cfg.attributes["database_url"] = urls.owner_url
    cfg.attributes["app_database_url"] = urls.app_url
    command.upgrade(cfg, "head")
    yield urls


@pytest.fixture(scope="session")
def owner_engine(test_db: TestDatabase) -> Iterator[Engine]:
    """Owner/migrator connection (bypasses RLS): for setup and schema checks only."""
    engine = create_engine(test_db.owner_url)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(request: pytest.FixtureRequest) -> Iterator[None]:
    yield
    if "owner_engine" in request.fixturenames:
        engine: Engine = request.getfixturevalue("owner_engine")
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE {PRIVATE_TABLES_TRUNCATE} CASCADE"))


@pytest.fixture
def app(test_db: TestDatabase, owner_engine: Engine) -> Iterator[FastAPI]:
    application = create_app(make_settings(test_db))
    yield application
    application.state.database.dispose()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


@pytest.fixture
def database(test_db: TestDatabase, owner_engine: Engine) -> Iterator[Database]:
    """Runtime-role database (RLS applies), as used by sync and the scheduler."""
    db = Database(test_db.app_url)
    yield db
    db.dispose()
