"""Company, user_company and contact persistence.

``CompanyRepo`` is bound to one user: catalog reads are limited to shared rows
plus the user's own (RLS ``company_visibility`` enforces the same rule) and
private rows always filter by ``user_id`` (owner RLS underneath).
Module-level functions operate on shared catalog rows only and are used by
background sync and the import script.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.query import contains_pattern
from app.modules.companies.models import Company, Contact, UserCompany
from app.modules.jobs.models import Job


@dataclass(frozen=True)
class CompanyFilters:
    q: str | None = None
    is_startup: bool | None = None
    city: str | None = None
    sector: str | None = None
    has_open_roles: bool | None = None
    watching: bool | None = None
    sort: str = "name"


@dataclass(frozen=True)
class CompanyRow:
    company: Company
    open_jobs_count: int
    user_state: UserCompany | None


def find_shared_by_domain(db: Session, domain: str) -> Company | None:
    return db.scalar(
        select(Company).where(Company.owner_user_id.is_(None), Company.domain == domain)
    )


def find_shared_by_name_norm(db: Session, name_norm: str) -> Company | None:
    return db.scalar(
        select(Company)
        .where(Company.owner_user_id.is_(None), Company.name_norm == name_norm)
        .order_by(Company.created_at)
        .limit(1)
    )


def add_company(db: Session, company: Company) -> Company:
    db.add(company)
    db.flush()
    return company


class CompanyRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    # ------------------------------------------------------------ companies

    def _visible(self) -> ColumnElement[bool]:
        return or_(
            Company.owner_user_id.is_(None), Company.owner_user_id == self.user_id
        )

    def _open_jobs(self) -> ColumnElement[int]:
        return (
            select(func.count(Job.id))
            .where(
                Job.company_id == Company.id,
                Job.status == "open",
                or_(Job.owner_user_id.is_(None), Job.owner_user_id == self.user_id),
            )
            .correlate(Company)
            .scalar_subquery()
        )

    def _base(self) -> Select[Company, int, UserCompany]:
        open_jobs = self._open_jobs().label("open_jobs_count")
        return (
            select(Company, open_jobs, UserCompany)
            .outerjoin(
                UserCompany,
                and_(
                    UserCompany.company_id == Company.id,
                    UserCompany.user_id == self.user_id,
                ),
            )
            .where(self._visible())
        )

    def get(self, company_id: uuid.UUID) -> Company | None:
        return self.db.scalar(
            select(Company).where(Company.id == company_id, self._visible())
        )

    def get_row(self, company_id: uuid.UUID) -> CompanyRow | None:
        row = self.db.execute(self._base().where(Company.id == company_id)).first()
        if row is None:
            return None
        return CompanyRow(row[0], int(row[1] or 0), row[2])

    def list_rows(
        self, filters: CompanyFilters, *, offset: int, limit: int
    ) -> list[CompanyRow]:
        stmt = self._base()
        open_jobs = self._open_jobs()
        if filters.q:
            pattern = contains_pattern(filters.q)
            stmt = stmt.where(
                or_(
                    Company.name.ilike(pattern, escape="\\"),
                    Company.description.ilike(pattern, escape="\\"),
                    Company.sector.ilike(pattern, escape="\\"),
                )
            )
        if filters.is_startup is not None:
            stmt = stmt.where(Company.is_startup.is_(filters.is_startup))
        if filters.city:
            stmt = stmt.where(
                Company.city.ilike(contains_pattern(filters.city), escape="\\")
            )
        if filters.sector:
            stmt = stmt.where(
                Company.sector.ilike(contains_pattern(filters.sector), escape="\\")
            )
        if filters.has_open_roles is not None:
            stmt = stmt.where(
                open_jobs > 0 if filters.has_open_roles else open_jobs == 0
            )
        if filters.watching is not None:
            if filters.watching:
                stmt = stmt.where(UserCompany.watching.is_(True))
            else:
                stmt = stmt.where(
                    or_(UserCompany.id.is_(None), UserCompany.watching.is_(False))
                )
        if filters.sort == "open_jobs":
            stmt = stmt.order_by(open_jobs.desc(), Company.name_norm, Company.id)
        elif filters.sort == "recent":
            stmt = stmt.order_by(Company.created_at.desc(), Company.id)
        else:
            stmt = stmt.order_by(Company.name_norm, Company.id)
        rows = self.db.execute(stmt.offset(offset).limit(limit)).all()
        return [CompanyRow(r[0], int(r[1] or 0), r[2]) for r in rows]

    def add_private(self, company: Company) -> Company:
        company.owner_user_id = self.user_id
        self.db.add(company)
        self.db.flush()
        return company

    # --------------------------------------------------------- user_company

    def get_user_company(self, company_id: uuid.UUID) -> UserCompany | None:
        return self.db.scalar(
            select(UserCompany).where(
                UserCompany.user_id == self.user_id,
                UserCompany.company_id == company_id,
            )
        )

    def add_user_company(self, company_id: uuid.UUID) -> UserCompany:
        state = UserCompany(user_id=self.user_id, company_id=company_id)
        self.db.add(state)
        self.db.flush()
        return state

    # -------------------------------------------------------------- contacts

    def get_contact(self, contact_id: uuid.UUID) -> Contact | None:
        return self.db.scalar(
            select(Contact).where(
                Contact.user_id == self.user_id, Contact.id == contact_id
            )
        )

    def list_contacts(
        self, *, company_id: uuid.UUID | None, offset: int, limit: int
    ) -> Sequence[Contact]:
        stmt = select(Contact).where(Contact.user_id == self.user_id)
        if company_id is not None:
            stmt = stmt.where(Contact.company_id == company_id)
        stmt = stmt.order_by(Contact.created_at, Contact.id).offset(offset).limit(limit)
        return self.db.scalars(stmt).all()

    def find_contact(
        self,
        *,
        company_id: uuid.UUID,
        email: str | None,
        name: str | None,
        role: str | None,
    ) -> Contact | None:
        stmt = select(Contact).where(
            Contact.user_id == self.user_id, Contact.company_id == company_id
        )
        if email:
            stmt = stmt.where(func.lower(Contact.email) == email.lower())
        else:
            stmt = stmt.where(
                Contact.email.is_(None),
                Contact.name.is_not_distinct_from(name),
                Contact.role.is_not_distinct_from(role),
            )
        return self.db.scalar(stmt.limit(1))

    def add_contact(self, contact: Contact) -> Contact:
        contact.user_id = self.user_id
        self.db.add(contact)
        self.db.flush()
        return contact

    def delete_contact(self, contact: Contact) -> None:
        self.db.delete(contact)
        self.db.flush()
