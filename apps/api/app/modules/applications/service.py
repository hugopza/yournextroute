"""Applications use cases.

Every action that changes history appends an ``application_event`` and then
rebuilds the projection (``application.status`` and dates) and reconciles the
follow-up, inside one savepoint, so the whole action is atomic. The
application row is locked (``FOR UPDATE``) first, which serialises concurrent
actions on one application.

Idempotency: actions accept a client ``idempotency_key``. Before any work
the key is *reserved* in ``idempotency_request`` (``INSERT .. ON CONFLICT DO
NOTHING``, unique per user) together with a SHA-256 fingerprint of the
action scope and the canonical request body. A concurrent request with the
same key blocks on that unique index until the first transaction finishes,
then replays its stored result (``replayed``); a key reused with another
payload or action is rejected (422). The reservation lives in the same
transaction (savepoint) as the work, so a failed action releases the key.
The event the action appends also stores ``client:<key>`` (a backstop).
Undo uses the natural key ``undo:<event id>`` and replays under the
application lock, so undoing twice is a replay too.

Lock order is always the application row first, then its follow-up rows;
rows are re-read after locking (``populate_existing``) so decisions use
current data.
"""

import hashlib
import json
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from app.core.clock import utcnow
from app.core.ids import uuid7
from app.core.query import decode_offset_cursor, encode_offset_cursor
from app.modules.applications import projection
from app.modules.applications.models import (
    STATUSES,
    TERMINAL_STATUSES,
    Application,
    ApplicationContact,
    ApplicationEvent,
    FollowUpTask,
    IdempotencyRequest,
)
from app.modules.applications.repo import (
    ApplicationFilters,
    ApplicationRepo,
    ApplicationRow,
)
from app.modules.applications.schemas import (
    ApplicationContactOut,
    ApplicationCreate,
    ApplicationDetail,
    ApplicationMutation,
    ApplicationPage,
    ApplicationSummary,
    ApplicationUpdate,
    Board,
    BoardColumn,
    CompanyRef,
    ContactAttach,
    EventCreate,
    EventOut,
    FollowUpItem,
    FollowUpOut,
    FollowUpPage,
    FollowUpSnooze,
    JobRef,
    LogSent,
    StatusChange,
)
from app.modules.identity.models import UserSettings
from app.modules.resumes import service as resumes

DEFAULT_FOLLOWUP_DAYS = 7
BOARD_ITEMS_PER_STATUS = 100
# A logged real-world time may be slightly ahead of the server clock.
FUTURE_TOLERANCE = timedelta(minutes=5)

T = TypeVar("T")
USER_CANCEL = "user"
# Reasons set by reconciliation (restorable when their cause is undone).
AUTO_CANCEL = frozenset(
    {
        "reply_received",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
        "closed",
        "sent_reverted",
        "superseded",
        "status_saved",
        "status_preparing",
        "not_pending",
    }
)


class NotFoundError(LookupError):
    def __init__(self, what: str) -> None:
        super().__init__(f"{what} not found.")
        self.what = what


class ConflictError(ValueError):
    """409: the request conflicts with the current state."""


class InvalidRequestError(ValueError):
    """422: semantically invalid input."""


class ActiveApplicationExistsError(ConflictError):
    def __init__(self, existing_id: uuid.UUID | None) -> None:
        super().__init__(
            "An active application for this job already exists"
            + (f" ({existing_id})." if existing_id else ".")
        )
        self.existing_id = existing_id


class IdempotencyMismatchError(InvalidRequestError):
    def __init__(self) -> None:
        super().__init__(
            "This idempotency key was already used for a different request."
        )


_CONSTRAINT_ERRORS: dict[str, Callable[[], Exception]] = {
    "uq_application_active_job": lambda: ActiveApplicationExistsError(None),
    "uq_application_event_user_id_idempotency_key": lambda: ConflictError(
        "Duplicate idempotency key."
    ),
    "uq_application_event_reverts_event_id": lambda: ConflictError(
        "This event was already undone."
    ),
    "uq_application_contact_user_id_application_id_contact_id": lambda: ConflictError(
        "This contact is already attached."
    ),
    "uq_follow_up_task_open_application": lambda: ConflictError(
        "Concurrent follow-up change; retry."
    ),
}


def _atomic(repo: ApplicationRepo, fn: Callable[[], T]) -> T:
    """Run ``fn`` in a savepoint; map known unique violations to domain errors."""
    try:
        with repo.db.begin_nested():
            return fn()
    except IntegrityError as exc:
        diag = getattr(exc.orig, "diag", None)
        name = getattr(diag, "constraint_name", None)
        factory = _CONSTRAINT_ERRORS.get(name or "")
        if factory is None:
            raise
        raise factory() from exc


def _check_occurred_at(value: datetime | None) -> datetime | None:
    """Validate a client-supplied real-world time. ``None`` stays ``None``:
    the default (now) is taken only after the application lock is held, so
    concurrent changes are ordered as they are applied."""
    if value is None:
        return None
    if value.tzinfo is None:
        raise InvalidRequestError("Timestamps must include a timezone offset.")
    if value > utcnow() + FUTURE_TOLERANCE:
        raise InvalidRequestError("The event time cannot be in the future.")
    return value


def followup_days(repo: ApplicationRepo) -> int:
    days = repo.db.scalar(
        select(UserSettings.followup_days).where(UserSettings.user_id == repo.user_id)
    )
    return int(days) if days else DEFAULT_FOLLOWUP_DAYS


# ---------------------------------------------------------------- projection


def _active_events(events: Sequence[ApplicationEvent]) -> list[ApplicationEvent]:
    reverted = {e.reverts_event_id for e in events if e.type == "reverted"}
    return [e for e in events if e.type != "reverted" and e.id not in reverted]


def rebuild(
    repo: ApplicationRepo, app: Application, trigger: ApplicationEvent | None
) -> None:
    """Recompute the projection from non-reverted events and reconcile the
    follow-up task. ``trigger`` is the event that caused the rebuild."""
    active = _active_events(repo.events(app.id))
    proj = projection.project(active)
    app.status = proj.status
    app.status_origin = proj.status_origin
    app.applied_at = proj.applied_at
    app.last_human_reply_at = proj.last_human_reply_at
    app.last_activity_at = proj.last_activity_at or app.created_at or utcnow()
    app.updated_at = utcnow()
    repo.db.flush()
    _reconcile_follow_up(repo, app, active, proj, trigger)


def _reconcile_follow_up(
    repo: ApplicationRepo,
    app: Application,
    active: list[ApplicationEvent],
    proj: projection.Projection,
    trigger: ApplicationEvent | None,
) -> None:
    """At most one open follow-up, for the latest sent signal (a ``sent``
    event or an effective move to Sent), while waiting for an answer.
    Auto-cancelled on a human reply, interview, offer or a terminal status;
    restored when that cause is undone. Only *open* tasks are cancelled here
    and only tasks cancelled here (``AUTO_CANCEL`` reasons) are restored: a
    task the user completed or cancelled is never touched. The caller holds
    the application lock; task rows are locked and re-read as well."""
    decision = projection.follow_up_decision(active, proj)
    tasks = repo.follow_ups(app.id, lock=True)
    open_task = next((t for t in tasks if t.status == "open"), None)
    now = utcnow()
    trigger_id = trigger.id if trigger is not None else None

    def cancel(task: FollowUpTask, reason: str) -> None:
        task.status = "cancelled"
        task.cancel_reason = reason
        task.cancelled_at = now
        task.cancelled_by_event_id = trigger_id
        task.updated_at = now
        repo.db.flush()

    if not decision.want_open:
        if open_task is not None:
            cancel(open_task, decision.reason or "not_pending")
        return
    assert decision.sent_event_index is not None
    sent = active[decision.sent_event_index]
    if open_task is not None:
        if open_task.source_event_id == sent.id:
            return
        cancel(open_task, "superseded")
    previous = next((t for t in tasks if t.source_event_id == sent.id), None)
    if previous is None:
        due = sent.occurred_at + timedelta(days=followup_days(repo))
        repo.add_follow_up(
            FollowUpTask(
                application_id=app.id,
                source_event_id=sent.id,
                due_at=due,
                original_due_at=due,
                status="open",
                origin="system",
            )
        )
    elif previous.status == "cancelled" and previous.cancel_reason in AUTO_CANCEL:
        previous.status = "open"
        previous.cancel_reason = None
        previous.cancelled_at = None
        previous.cancelled_by_event_id = None
        previous.updated_at = now
        repo.db.flush()


def _append(
    repo: ApplicationRepo,
    app: Application,
    *,
    type: str,
    key: str,
    origin: str = "manual",
    occurred_at: datetime | None = None,
    channel: str | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    payload: dict[str, Any] | None = None,
    explanation: str | None = None,
    reverts_event_id: uuid.UUID | None = None,
    resume_version_id: uuid.UUID | None = None,
) -> ApplicationEvent:
    now = utcnow()
    return repo.add_event(
        ApplicationEvent(
            id=uuid7(),
            application_id=app.id,
            type=type,
            origin=origin,
            channel=channel,
            from_status=from_status,
            to_status=to_status,
            payload=payload or {},
            explanation=explanation,
            occurred_at=occurred_at or now,
            recorded_at=now,
            idempotency_key=key,
            reverts_event_id=reverts_event_id,
            resume_version_id=resume_version_id,
        )
    )


def request_fingerprint(scope: str, body: BaseModel) -> str:
    """SHA-256 of the action scope and the canonical request body (without
    the key itself)."""
    data = body.model_dump(mode="json", exclude={"idempotency_key"})
    canonical = json.dumps([scope, data], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _keyed(
    repo: ApplicationRepo,
    client_key: str | None,
    scope: str,
    body: BaseModel,
    action: Callable[[str], ApplicationMutation],
) -> ApplicationMutation:
    """Run ``action(event_key)`` at most once per client key (see the module
    docstring). Without a key the action simply runs."""
    if client_key is None:
        return action(f"server:{uuid7()}")
    fingerprint = request_fingerprint(scope, body)
    with repo.db.begin_nested():
        reserved = repo.db.execute(
            pg_insert(IdempotencyRequest)
            .values(
                id=uuid7(),
                user_id=repo.user_id,
                key=client_key,
                scope=scope,
                fingerprint=fingerprint,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "key"])
            .returning(IdempotencyRequest.id)
        ).scalar_one_or_none()
        if reserved is None:
            existing = repo.db.scalar(
                select(IdempotencyRequest)
                .where(
                    IdempotencyRequest.user_id == repo.user_id,
                    IdempotencyRequest.key == client_key,
                )
                .execution_options(populate_existing=True)
            )
            if (
                existing is None
                or existing.scope != scope
                or existing.fingerprint != fingerprint
            ):
                raise IdempotencyMismatchError()
            if existing.application_id is None:  # pragma: no cover - defensive
                raise ConflictError("The original request did not complete; retry.")
            return ApplicationMutation(
                application=get_detail(repo, existing.application_id),
                event_id=existing.event_id,
                replayed=True,
            )
        result = action(f"client:{client_key}")
        request = repo.db.get(IdempotencyRequest, reserved)
        assert request is not None
        request.application_id = result.application.id
        request.event_id = result.event_id
        repo.db.flush()
        return result


def _lock_resume_version(repo: ApplicationRepo, version_id: uuid.UUID) -> str:
    """Lock a résumé version used in a sent application (never modifiable
    again; edits create new versions). Returns a label for ``cv_label``."""
    try:
        resumes.lock_version(repo.db, repo.user_id, version_id)
        return resumes.version_label(repo.db, repo.user_id, version_id)
    except resumes.NotFoundError as exc:
        raise NotFoundError("Resume version") from exc


# ------------------------------------------------------------------- outputs


def _follow_up_out(task: FollowUpTask) -> FollowUpOut:
    return FollowUpOut.model_validate(task)


def _summary_fields(row: ApplicationRow, now: datetime) -> dict[str, Any]:
    a, task = row.application, row.open_follow_up
    return {
        "id": a.id,
        "company": CompanyRef(id=row.company.id, name=row.company.name),
        "job": JobRef(
            id=row.job.id,
            title=row.job.title,
            status=row.job.status,
            canonical_url=row.job.canonical_url,
        )
        if row.job is not None
        else None,
        "kind": a.kind,
        "title": a.title,
        "status": a.status,
        "status_origin": a.status_origin,
        "channels": list(a.channels or []),
        "cv_label": a.cv_label,
        "resume_version_id": a.resume_version_id,
        "applied_at": a.applied_at,
        "last_human_reply_at": a.last_human_reply_at,
        "last_activity_at": a.last_activity_at,
        "contacts_count": row.contacts_count,
        "open_follow_up": _follow_up_out(task) if task is not None else None,
        "follow_up_due": task is not None and task.due_at <= now,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }


def _summary(row: ApplicationRow, now: datetime) -> ApplicationSummary:
    return ApplicationSummary(**_summary_fields(row, now))


def get_detail(repo: ApplicationRepo, application_id: uuid.UUID) -> ApplicationDetail:
    row = repo.get_row(application_id)
    if row is None:
        raise NotFoundError("Application")
    now = utcnow()
    events = repo.events(application_id)
    reverted_by = {
        e.reverts_event_id: e.id for e in events if e.reverts_event_id is not None
    }
    timeline = [
        EventOut(
            id=e.id,
            type=e.type,  # type: ignore[arg-type]
            origin=e.origin,  # type: ignore[arg-type]
            channel=e.channel,  # type: ignore[arg-type]
            from_status=e.from_status,  # type: ignore[arg-type]
            to_status=e.to_status,  # type: ignore[arg-type]
            payload=dict(e.payload or {}),
            explanation=e.explanation,
            occurred_at=e.occurred_at,
            recorded_at=e.recorded_at,
            reverts_event_id=e.reverts_event_id,
            reverted_by_event_id=reverted_by.get(e.id),
            reversible=e.type in projection.REVERSIBLE_TYPES
            and e.id not in reverted_by,
            resume_version_id=e.resume_version_id,
        )
        for e in reversed(events)
    ]
    contacts = [
        ApplicationContactOut(
            contact_id=c.id,
            name=c.name,
            email=c.email,
            contact_role=c.role,
            role=link.role,
            verification=c.verification,
            company_id=c.company_id,
            attached_at=link.created_at,
        )
        for link, c in repo.application_contacts(application_id)
    ]
    return ApplicationDetail(
        **_summary_fields(row, now),
        notes=row.application.notes,
        contacts=contacts,
        events=timeline,
        follow_ups=[_follow_up_out(t) for t in repo.follow_ups(application_id)],
        other_active_at_company=repo.count_active_at_company(
            row.application.company_id, exclude=application_id
        ),
    )


def list_applications(
    repo: ApplicationRepo,
    filters: ApplicationFilters,
    *,
    cursor: str | None,
    limit: int,
) -> ApplicationPage:
    offset = decode_offset_cursor(cursor)
    rows = repo.list_rows(filters, offset=offset, limit=limit + 1)
    now = utcnow()
    return ApplicationPage(
        items=[_summary(r, now) for r in rows[:limit]],
        next_cursor=encode_offset_cursor(offset + limit) if len(rows) > limit else None,
    )


def board(repo: ApplicationRepo, filters: ApplicationFilters) -> Board:
    """Columns for every status (fixed order); each holds the most recently
    active applications (up to ``BOARD_ITEMS_PER_STATUS``) and the full count."""
    counts = repo.counts_by_status(filters)
    now = utcnow()
    wanted = set(filters.statuses) if filters.statuses else set(STATUSES)
    columns = []
    for status in STATUSES:
        items: list[ApplicationSummary] = []
        if status in wanted and counts.get(status):
            column_filters = ApplicationFilters(
                statuses=(status,),
                kind=filters.kind,
                company_id=filters.company_id,
                channel=filters.channel,
                has_open_follow_up=filters.has_open_follow_up,
                q=filters.q,
                sort="last_activity",
            )
            items = [
                _summary(r, now)
                for r in repo.list_rows(
                    column_filters, offset=0, limit=BOARD_ITEMS_PER_STATUS
                )
            ]
        columns.append(
            BoardColumn(
                status=status,  # type: ignore[arg-type]
                count=counts.get(status, 0) if status in wanted else 0,
                items=items,
            )
        )
    return Board(columns=columns)


# ------------------------------------------------------------------- actions


def _new_application(
    repo: ApplicationRepo,
    *,
    company_id: uuid.UUID,
    job_id: uuid.UUID | None,
    title: str | None,
    status: str,
    channels: list[str],
    cv_label: str | None,
    notes: str | None,
    key: str,
    occurred_at: datetime,
) -> tuple[Application, ApplicationEvent]:
    app = repo.add(
        Application(
            id=uuid7(),
            company_id=company_id,
            job_id=job_id,
            kind="posted" if job_id is not None else "spontaneous",
            title=title,
            status=status,
            status_origin="manual",
            channels=sorted(set(channels)),
            cv_label=cv_label,
            notes=notes,
            last_activity_at=occurred_at,
        )
    )
    event = _append(
        repo, app, type="created", key=key, to_status=status, occurred_at=occurred_at
    )
    return app, event


def _resolve_target(
    repo: ApplicationRepo,
    job_id: uuid.UUID | None,
    company_id: uuid.UUID | None,
    title: str | None,
) -> tuple[uuid.UUID, uuid.UUID | None, str | None]:
    """(company_id, job_id, title) for a new application."""
    if job_id is not None:
        job = repo.visible_job(job_id)
        if job is None:
            raise NotFoundError("Job")
        resolved_company = job.company_id or company_id
        if resolved_company is None:
            raise InvalidRequestError(
                "This job has no company; pass company_id as well."
            )
        if job.company_id is None and repo.visible_company(resolved_company) is None:
            raise NotFoundError("Company")
        return resolved_company, job.id, title or job.title
    if company_id is not None:
        if repo.visible_company(company_id) is None:
            raise NotFoundError("Company")
        return company_id, None, title
    raise InvalidRequestError("Pass job_id or company_id.")


def create_application(
    repo: ApplicationRepo, body: ApplicationCreate
) -> ApplicationMutation:
    def action(key: str) -> ApplicationMutation:
        company_id, job_id, title = _resolve_target(
            repo, body.job_id, body.company_id, body.title
        )
        if job_id is not None:
            existing = repo.active_for_job(job_id)
            if existing is not None:
                raise ActiveApplicationExistsError(existing.id)

        def work() -> tuple[Application, ApplicationEvent]:
            app, event = _new_application(
                repo,
                company_id=company_id,
                job_id=job_id,
                title=title,
                status=body.status,
                channels=list(body.channels),
                cv_label=body.cv_label,
                notes=body.notes,
                key=key,
                occurred_at=utcnow(),
            )
            rebuild(repo, app, event)
            return app, event

        app, event = _atomic(repo, work)
        return ApplicationMutation(
            application=get_detail(repo, app.id), event_id=event.id
        )

    return _keyed(repo, body.idempotency_key, "create", body, action)


def _eligible_existing(
    repo: ApplicationRepo, company_id: uuid.UUID, job_id: uuid.UUID | None
) -> Application | None:
    """The application log-sent should reuse, locked and re-read: the active
    one for the job, else the latest unsent spontaneous one at the company.
    Eligibility is re-checked after the lock (it may change while waiting)."""
    for _ in range(3):
        if job_id is not None:
            candidate = repo.active_for_job(job_id)
        else:
            candidate = repo.unsent_spontaneous_for_company(company_id)
        if candidate is None:
            return None
        locked = repo.get(candidate.id, lock=True)
        if locked is None:
            continue
        if job_id is not None and locked.status not in TERMINAL_STATUSES:
            return locked
        if job_id is None and locked.status in ("saved", "preparing"):
            return locked
    return None


def log_sent(repo: ApplicationRepo, body: LogSent) -> ApplicationMutation:
    """Resolve the application (``application_id``; else the active one for
    ``job_id``; else the latest unsent spontaneous one at ``company_id``),
    creating it when needed, then append a ``sent`` event, attach contacts,
    add the channel and schedule the follow-up -- all in one transaction.

    Undoing the ``sent`` event reverts what is derived from events (status,
    ``applied_at``, follow-up). The channel, CV label and contact links it
    added stay: they are editable descriptive fields."""
    requested_sent_at = _check_occurred_at(body.sent_at)

    def action(key: str) -> ApplicationMutation:
        contacts = []
        for contact_id in dict.fromkeys(body.contact_ids):
            contact = repo.get_contact(contact_id)
            if contact is None:
                raise NotFoundError("Contact")
            contacts.append(contact)

        target: tuple[uuid.UUID, uuid.UUID | None, str | None] | None = None
        if body.application_id is None:
            target = _resolve_target(repo, body.job_id, body.company_id, body.title)

        def resolve() -> Application | None:
            if body.application_id is not None:
                found = repo.get(body.application_id, lock=True)
                if found is None:
                    raise NotFoundError("Application")
                return found
            assert target is not None
            return _eligible_existing(repo, target[0], target[1])

        def work(
            existing: Application | None,
        ) -> tuple[Application, ApplicationEvent]:
            now = utcnow()  # after the lock
            sent_at = requested_sent_at or now
            if existing is None:
                assert target is not None
                company_id, job_id, title = target
                app, _ = _new_application(
                    repo,
                    company_id=company_id,
                    job_id=job_id,
                    title=title,
                    status="saved",
                    channels=[],
                    cv_label=None,
                    notes=None,
                    key=f"server:{uuid7()}",
                    occurred_at=min(sent_at, now),
                )
            else:
                app = existing
            payload: dict[str, Any] = {
                "contact_ids": [str(c.id) for c in contacts],
                "contacts": [c.name or c.email for c in contacts],
            }
            cv_label = body.cv_label
            if body.resume_version_id is not None:
                label = _lock_resume_version(repo, body.resume_version_id)
                cv_label = cv_label or label
                payload["resume_version_id"] = str(body.resume_version_id)
            if cv_label:
                payload["cv_label"] = cv_label
            if body.message:
                payload["message"] = body.message
            event = _append(
                repo,
                app,
                type="sent",
                key=key,
                channel=body.channel,
                occurred_at=sent_at,
                payload=payload,
                resume_version_id=body.resume_version_id,
            )
            for contact in contacts:
                if repo.get_link(app.id, contact.id) is None:
                    repo.add_link(
                        ApplicationContact(application_id=app.id, contact_id=contact.id)
                    )
            app.channels = sorted(set(app.channels or []) | {body.channel})
            if cv_label:
                app.cv_label = cv_label
            if body.resume_version_id is not None:
                app.resume_version_id = body.resume_version_id
            rebuild(repo, app, event)
            return app, event

        existing = resolve()
        try:
            app, event = _atomic(repo, lambda: work(existing))
        except ActiveApplicationExistsError:
            # Another request created the active application for this job
            # meanwhile: log the message on it instead of failing.
            existing = resolve()
            if existing is None:
                raise
            app, event = _atomic(repo, lambda: work(existing))
        return ApplicationMutation(
            application=get_detail(repo, app.id),
            event_id=event.id,
            created_application=existing is None,
        )

    return _keyed(repo, body.idempotency_key, "log_sent", body, action)


def change_status(
    repo: ApplicationRepo,
    application_id: uuid.UUID,
    body: StatusChange,
    *,
    origin: str = "manual",
    explanation: str | None = None,
) -> ApplicationMutation:
    """Manual: any status -> any other. Automatic origins: only the forward
    transition table. A no-op change appends nothing (``event_id`` null)."""
    requested_at = _check_occurred_at(body.occurred_at)

    def action(key: str) -> ApplicationMutation:
        app = repo.get(application_id, lock=True)
        if app is None:
            raise NotFoundError("Application")
        occurred_at = requested_at or utcnow()  # default taken under the lock
        if body.status == app.status:
            return ApplicationMutation(
                application=get_detail(repo, app.id), event_id=None
            )
        if not projection.status_change_allowed(app.status, body.status, origin):
            raise ConflictError(
                f"Automatic change {app.status} -> {body.status} is not allowed."
            )
        current = app.status

        def work() -> ApplicationEvent:
            if body.status == "sent" and app.resume_version_id is not None:
                _lock_resume_version(repo, app.resume_version_id)
            event = _append(
                repo,
                app,
                type="status_changed",
                key=key,
                origin=origin,
                from_status=current,
                to_status=body.status,
                occurred_at=occurred_at,
                payload={"note": body.note} if body.note else {},
                explanation=explanation,
            )
            rebuild(repo, app, event)
            return event

        event = _atomic(repo, work)
        return ApplicationMutation(
            application=get_detail(repo, app.id), event_id=event.id
        )

    return _keyed(repo, body.idempotency_key, f"status:{application_id}", body, action)


def add_event(
    repo: ApplicationRepo,
    application_id: uuid.UUID,
    body: EventCreate,
    *,
    origin: str = "manual",
    explanation: str | None = None,
) -> ApplicationMutation:
    """Record a note, a reply (human or automatic), a bounce or a scheduled
    interview. Replies and interviews may imply a forward status move;
    automatic acknowledgements and bounces never change the status."""
    requested_at = _check_occurred_at(body.occurred_at)
    if body.type == "interview_scheduled" and body.scheduled_at is None:
        raise InvalidRequestError("scheduled_at is required for an interview.")
    if body.type == "note" and not body.text:
        raise InvalidRequestError("A note needs text.")

    def action(key: str) -> ApplicationMutation:
        app = repo.get(application_id, lock=True)
        if app is None:
            raise NotFoundError("Application")
        occurred_at = requested_at or utcnow()  # default taken under the lock
        payload: dict[str, Any] = {}
        if body.text:
            payload["text"] = body.text
        if body.scheduled_at is not None:
            payload["scheduled_at"] = body.scheduled_at.isoformat()
        if body.interview_kind:
            payload["interview_kind"] = body.interview_kind

        def work() -> ApplicationEvent:
            event = _append(
                repo,
                app,
                type=body.type,
                key=key,
                origin=origin,
                channel=body.channel,
                occurred_at=occurred_at,
                payload=payload,
                explanation=explanation,
            )
            rebuild(repo, app, event)
            return event

        event = _atomic(repo, work)
        return ApplicationMutation(
            application=get_detail(repo, app.id), event_id=event.id
        )

    return _keyed(repo, body.idempotency_key, f"event:{application_id}", body, action)


def undo(
    repo: ApplicationRepo, application_id: uuid.UUID, event_id: uuid.UUID
) -> ApplicationMutation:
    """Append a ``reverted`` event pointing at ``event_id`` and rebuild.
    Nothing is deleted. Undoing twice returns the first undo (replay)."""
    key = f"undo:{event_id}"
    target = repo.get_event(event_id)
    if target is None or target.application_id != application_id:
        raise NotFoundError("Event")

    app = repo.get(application_id, lock=True)
    if app is None:
        raise NotFoundError("Application")
    done = repo.event_by_key(key)  # under the lock: no race with another undo
    if done is not None:
        return ApplicationMutation(
            application=get_detail(repo, application_id),
            event_id=done.id,
            replayed=True,
        )
    if target.type not in projection.REVERSIBLE_TYPES:
        raise ConflictError(f"A '{target.type}' event cannot be undone.")

    def work() -> ApplicationEvent:
        event = _append(
            repo,
            app,
            type="reverted",
            key=key,
            reverts_event_id=target.id,
            payload={"reverted_type": target.type},
        )
        rebuild(repo, app, event)
        return event

    event = _atomic(repo, work)
    return ApplicationMutation(application=get_detail(repo, app.id), event_id=event.id)


def update_application(
    repo: ApplicationRepo, application_id: uuid.UUID, body: ApplicationUpdate
) -> ApplicationDetail:
    """Edit descriptive fields. Status changes go through ``change_status``."""
    app = repo.get(application_id, lock=True)
    if app is None:
        raise NotFoundError("Application")
    fields = body.model_fields_set
    if "title" in fields:
        app.title = body.title
    if "notes" in fields:
        app.notes = body.notes
    if "cv_label" in fields:
        app.cv_label = body.cv_label
    if "resume_version_id" in fields:
        if body.resume_version_id is not None and app.applied_at is not None:
            _lock_resume_version(repo, body.resume_version_id)  # already sent
        elif body.resume_version_id is not None:
            try:
                resumes.version_label(repo.db, repo.user_id, body.resume_version_id)
            except resumes.NotFoundError as exc:
                raise NotFoundError("Resume version") from exc
        app.resume_version_id = body.resume_version_id
    if "channels" in fields and body.channels is not None:
        app.channels = sorted(set(body.channels))
    app.updated_at = utcnow()
    repo.db.flush()
    return get_detail(repo, application_id)


def attach_contact(
    repo: ApplicationRepo, application_id: uuid.UUID, body: ContactAttach
) -> ApplicationDetail:
    app = repo.get(application_id, lock=True)
    if app is None:
        raise NotFoundError("Application")
    contact = repo.get_contact(body.contact_id)
    if contact is None:
        raise NotFoundError("Contact")
    if repo.get_link(app.id, contact.id) is not None:
        raise ConflictError("This contact is already attached.")

    def work() -> None:
        repo.add_link(
            ApplicationContact(
                application_id=app.id, contact_id=contact.id, role=body.role
            )
        )
        _append(
            repo,
            app,
            type="contact_added",
            key=f"server:{uuid7()}",
            payload={"contact_id": str(contact.id), "role": body.role},
        )
        app.last_activity_at = utcnow()
        app.updated_at = utcnow()

    _atomic(repo, work)
    return get_detail(repo, app.id)


def detach_contact(
    repo: ApplicationRepo, application_id: uuid.UUID, contact_id: uuid.UUID
) -> None:
    app = repo.get(application_id, lock=True)
    if app is None:
        raise NotFoundError("Application")
    link = repo.get_link(app.id, contact_id)
    if link is None:
        raise NotFoundError("Contact link")
    repo.delete_link(link)
    _append(
        repo,
        app,
        type="contact_removed",
        key=f"server:{uuid7()}",
        payload={"contact_id": str(contact_id)},
    )
    app.updated_at = utcnow()
    repo.db.flush()


# ----------------------------------------------------------------- follow-ups


def follow_up_window(
    bucket: str, now: datetime
) -> tuple[datetime | None, datetime | None]:
    """(due_from, due_before) for a bucket: ``overdue`` = due before now,
    ``due`` = due within the next 24 h or overdue, ``upcoming`` = later."""
    if bucket == "overdue":
        return None, now
    if bucket == "due":
        return None, now + timedelta(days=1)
    if bucket == "upcoming":
        return now + timedelta(days=1), None
    return None, None


def list_follow_ups(
    repo: ApplicationRepo,
    *,
    status: str | None,
    bucket: str,
    cursor: str | None,
    limit: int,
) -> FollowUpPage:
    offset = decode_offset_cursor(cursor)
    now = utcnow()
    due_from, due_before = follow_up_window(bucket, now)
    rows = repo.list_follow_ups(
        status=status,
        due_before=due_before,
        due_from=due_from,
        offset=offset,
        limit=limit + 1,
    )
    items = [
        FollowUpItem(
            **_follow_up_out(task).model_dump(),
            company=CompanyRef(id=company.id, name=company.name),
            application_title=app.title,
            application_status=app.status,  # type: ignore[arg-type]
            overdue=task.status == "open" and task.due_at < now,
        )
        for task, app, company in rows[:limit]
    ]
    return FollowUpPage(
        items=items,
        next_cursor=encode_offset_cursor(offset + limit) if len(rows) > limit else None,
    )


def _open_task(repo: ApplicationRepo, task_id: uuid.UUID) -> FollowUpTask:
    """Lock the application, then the task (same order as event actions, so
    a reply recorded concurrently is serialised), re-read it, and require it
    to be open."""
    found = repo.get_follow_up(task_id)
    if found is None:
        raise NotFoundError("Follow-up")
    repo.get(found.application_id, lock=True)
    task = repo.get_follow_up(task_id, lock=True)
    if task is None:
        raise NotFoundError("Follow-up")
    if task.status != "open":
        raise ConflictError(f"The follow-up is already {task.status}.")
    return task


def complete_follow_up(repo: ApplicationRepo, task_id: uuid.UUID) -> FollowUpOut:
    task = _open_task(repo, task_id)
    now = utcnow()
    task.status, task.completed_at, task.updated_at = "done", now, now
    repo.db.flush()
    return _follow_up_out(task)


def snooze_follow_up(
    repo: ApplicationRepo, task_id: uuid.UUID, body: FollowUpSnooze
) -> FollowUpOut:
    if (body.until is None) == (body.days is None):
        raise InvalidRequestError("Pass exactly one of 'until' or 'days'.")
    now = utcnow()
    if body.until is not None:
        if body.until.tzinfo is None:
            raise InvalidRequestError("Timestamps must include a timezone offset.")
        if body.until <= now:
            raise InvalidRequestError("'until' must be in the future.")
        if body.until > now + timedelta(days=365):
            raise InvalidRequestError("'until' must be within a year.")
        due = body.until
    else:
        assert body.days is not None
        due = now + timedelta(days=body.days)
    task = _open_task(repo, task_id)
    task.due_at, task.updated_at = due, now
    repo.db.flush()
    return _follow_up_out(task)


def cancel_follow_up(repo: ApplicationRepo, task_id: uuid.UUID) -> FollowUpOut:
    """User cancel: never restored automatically."""
    task = _open_task(repo, task_id)
    now = utcnow()
    task.status, task.cancel_reason = "cancelled", USER_CANCEL
    task.cancelled_at, task.updated_at = now, now
    repo.db.flush()
    return _follow_up_out(task)


__all__ = [
    "TERMINAL_STATUSES",
    "ActiveApplicationExistsError",
    "ConflictError",
    "IdempotencyMismatchError",
    "InvalidRequestError",
    "NotFoundError",
]
