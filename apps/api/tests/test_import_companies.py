"""Company import script, with a FICTIONAL fixture (tests/fixtures)."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.db.session import Database
from app.scripts.import_companies import import_companies
from tests.helpers import register, setup_owner, unique_email

FIXTURE = Path(__file__).parent / "fixtures" / "companies_fictional.json"


def entries() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def counts(owner_engine: Engine) -> dict[str, int]:
    with owner_engine.connect() as conn:
        return {
            t: conn.execute(text(f"select count(*) from {t}")).scalar_one()
            for t in (
                "company",
                "contact",
                "source",
                "source_subscription",
                "user_company",
            )
        }


def test_import_is_idempotent_and_splits_shared_and_private(
    app: FastAPI, database: Database, owner_engine: Engine
) -> None:
    owner = TestClient(app)
    email = unique_email("importer")
    setup_owner(owner, email)

    stats = import_companies(database, entries(), user_email=email)
    assert stats["companies_created"] == 4
    assert stats["entries_invalid"] == 1  # entry without a name
    assert stats["contacts_created"] == 2
    assert stats["contacts_skipped"] == 1  # neither name nor email
    assert stats["sources"] == 3  # verified greenhouse, ashby, lever only
    assert stats["subscriptions_created"] == 3
    first = counts(owner_engine)
    assert first == {
        "company": 4,
        "contact": 2,
        "source": 3,
        "source_subscription": 3,
        "user_company": 2,
    }

    again = import_companies(database, entries(), user_email=email)
    assert again["companies_created"] == 0 and again["companies_updated"] == 4
    assert again["contacts_created"] == 0 and again["contacts_updated"] == 2
    assert again["subscriptions_created"] == 0
    assert counts(owner_engine) == first

    with owner_engine.connect() as conn:
        company = (
            conn.execute(text("select * from company where name = 'Examplecorp'"))
            .mappings()
            .one()
        )
        sources = conn.execute(
            text("select source_type, board_token, health, company_id from source")
        ).all()
        contact = (
            conn.execute(text("select * from contact where email is not null"))
            .mappings()
            .one()
        )
    assert company["owner_user_id"] is None  # shared catalog
    assert company["is_startup"] is True
    assert company["domain"] == "examplecorp.test"
    assert company["ats_type"] == "greenhouse" and company["ats_verified"] is True
    assert company["provenance"]["sources"] == ["https://www.examplecorp.test/about"]
    assert {(s.source_type, s.board_token, s.health) for s in sources} == {
        ("greenhouse", "examplecorp", "unknown"),
        ("ashby", "fictionalabs", "unknown"),
        ("lever", "unknownats", "unsupported"),
    }
    assert all(s.company_id is not None for s in sources)
    assert contact["kind"] == "generic_email"
    assert contact["verification"] == "verified"
    assert contact["confidence"] == "high"
    assert contact["verified_at"] is not None

    # Visible through the API for the importing user.
    listed = owner.get("/api/v1/companies", params={"is_startup": True}).json()
    assert len(listed["items"]) == 4
    detail = owner.get(f"/api/v1/companies/{company['id']}").json()
    assert len(detail["contacts"]) == 2
    assert detail["fit_reason"] == "Fictional reason: small Python team."
    assert len(owner.get("/api/v1/sources").json()["items"]) == 3


def test_imported_contacts_are_private_to_the_user(
    app: FastAPI, database: Database
) -> None:
    a, b = TestClient(app), TestClient(app)
    a_email = unique_email("a")
    setup_owner(a, a_email)
    register(b)
    import_companies(database, entries(), user_email=a_email)

    company = b.get("/api/v1/companies", params={"q": "Examplecorp"}).json()["items"][0]
    detail = b.get(f"/api/v1/companies/{company['id']}").json()
    assert detail["contacts"] == []  # shared company, but contacts are A's only
    assert detail["fit_reason"] is None
    assert b.get("/api/v1/contacts").json()["items"] == []
    assert b.get("/api/v1/sources").json()["items"] == []


def test_dry_run_writes_nothing(
    app: FastAPI, database: Database, owner_engine: Engine
) -> None:
    email = unique_email("dry")
    setup_owner(TestClient(app), email)
    stats = import_companies(database, entries(), user_email=email, dry_run=True)
    assert stats["companies_created"] == 4
    assert counts(owner_engine)["company"] == 0


def test_unknown_user_is_refused(database: Database) -> None:
    with pytest.raises(LookupError):
        import_companies(database, entries(), user_email="nobody@example.test")


def test_cli_entry_point_requires_user(capsys: pytest.CaptureFixture[str]) -> None:
    from app.scripts.import_companies import main

    with pytest.raises(SystemExit):
        main([str(FIXTURE)])  # --user-email missing
