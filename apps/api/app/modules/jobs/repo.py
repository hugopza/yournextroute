"""Job reads and per-user job state, bound to one user.

Catalog reads are limited to shared rows plus the user's own
(``job_visibility`` RLS enforces the same); ``user_job`` always filters by
``user_id`` (owner RLS underneath).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Row, Select, and_, exists, or_, select
from sqlalchemy.orm import Session

from app.core.query import contains_pattern
from app.modules.companies.models import Company
from app.modules.jobs.models import Job, JobSource, UserJob
from app.modules.sources.models import Source


@dataclass(frozen=True)
class JobFilters:
    q: str | None = None
    company_id: uuid.UUID | None = None
    company: str | None = None
    location: str | None = None
    workplace: str | None = None
    seniority: str | None = None
    status: str | None = None
    state: str | None = None
    include_dismissed: bool = False
    source_id: uuid.UUID | None = None
    sort: str = "newest"


class JobRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    def _visible(self) -> ColumnElement[bool]:
        return or_(Job.owner_user_id.is_(None), Job.owner_user_id == self.user_id)

    def _base(self) -> Select[Job, UserJob]:
        return (
            select(Job, UserJob)
            .outerjoin(
                UserJob,
                and_(UserJob.job_id == Job.id, UserJob.user_id == self.user_id),
            )
            .where(self._visible())
        )

    def get_row(self, job_id: uuid.UUID) -> Row[Job, UserJob] | None:
        return self.db.execute(self._base().where(Job.id == job_id)).first()

    def exists(self, job_id: uuid.UUID) -> bool:
        return (
            self.db.scalar(select(Job.id).where(Job.id == job_id, self._visible()))
            is not None
        )

    def list_rows(
        self, filters: JobFilters, *, offset: int, limit: int | None
    ) -> Sequence[Row[Job, UserJob]]:
        stmt = self._base()
        if filters.q:
            pattern = contains_pattern(filters.q)
            stmt = stmt.where(
                or_(
                    Job.title.ilike(pattern, escape="\\"),
                    Job.company_name.ilike(pattern, escape="\\"),
                    Job.description_text.ilike(pattern, escape="\\"),
                )
            )
        if filters.company_id is not None:
            stmt = stmt.where(Job.company_id == filters.company_id)
        if filters.company:
            pattern = contains_pattern(filters.company)
            company_match = exists().where(
                Company.id == Job.company_id, Company.name.ilike(pattern, escape="\\")
            )
            stmt = stmt.where(
                or_(Job.company_name.ilike(pattern, escape="\\"), company_match)
            )
        if filters.location:
            pattern = contains_pattern(filters.location)
            stmt = stmt.where(
                or_(
                    Job.location_raw.ilike(pattern, escape="\\"),
                    Job.city.ilike(pattern, escape="\\"),
                    Job.country.ilike(pattern, escape="\\"),
                )
            )
        if filters.workplace:
            stmt = stmt.where(Job.workplace == filters.workplace)
        if filters.seniority:
            stmt = stmt.where(Job.seniority == filters.seniority)
        if filters.status:
            stmt = stmt.where(Job.status == filters.status)
        if filters.state == "new":
            stmt = stmt.where(or_(UserJob.id.is_(None), UserJob.state == "new"))
        elif filters.state:
            stmt = stmt.where(UserJob.state == filters.state)
        elif not filters.include_dismissed:
            stmt = stmt.where(or_(UserJob.id.is_(None), UserJob.state != "dismissed"))
        if filters.source_id is not None:
            stmt = stmt.where(
                exists().where(
                    JobSource.job_id == Job.id,
                    JobSource.source_id == filters.source_id,
                )
            )
        orders: dict[str, tuple[ColumnElement[Any], ...]] = {
            "oldest": (Job.first_seen_at.asc(), Job.id.asc()),
            "posted": (Job.posted_at.desc().nulls_last(), Job.id.desc()),
            "last_seen": (Job.last_seen_at.desc(), Job.id.desc()),
            "title": (Job.title.asc(), Job.id.asc()),
            "company": (
                Job.company_name.asc().nulls_last(),
                Job.title.asc(),
                Job.id.asc(),
            ),
        }
        order = orders.get(filters.sort, (Job.first_seen_at.desc(), Job.id.desc()))
        return self.db.execute(
            stmt.order_by(*order).offset(offset).limit(limit)
        ).all()  # limit=None: every row

    def provenance(self, job_id: uuid.UUID) -> Sequence[Row[JobSource, Source]]:
        return self.db.execute(
            select(JobSource, Source)
            .join(Source, Source.id == JobSource.source_id)
            .where(JobSource.job_id == job_id)
            .order_by(JobSource.first_seen_at)
        ).all()

    def get_user_job(self, job_id: uuid.UUID) -> UserJob | None:
        return self.db.scalar(
            select(UserJob).where(
                UserJob.user_id == self.user_id, UserJob.job_id == job_id
            )
        )

    def add_user_job(self, job_id: uuid.UUID) -> UserJob:
        state = UserJob(user_id=self.user_id, job_id=job_id, state="new")
        self.db.add(state)
        self.db.flush()
        return state
