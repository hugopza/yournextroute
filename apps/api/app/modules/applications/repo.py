"""Application persistence, bound to one user.

Every query filters by ``user_id`` (owner RLS underneath). Catalog reads
(company, job) are limited to shared rows plus the user's own.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Row,
    Select,
    and_,
    case,
    exists,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.core.query import contains_pattern
from app.modules.applications.models import (
    TERMINAL_STATUSES,
    Application,
    ApplicationContact,
    ApplicationEvent,
    FollowUpTask,
)
from app.modules.companies.models import Company, Contact
from app.modules.jobs.models import Job


@dataclass(frozen=True)
class ApplicationFilters:
    statuses: tuple[str, ...] = ()
    kind: str | None = None
    company_id: uuid.UUID | None = None
    channel: str | None = None
    has_open_follow_up: bool | None = None
    q: str | None = None
    sort: str = "last_activity"


@dataclass
class ApplicationRow:
    application: Application
    company: Company
    job: Job | None
    contacts_count: int
    open_follow_up: FollowUpTask | None = field(default=None)


class ApplicationRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    # ------------------------------------------------------------- catalog

    def visible_company(self, company_id: uuid.UUID) -> Company | None:
        return self.db.scalar(
            select(Company).where(
                Company.id == company_id,
                or_(
                    Company.owner_user_id.is_(None),
                    Company.owner_user_id == self.user_id,
                ),
            )
        )

    def visible_job(self, job_id: uuid.UUID) -> Job | None:
        return self.db.scalar(
            select(Job).where(
                Job.id == job_id,
                or_(Job.owner_user_id.is_(None), Job.owner_user_id == self.user_id),
            )
        )

    def get_contact(self, contact_id: uuid.UUID) -> Contact | None:
        return self.db.scalar(
            select(Contact).where(
                Contact.user_id == self.user_id, Contact.id == contact_id
            )
        )

    # -------------------------------------------------------- applications

    def get(
        self, application_id: uuid.UUID, *, lock: bool = False
    ) -> Application | None:
        stmt = select(Application).where(
            Application.user_id == self.user_id, Application.id == application_id
        )
        if lock:
            # Lock, then re-read: never decide on a stale identity-map copy.
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def active_for_job(self, job_id: uuid.UUID) -> Application | None:
        return self.db.scalar(
            select(Application).where(
                Application.user_id == self.user_id,
                Application.job_id == job_id,
                Application.status.not_in(TERMINAL_STATUSES),
            )
        )

    def unsent_spontaneous_for_company(
        self, company_id: uuid.UUID
    ) -> Application | None:
        return self.db.scalar(
            select(Application)
            .where(
                Application.user_id == self.user_id,
                Application.company_id == company_id,
                Application.kind == "spontaneous",
                Application.status.in_(("saved", "preparing")),
            )
            .order_by(Application.created_at.desc())
            .limit(1)
        )

    def count_active_at_company(
        self, company_id: uuid.UUID, *, exclude: uuid.UUID
    ) -> int:
        return int(
            self.db.scalar(
                select(func.count(Application.id)).where(
                    Application.user_id == self.user_id,
                    Application.company_id == company_id,
                    Application.id != exclude,
                    Application.status.not_in(TERMINAL_STATUSES),
                )
            )
            or 0
        )

    def add(self, application: Application) -> Application:
        application.user_id = self.user_id
        self.db.add(application)
        self.db.flush()
        return application

    def _contacts_count(self) -> ColumnElement[int]:
        return (
            select(func.count(ApplicationContact.id))
            .where(
                ApplicationContact.user_id == self.user_id,
                ApplicationContact.application_id == Application.id,
            )
            .correlate(Application)
            .scalar_subquery()
        )

    def _has_open_follow_up(self) -> ColumnElement[bool]:
        return exists().where(
            FollowUpTask.user_id == self.user_id,
            FollowUpTask.application_id == Application.id,
            FollowUpTask.status == "open",
        )

    def _base(self) -> Select[Application, Company, Job, int]:
        return (
            select(
                Application,
                Company,
                Job,
                self._contacts_count().label("contacts_count"),
            )
            .join(Company, Company.id == Application.company_id)
            .outerjoin(Job, Job.id == Application.job_id)
            .where(Application.user_id == self.user_id)
        )

    def _filtered(
        self, filters: ApplicationFilters
    ) -> Select[Application, Company, Job, int]:
        return self._apply_filters(self._base(), filters)

    def _apply_filters[*Ts](
        self, stmt: Select[*Ts], filters: ApplicationFilters
    ) -> Select[*Ts]:
        """``stmt`` must select from application joined to company and
        outer-joined to job."""
        if filters.statuses:
            stmt = stmt.where(Application.status.in_(filters.statuses))
        if filters.kind:
            stmt = stmt.where(Application.kind == filters.kind)
        if filters.company_id is not None:
            stmt = stmt.where(Application.company_id == filters.company_id)
        if filters.channel:
            stmt = stmt.where(Application.channels.contains([filters.channel]))
        if filters.has_open_follow_up is not None:
            has = self._has_open_follow_up()
            stmt = stmt.where(has if filters.has_open_follow_up else ~has)
        if filters.q:
            pattern = contains_pattern(filters.q)
            stmt = stmt.where(
                or_(
                    Company.name.ilike(pattern, escape="\\"),
                    Application.title.ilike(pattern, escape="\\"),
                    Application.notes.ilike(pattern, escape="\\"),
                    Job.title.ilike(pattern, escape="\\"),
                )
            )
        return stmt

    def _rows(self, rows: Sequence[Any]) -> list[ApplicationRow]:
        result = [ApplicationRow(r[0], r[1], r[2], int(r[3] or 0)) for r in rows]
        ids = [r.application.id for r in result]
        if ids:
            open_tasks = {
                t.application_id: t
                for t in self.db.scalars(
                    select(FollowUpTask).where(
                        FollowUpTask.user_id == self.user_id,
                        FollowUpTask.application_id.in_(ids),
                        FollowUpTask.status == "open",
                    )
                )
            }
            for r in result:
                r.open_follow_up = open_tasks.get(r.application.id)
        return result

    def list_rows(
        self, filters: ApplicationFilters, *, offset: int, limit: int
    ) -> list[ApplicationRow]:
        stmt = self._filtered(filters)
        orders: dict[str, tuple[ColumnElement[Any], ...]] = {
            "created": (Application.created_at.desc(), Application.id.desc()),
            "applied": (
                Application.applied_at.desc().nulls_last(),
                Application.id.desc(),
            ),
            "company": (Company.name.asc(), Application.id.asc()),
            "status": (
                Application.status.asc(),
                Application.last_activity_at.desc(),
                Application.id.desc(),
            ),
        }
        order = orders.get(
            filters.sort,
            (Application.last_activity_at.desc(), Application.id.desc()),
        )
        rows = self.db.execute(stmt.order_by(*order).offset(offset).limit(limit)).all()
        return self._rows(rows)

    def counts_by_status(self, filters: ApplicationFilters) -> dict[str, int]:
        stmt = (
            select(Application.status, func.count(Application.id))
            .join(Company, Company.id == Application.company_id)
            .outerjoin(Job, Job.id == Application.job_id)
            .where(Application.user_id == self.user_id)
        )
        stmt = self._apply_filters(stmt, filters).group_by(Application.status)
        return {status: int(n) for status, n in self.db.execute(stmt).all()}

    def get_row(self, application_id: uuid.UUID) -> ApplicationRow | None:
        row = self.db.execute(
            self._base().where(Application.id == application_id)
        ).first()
        if row is None:
            return None
        return self._rows([row])[0]

    def status_counts(self) -> dict[str, int]:
        return {
            status: int(n)
            for status, n in self.db.execute(
                select(Application.status, func.count(Application.id))
                .where(Application.user_id == self.user_id)
                .group_by(Application.status)
            ).all()
        }

    # -------------------------------------------------------------- events

    def events(self, application_id: uuid.UUID) -> list[ApplicationEvent]:
        """All events of an application in projection order."""
        return list(
            self.db.scalars(
                select(ApplicationEvent)
                .where(
                    ApplicationEvent.user_id == self.user_id,
                    ApplicationEvent.application_id == application_id,
                )
                .order_by(
                    ApplicationEvent.occurred_at,
                    # ``created`` always first among events at the same instant.
                    case((ApplicationEvent.type == "created", 0), else_=1),
                    ApplicationEvent.recorded_at,
                    ApplicationEvent.id,
                )
            )
        )

    def get_event(self, event_id: uuid.UUID) -> ApplicationEvent | None:
        return self.db.scalar(
            select(ApplicationEvent).where(
                ApplicationEvent.user_id == self.user_id,
                ApplicationEvent.id == event_id,
            )
        )

    def event_by_key(self, key: str) -> ApplicationEvent | None:
        return self.db.scalar(
            select(ApplicationEvent).where(
                ApplicationEvent.user_id == self.user_id,
                ApplicationEvent.idempotency_key == key,
            )
        )

    def add_event(self, event: ApplicationEvent) -> ApplicationEvent:
        event.user_id = self.user_id
        self.db.add(event)
        self.db.flush()
        return event

    # ------------------------------------------------------------ contacts

    def application_contacts(
        self, application_id: uuid.UUID
    ) -> Sequence[Row[ApplicationContact, Contact]]:
        return self.db.execute(
            select(ApplicationContact, Contact)
            .join(
                Contact,
                and_(
                    Contact.id == ApplicationContact.contact_id,
                    Contact.user_id == ApplicationContact.user_id,
                ),
            )
            .where(
                ApplicationContact.user_id == self.user_id,
                ApplicationContact.application_id == application_id,
            )
            .order_by(ApplicationContact.created_at, ApplicationContact.id)
        ).all()

    def get_link(
        self, application_id: uuid.UUID, contact_id: uuid.UUID
    ) -> ApplicationContact | None:
        return self.db.scalar(
            select(ApplicationContact).where(
                ApplicationContact.user_id == self.user_id,
                ApplicationContact.application_id == application_id,
                ApplicationContact.contact_id == contact_id,
            )
        )

    def add_link(self, link: ApplicationContact) -> ApplicationContact:
        link.user_id = self.user_id
        self.db.add(link)
        self.db.flush()
        return link

    def delete_link(self, link: ApplicationContact) -> None:
        self.db.delete(link)
        self.db.flush()

    # ----------------------------------------------------------- follow-ups

    def follow_ups(
        self, application_id: uuid.UUID, *, lock: bool = False
    ) -> list[FollowUpTask]:
        stmt = (
            select(FollowUpTask)
            .where(
                FollowUpTask.user_id == self.user_id,
                FollowUpTask.application_id == application_id,
            )
            .order_by(FollowUpTask.created_at.desc(), FollowUpTask.id.desc())
        )
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return list(self.db.scalars(stmt))

    def get_follow_up(
        self, task_id: uuid.UUID, *, lock: bool = False
    ) -> FollowUpTask | None:
        stmt = select(FollowUpTask).where(
            FollowUpTask.user_id == self.user_id, FollowUpTask.id == task_id
        )
        if lock:
            # Lock, then re-read: never decide on a stale identity-map copy.
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def add_follow_up(self, task: FollowUpTask) -> FollowUpTask:
        task.user_id = self.user_id
        self.db.add(task)
        self.db.flush()
        return task

    def list_follow_ups(
        self,
        *,
        status: str | None,
        due_before: datetime | None,
        due_from: datetime | None,
        offset: int,
        limit: int,
    ) -> Sequence[Row[FollowUpTask, Application, Company]]:
        stmt = (
            select(FollowUpTask, Application, Company)
            .join(
                Application,
                and_(
                    Application.id == FollowUpTask.application_id,
                    Application.user_id == FollowUpTask.user_id,
                ),
            )
            .join(Company, Company.id == Application.company_id)
            .where(FollowUpTask.user_id == self.user_id)
        )
        if status:
            stmt = stmt.where(FollowUpTask.status == status)
        if due_before is not None:
            stmt = stmt.where(FollowUpTask.due_at < due_before)
        if due_from is not None:
            stmt = stmt.where(FollowUpTask.due_at >= due_from)
        stmt = stmt.order_by(FollowUpTask.due_at, FollowUpTask.id)
        return self.db.execute(stmt.offset(offset).limit(limit)).all()
