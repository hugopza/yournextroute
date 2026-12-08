import uuid
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.query import decode_offset_cursor, encode_offset_cursor, normalize_name
from app.modules.companies import repo as catalog
from app.modules.companies.models import Company, Contact, UserCompany
from app.modules.companies.repo import CompanyFilters, CompanyRepo, CompanyRow
from app.modules.companies.schemas import (
    CompanyCreate,
    CompanyDetail,
    CompanyOut,
    CompanyPage,
    ContactCreate,
    ContactOut,
    ContactPage,
    ContactUpdate,
    UserCompanyOut,
    UserCompanyUpdate,
)


class CompanyNotFoundError(LookupError):
    pass


class ContactNotFoundError(LookupError):
    pass


class ContactConflictError(ValueError):
    pass


def domain_from_url(url: str | None) -> str | None:
    """``https://www.example.test/about`` -> ``example.test``."""
    if not url:
        return None
    try:
        host = urlsplit(url.strip()).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().rstrip(".")
    return host.removeprefix("www.") or None


# ------------------------------------------------------------ catalog (shared)


def get_or_create_shared_company(db: Session, name: str) -> Company:
    """Find a shared company by normalised name or create a minimal one."""
    name_norm = normalize_name(name)
    existing = catalog.find_shared_by_name_norm(db, name_norm)
    if existing is not None:
        return existing
    return catalog.add_company(
        db, Company(name=name[:300], name_norm=name_norm, provenance={})
    )


def find_shared_company(
    db: Session, *, name: str, website: str | None
) -> Company | None:
    domain = domain_from_url(website)
    if domain:
        by_domain = catalog.find_shared_by_domain(db, domain)
        if by_domain is not None:
            return by_domain
    return catalog.find_shared_by_name_norm(db, normalize_name(name))


def new_shared_company(db: Session, *, name: str, website: str | None) -> Company:
    return catalog.add_company(
        db,
        Company(
            name=name[:300],
            name_norm=normalize_name(name),
            website=website,
            domain=domain_from_url(website),
            provenance={},
        ),
    )


# ------------------------------------------------------------- user-facing


def _to_out(row: CompanyRow) -> CompanyOut:
    c = row.company
    return CompanyOut(
        id=c.id,
        name=c.name,
        website=c.website,
        domain=c.domain,
        description=c.description,
        sector=c.sector,
        city=c.city,
        country=c.country,
        careers_url=c.careers_url,
        linkedin_company_url=c.linkedin_company_url,
        ats_type=c.ats_type,
        ats_verified=c.ats_verified,
        is_startup=c.is_startup,
        founded_year=c.founded_year,
        size_hint=c.size_hint,
        stage=c.stage,
        tech_tags=list(c.tech_tags or []),
        is_private=c.owner_user_id is not None,
        open_jobs_count=row.open_jobs_count,
        watching=bool(row.user_state and row.user_state.watching),
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def list_companies(
    repo: CompanyRepo, filters: CompanyFilters, *, cursor: str | None, limit: int
) -> CompanyPage:
    offset = decode_offset_cursor(cursor)
    rows = repo.list_rows(filters, offset=offset, limit=limit + 1)
    has_more = len(rows) > limit
    return CompanyPage(
        items=[_to_out(r) for r in rows[:limit]],
        next_cursor=encode_offset_cursor(offset + limit) if has_more else None,
    )


def get_company(repo: CompanyRepo, company_id: uuid.UUID) -> CompanyDetail:
    row = repo.get_row(company_id)
    if row is None:
        raise CompanyNotFoundError(str(company_id))
    contacts = repo.list_contacts(company_id=company_id, offset=0, limit=500)
    provenance = row.company.provenance or {}
    urls = provenance.get("sources")
    return CompanyDetail(
        **_to_out(row).model_dump(),
        provenance_urls=[u for u in urls if isinstance(u, str)]
        if isinstance(urls, list)
        else [],
        notes=row.user_state.notes if row.user_state else None,
        fit_reason=row.user_state.fit_reason if row.user_state else None,
        contacts=[ContactOut.model_validate(c) for c in contacts],
    )


def create_private_company(repo: CompanyRepo, body: CompanyCreate) -> CompanyDetail:
    company = repo.add_private(
        Company(
            name=body.name,
            name_norm=normalize_name(body.name),
            website=body.website,
            domain=domain_from_url(body.website),
            description=body.description,
            sector=body.sector,
            city=body.city,
            country=body.country,
            careers_url=body.careers_url,
            linkedin_company_url=body.linkedin_company_url,
            is_startup=body.is_startup,
            provenance={"origin": "manual"},
        )
    )
    return get_company(repo, company.id)


def _user_company_out(state: UserCompany) -> UserCompanyOut:
    return UserCompanyOut(
        company_id=state.company_id,
        watching=state.watching,
        notes=state.notes,
        fit_reason=state.fit_reason,
        updated_at=state.updated_at,
    )


def get_or_create_user_company(repo: CompanyRepo, company_id: uuid.UUID) -> UserCompany:
    if repo.get(company_id) is None:
        raise CompanyNotFoundError(str(company_id))
    return repo.get_user_company(company_id) or repo.add_user_company(company_id)


def update_user_company(
    repo: CompanyRepo, company_id: uuid.UUID, body: UserCompanyUpdate
) -> UserCompanyOut:
    state = get_or_create_user_company(repo, company_id)
    fields = body.model_fields_set
    if "watching" in fields and body.watching is not None:
        state.watching = body.watching
    if "notes" in fields:
        state.notes = body.notes
    state.updated_at = utcnow()
    repo.db.flush()
    return _user_company_out(state)


# ----------------------------------------------------------------- contacts


def list_contacts(
    repo: CompanyRepo, *, company_id: uuid.UUID | None, cursor: str | None, limit: int
) -> ContactPage:
    offset = decode_offset_cursor(cursor)
    rows = list(
        repo.list_contacts(company_id=company_id, offset=offset, limit=limit + 1)
    )
    has_more = len(rows) > limit
    return ContactPage(
        items=[ContactOut.model_validate(c) for c in rows[:limit]],
        next_cursor=encode_offset_cursor(offset + limit) if has_more else None,
    )


def get_contact(repo: CompanyRepo, contact_id: uuid.UUID) -> ContactOut:
    contact = repo.get_contact(contact_id)
    if contact is None:
        raise ContactNotFoundError(str(contact_id))
    return ContactOut.model_validate(contact)


def _check_contact(contact: Contact) -> None:
    if contact.name is None and contact.email is None:
        raise ContactConflictError("A contact needs a name or an email.")


def create_contact(repo: CompanyRepo, body: ContactCreate) -> ContactOut:
    if repo.get(body.company_id) is None:
        raise CompanyNotFoundError(str(body.company_id))
    contact = Contact(**body.model_dump())
    _check_contact(contact)
    try:
        with repo.db.begin_nested():
            repo.add_contact(contact)
    except IntegrityError as exc:
        raise ContactConflictError(
            "A contact with this email already exists for this company."
        ) from exc
    return ContactOut.model_validate(contact)


def update_contact(
    repo: CompanyRepo, contact_id: uuid.UUID, body: ContactUpdate
) -> ContactOut:
    contact = repo.get_contact(contact_id)
    if contact is None:
        raise ContactNotFoundError(str(contact_id))
    for field in body.model_fields_set:
        value = getattr(body, field)
        if field in {"kind", "verification"} and value is None:
            continue  # required columns: null means "unchanged"
        setattr(contact, field, value)
    _check_contact(contact)
    contact.updated_at = utcnow()
    try:
        with repo.db.begin_nested():
            repo.db.flush()
    except IntegrityError as exc:
        raise ContactConflictError(
            "A contact with this email already exists for this company."
        ) from exc
    return ContactOut.model_validate(contact)


def delete_contact(repo: CompanyRepo, contact_id: uuid.UUID) -> None:
    contact = repo.get_contact(contact_id)
    if contact is None:
        raise ContactNotFoundError(str(contact_id))
    repo.delete_contact(contact)
