"""SCRAM verifier provisioning for the runtime role (no plaintext in SQL)."""

import os
import uuid

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import Engine

from alembic import command
from app.core.security.scram import scram_sha256_verifier, verifier_matches
from app.db.rls import APP_ROLE
from tests.helpers import TestDatabase

API_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_verifier_round_trip_and_format() -> None:
    verifier = scram_sha256_verifier("fictional-pass-123", salt=b"0" * 16)
    assert verifier.startswith("SCRAM-SHA-256$4096:")
    assert verifier_matches(verifier, "fictional-pass-123")
    assert not verifier_matches(verifier, "fictional-pass-124")
    assert not verifier_matches("md5abc", "fictional-pass-123")
    assert not verifier_matches(None, "fictional-pass-123")
    # Random salt by default.
    assert scram_sha256_verifier("x" * 12) != scram_sha256_verifier("x" * 12)


def test_non_ascii_password_is_refused() -> None:
    with pytest.raises(ValueError):
        scram_sha256_verifier("contrasenya-àèí")


def test_postgres_accepts_the_precomputed_verifier(
    test_db: TestDatabase, owner_engine: Engine
) -> None:
    role = f"ynr_t_scram_{uuid.uuid4().hex[:8]}"
    password = f"fictional-{uuid.uuid4().hex}"
    verifier = scram_sha256_verifier(password)
    with owner_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE {role} LOGIN PASSWORD '{verifier}'")
    try:
        url = make_url(test_db.app_url).set(username=role, password=password)
        engine = create_engine(url)
        with engine.connect() as conn:
            assert conn.execute(text("select current_user")).scalar_one() == role
        engine.dispose()
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text(f"DROP ROLE IF EXISTS {role}"))


def test_runtime_role_verifier_is_stable_across_upgrades(
    test_db: TestDatabase, owner_engine: Engine
) -> None:
    def stored() -> str:
        with owner_engine.connect() as conn:
            value: str = conn.execute(
                text("select rolpassword from pg_authid where rolname = :r"),
                {"r": APP_ROLE},
            ).scalar_one()
        return value

    password = make_url(test_db.app_url).password
    assert password is not None
    before = stored()
    assert verifier_matches(before, password)

    cfg = Config(os.path.join(API_ROOT, "alembic.ini"))
    cfg.attributes["database_url"] = test_db.owner_url
    cfg.attributes["app_database_url"] = test_db.app_url
    command.upgrade(cfg, "head")
    assert stored() == before  # matching verifier: no ALTER ROLE issued
