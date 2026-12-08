"""Import a curated company list (e.g. Irish startups) into the catalog.

Usage (from ``apps/api``)::

    uv run python -m app.scripts.import_companies <file.json> --user-email <email>
        [--dry-run] [--no-subscribe] [--default-country <country>]

Input: a JSON array of company objects (format of the private research file
``private/startups_ie.json``): ``name``, ``website``, ``description``,
``sector``, ``city``, ``careers_url``, ``linkedin_company_url``,
``tech_hints``, ``sources``, ``ats {type, token, endpoint_verified}``,
``contacts [{kind, name, role, email, source_url, verified_at, confidence}]``,
``why_relevant``, ...

- Companies go to the **shared** catalog with ``is_startup = true`` (public,
  company-level facts only). Matching: website domain, then normalised name.
- Contacts are third-party personal data: they go to the **private** contact
  table of the given user only, with provenance (source URL, verified_at).
- ``why_relevant`` is user-specific and goes to the private ``user_company``.
- A greenhouse/ashby/lever source is created (and subscribed for the user
  unless ``--no-subscribe``) only when the ATS endpoint was verified.
- Idempotent: re-running updates rows in place and creates no duplicates.
- Uses the runtime role (``APP_DATABASE_URL``) with the user's RLS context.
  Prints counts only, never the imported data.
"""

import argparse
import json
import re
import sys
import uuid
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.db.session import Database
from app.modules.companies import service as companies
from app.modules.companies.models import ATS_TYPES, Company, Contact
from app.modules.companies.repo import CompanyRepo
from app.modules.identity import repo as identity_repo
from app.modules.sources import service as sources
from app.modules.sources.repo import SourceRepo

BOARD_SOURCE_TYPES = {"greenhouse", "ashby", "lever"}
TOKEN_RE = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")
URL_RE = re.compile(r"^https?://\S+$")
EMAIL_RE = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")


def _url(value: str | None) -> str | None:
    if value and URL_RE.match(value.strip()) and len(value) <= 2000:
        return value.strip()
    return None


class AtsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str | None = None
    token: str | None = None
    endpoint_verified: bool = False


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str | None = None
    name: str | None = None
    role: str | None = None
    email: str | None = None
    public_profile_url: str | None = None
    source_url: str | None = None
    verified_at: datetime | None = None
    confidence: str | None = None
    verification: str | None = None

    @field_validator("verified_at", mode="before")
    @classmethod
    def parse_date(cls, value: object) -> object:
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            d = date.fromisoformat(value)
            return datetime(d.year, d.month, d.day, tzinfo=UTC)
        return value


class CompanyIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=300)
    website: str | None = None
    description: str | None = None
    sector: str | None = None
    city: str | None = None
    country: str | None = None
    founded: int | None = None
    size_hint: str | None = None
    stage_or_funding: str | None = None
    tech_hints: list[str] = []
    careers_url: str | None = None
    linkedin_company_url: str | None = None
    ats: AtsIn | None = None
    contacts: list[ContactIn] = []
    why_relevant: str | None = None
    junior_friendly_signal: str | None = None
    sources: list[str] = []


def _set_if(company: Company, field: str, value: Any) -> None:
    if value is not None and value != "":
        setattr(company, field, value)


def _upsert_company(
    db: Session, entry: CompanyIn, default_country: str | None, stats: Counter[str]
) -> Company:
    website = _url(entry.website)
    company = companies.find_shared_company(db, name=entry.name, website=website)
    if company is None:
        company = companies.new_shared_company(db, name=entry.name, website=website)
        stats["companies_created"] += 1
    else:
        stats["companies_updated"] += 1
    company.name = entry.name.strip()[:300]
    domain = companies.domain_from_url(website)
    if website:
        company.website = website
    if domain and company.domain != domain:
        taken = db.scalar(
            select(Company.id).where(
                Company.owner_user_id.is_(None),
                Company.domain == domain,
                Company.id != company.id,
            )
        )
        if taken is None:
            company.domain = domain
    _set_if(company, "description", entry.description)
    _set_if(company, "sector", entry.sector and entry.sector[:200])
    _set_if(company, "city", entry.city and entry.city[:200])
    _set_if(company, "country", (entry.country or default_country or None))
    _set_if(company, "careers_url", _url(entry.careers_url))
    _set_if(company, "linkedin_company_url", _url(entry.linkedin_company_url))
    _set_if(company, "founded_year", entry.founded)
    _set_if(company, "size_hint", entry.size_hint and entry.size_hint[:100])
    _set_if(company, "stage", entry.stage_or_funding and entry.stage_or_funding[:200])
    if entry.tech_hints:
        company.tech_tags = [t[:100] for t in entry.tech_hints][:100]
    company.is_startup = True
    if entry.ats is not None and entry.ats.type:
        ats_type = entry.ats.type if entry.ats.type in ATS_TYPES else "other"
        company.ats_type = ats_type
        token = entry.ats.token
        company.ats_token = token if token and TOKEN_RE.match(token) else None
        company.ats_verified = bool(entry.ats.endpoint_verified)
    previous = company.provenance or {}
    known = [u for u in previous.get("sources", []) if isinstance(u, str)]
    incoming = [u for u in (_url(s) for s in entry.sources) if u]
    company.provenance = {
        **previous,
        "sources": list(dict.fromkeys(known + incoming)),
        "imported_at": utcnow().isoformat(),
        "origin": "companies_import",
    }
    company.updated_at = utcnow()
    db.flush()
    return company


def _contact_fields(item: ContactIn) -> dict[str, Any] | None:
    email = item.email.strip() if item.email else None
    if email and not EMAIL_RE.match(email):
        email = None
    name = item.name.strip()[:300] if item.name else None
    if not name and not email:
        return None
    kind = item.kind if item.kind in {"generic_email", "person"} else None
    kind = kind or ("person" if name else "generic_email")
    source_url = _url(item.source_url)
    verification = item.verification
    if verification not in {"verified", "unverified", "inferred"}:
        verification = (
            "verified" if source_url and item.verified_at is not None else "unverified"
        )
    confidence = item.confidence.lower() if item.confidence else None
    return {
        "kind": kind,
        "name": name,
        "role": item.role.strip()[:300] if item.role else None,
        "email": email,
        "profile_url": _url(item.public_profile_url),
        "verification": verification,
        "confidence": confidence if confidence in {"high", "medium", "low"} else None,
        "source_url": source_url,
        "verified_at": item.verified_at,
    }


def _upsert_contacts(
    repo: CompanyRepo, company: Company, entry: CompanyIn, stats: Counter[str]
) -> None:
    for item in entry.contacts:
        fields = _contact_fields(item)
        if fields is None:
            stats["contacts_skipped"] += 1
            continue
        existing = repo.find_contact(
            company_id=company.id,
            email=fields["email"],
            name=fields["name"],
            role=fields["role"],
        )
        if existing is None:
            repo.add_contact(Contact(company_id=company.id, **fields))
            stats["contacts_created"] += 1
        else:
            for key, value in fields.items():
                setattr(existing, key, value)
            existing.updated_at = utcnow()
            stats["contacts_updated"] += 1
    repo.db.flush()


def _upsert_user_company(repo: CompanyRepo, company: Company, entry: CompanyIn) -> None:
    parts = [p.strip() for p in (entry.why_relevant, entry.junior_friendly_signal) if p]
    if not parts:
        return
    state = repo.get_user_company(company.id) or repo.add_user_company(company.id)
    state.fit_reason = "\n".join(parts)
    state.updated_at = utcnow()
    repo.db.flush()


def _upsert_source(
    db: Session,
    user_id: uuid.UUID,
    company: Company,
    entry: CompanyIn,
    *,
    subscribe: bool,
    interval_hours: int,
    stats: Counter[str],
) -> None:
    ats = entry.ats
    if (
        ats is None
        or not ats.endpoint_verified
        or ats.type not in BOARD_SOURCE_TYPES
        or not ats.token
        or not TOKEN_RE.match(ats.token)
    ):
        return
    source = sources.get_or_create_source(
        db,
        source_type=ats.type,
        board_token=ats.token,
        name=company.name,
        company_id=company.id,
    )
    if source.company_id is None:
        source.company_id = company.id
    stats["sources"] += 1
    if not subscribe:
        return
    repo = SourceRepo(db, user_id)
    if repo.get_subscription_any(source.id) is None:
        repo.add_subscription(source.id, interval_hours=interval_hours)
        stats["subscriptions_created"] += 1


def import_companies(
    database: Database,
    entries: list[dict[str, Any]],
    *,
    user_email: str,
    subscribe: bool = True,
    dry_run: bool = False,
    default_country: str | None = None,
    interval_hours: int = 6,
) -> Counter[str]:
    stats: Counter[str] = Counter()
    with database.session() as db:
        credentials = identity_repo.lookup_credentials(db, user_email.strip().lower())
        if credentials is None:
            raise LookupError("No user with that email.")
        user_id = credentials.user_id
    for index, raw in enumerate(entries):
        try:
            entry = CompanyIn.model_validate(raw)
        except ValidationError:
            stats["entries_invalid"] += 1
            print(f"entry {index}: invalid, skipped", file=sys.stderr)
            continue
        with database.session(user_id=user_id) as db:
            try:
                company = _upsert_company(db, entry, default_country, stats)
                repo = CompanyRepo(db, user_id)
                _upsert_contacts(repo, company, entry, stats)
                _upsert_user_company(repo, company, entry)
                _upsert_source(
                    db,
                    user_id,
                    company,
                    entry,
                    subscribe=subscribe,
                    interval_hours=interval_hours,
                    stats=stats,
                )
                if dry_run:
                    db.rollback()
                else:
                    db.commit()
            except Exception as exc:
                db.rollback()
                stats["entries_failed"] += 1
                print(
                    f"entry {index}: failed ({type(exc).__name__}), rolled back",
                    file=sys.stderr,
                )
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path)
    parser.add_argument("--user-email", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-subscribe", action="store_true")
    parser.add_argument("--default-country", default=None)
    args = parser.parse_args(argv)

    settings = Settings()
    if not settings.app_database_url:
        print("APP_DATABASE_URL is not set.", file=sys.stderr)
        return 2
    try:
        entries = json.loads(args.path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read {args.path}: {type(exc).__name__}", file=sys.stderr)
        return 2
    if not isinstance(entries, list):
        print("Expected a JSON array of companies.", file=sys.stderr)
        return 2

    database = Database(settings.app_database_url)
    try:
        stats = import_companies(
            database,
            entries,
            user_email=args.user_email,
            subscribe=not args.no_subscribe,
            dry_run=args.dry_run,
            default_country=args.default_country,
            interval_hours=settings.default_sync_interval_hours,
        )
    except LookupError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        database.dispose()
    print(json.dumps({"dry_run": args.dry_run, **dict(sorted(stats.items()))}))
    return 1 if stats["entries_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
