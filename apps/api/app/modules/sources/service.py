import logging
import uuid
from collections.abc import Iterable
from concurrent.futures import Executor
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.db.session import Database
from app.modules.companies.models import Company
from app.modules.identity.models import User
from app.modules.sources import repo as catalog
from app.modules.sources.models import (
    SYNCABLE_SOURCE_TYPES,
    Source,
    SourceSubscription,
    SyncRun,
)
from app.modules.sources.repo import SourceRepo
from app.modules.sources.schemas import (
    SourceCreate,
    SourceList,
    SourceOut,
    SubscriptionOut,
    SubscriptionUpdate,
    SyncAllAccepted,
    SyncRunList,
    SyncRunOut,
)
from app.modules.sources.sync import (
    ConnectorFactory,
    SourceNotSyncableError,
    SyncAlreadyRunningError,
    SyncOutcome,
    default_connector_factory,
    sync_source,
)

log = logging.getLogger(__name__)
MAX_BACKOFF_FACTOR = 8


class SourceNotFoundError(LookupError):
    pass


class CompanyNotFoundError(LookupError):
    pass


# ---------------------------------------------------------------- mapping


def run_out(run: SyncRun, user_id: uuid.UUID) -> SyncRunOut:
    return SyncRunOut(
        id=run.id,
        source_id=run.source_id,
        trigger=run.trigger,  # type: ignore[arg-type]
        triggered_by_me=run.triggered_by_user_id == user_id,
        status=run.status,  # type: ignore[arg-type]
        started_at=run.started_at,
        finished_at=run.finished_at,
        is_full_listing=run.is_full_listing,
        fetched_count=run.fetched_count,
        created_count=run.created_count,
        updated_count=run.updated_count,
        unchanged_count=run.unchanged_count,
        closed_count=run.closed_count,
        reopened_count=run.reopened_count,
        item_error_count=run.item_error_count,
        error_code=run.error_code,
        error_message=run.error_message,
        errors=list(run.errors or []),
    )


def _source_out(repo: SourceRepo, source: Source, sub: SourceSubscription) -> SourceOut:
    runs = repo.runs(source.id, limit=1)
    return SourceOut(
        id=source.id,
        source_type=source.source_type,  # type: ignore[arg-type]
        board_token=source.board_token,
        name=source.name,
        company_id=source.company_id,
        health=source.health,  # type: ignore[arg-type]
        syncable=source.source_type in SYNCABLE_SOURCE_TYPES,
        last_attempt_at=source.last_attempt_at,
        last_success_at=source.last_success_at,
        consecutive_failures=source.consecutive_failures,
        last_error=source.last_error,
        subscription=SubscriptionOut(
            status=sub.status,  # type: ignore[arg-type]
            interval_hours=sub.interval_hours,
            created_at=sub.created_at,
            updated_at=sub.updated_at,
        ),
        last_run=run_out(runs[0], repo.user_id) if runs else None,
    )


# --------------------------------------------------------------- catalog


def get_or_create_source(
    db: Session,
    *,
    source_type: str,
    board_token: str,
    name: str | None,
    company_id: uuid.UUID | None,
) -> Source:
    """Find the shared source for a board or create it (race-safe)."""
    existing = catalog.find_source(db, source_type, board_token)
    if existing is not None:
        if existing.company_id is None and company_id is not None:
            existing.company_id = company_id
        return existing
    source = Source(
        source_type=source_type,
        board_token=board_token,
        name=(name or f"{source_type}:{board_token}")[:300],
        config={"company_name": name} if name else {},
        company_id=company_id,
        health="unknown" if source_type in SYNCABLE_SOURCE_TYPES else "unsupported",
    )
    try:
        with db.begin_nested():
            catalog.add_source(db, source)
    except IntegrityError:
        found = catalog.find_source(db, source_type, board_token)
        if found is None:
            raise
        return found
    return source


# ------------------------------------------------------------ user-facing


def list_sources(repo: SourceRepo) -> SourceList:
    return SourceList(items=[_source_out(repo, s, sub) for s, sub in repo.list_rows()])


def get_source(repo: SourceRepo, source_id: uuid.UUID) -> SourceOut:
    row = repo.get(source_id)
    if row is None:
        raise SourceNotFoundError(str(source_id))
    return _source_out(repo, row[0], row[1])


def subscribe(repo: SourceRepo, body: SourceCreate) -> SourceOut:
    company_id = body.company_id
    if company_id is not None:
        # Only shared companies may be linked to a shared source.
        company = repo.db.scalar(
            select(Company).where(
                Company.id == company_id, Company.owner_user_id.is_(None)
            )
        )
        if company is None:
            raise CompanyNotFoundError(str(company_id))
    source = get_or_create_source(
        repo.db,
        source_type=body.source_type,
        board_token=body.board_token,
        name=body.company_name,
        company_id=company_id,
    )
    subscription = repo.get_subscription_any(source.id)
    if subscription is None:
        subscription = repo.add_subscription(
            source.id, interval_hours=body.interval_hours
        )
    else:
        subscription.status = "active"
        subscription.interval_hours = body.interval_hours
        subscription.updated_at = utcnow()
        repo.db.flush()
    return _source_out(repo, source, subscription)


def update_subscription(
    repo: SourceRepo, source_id: uuid.UUID, body: SubscriptionUpdate
) -> SourceOut:
    row = repo.get(source_id)
    if row is None:
        raise SourceNotFoundError(str(source_id))
    source, subscription = row
    if body.status is not None:
        subscription.status = body.status
    if body.interval_hours is not None:
        subscription.interval_hours = body.interval_hours
    subscription.updated_at = utcnow()
    repo.db.flush()
    return _source_out(repo, source, subscription)


def remove_subscription(repo: SourceRepo, source_id: uuid.UUID) -> None:
    """The catalog source, its jobs and run history stay intact."""
    row = repo.get(source_id)
    if row is None:
        raise SourceNotFoundError(str(source_id))
    row[1].status = "removed"
    row[1].updated_at = utcnow()
    repo.db.flush()


def list_runs(repo: SourceRepo, source_id: uuid.UUID, *, limit: int) -> SyncRunList:
    if repo.get(source_id) is None:
        raise SourceNotFoundError(str(source_id))
    return SyncRunList(
        items=[run_out(r, repo.user_id) for r in repo.runs(source_id, limit=limit)]
    )


# ------------------------------------------------------------------ sync


@dataclass
class SyncRunner:
    """Runs syncs with the app's database and connector factory."""

    database: Database
    executor: Executor
    connector_factory: ConnectorFactory = default_connector_factory

    def run(
        self, source_id: uuid.UUID, *, trigger: str, user_id: uuid.UUID | None
    ) -> SyncOutcome:
        return sync_source(
            self.database,
            source_id,
            trigger=trigger,
            triggered_by_user_id=user_id,
            connector_factory=self.connector_factory,
        )

    def run_many(
        self,
        source_ids: Iterable[uuid.UUID],
        *,
        trigger: str,
        user_id: uuid.UUID | None,
    ) -> dict[uuid.UUID, str]:
        """Sequential, with per-source error isolation."""
        outcomes: dict[uuid.UUID, str] = {}
        for source_id in source_ids:
            try:
                outcomes[source_id] = self.run(
                    source_id, trigger=trigger, user_id=user_id
                ).status
            except SyncAlreadyRunningError:
                outcomes[source_id] = "already_running"
            except SourceNotSyncableError:
                outcomes[source_id] = "unsupported"
            except Exception:
                log.exception("sync of source %s crashed", source_id)
                outcomes[source_id] = "crashed"
        return outcomes

    def submit_many(
        self, source_ids: list[uuid.UUID], *, trigger: str, user_id: uuid.UUID | None
    ) -> None:
        self.executor.submit(
            self.run_many, source_ids, trigger=trigger, user_id=user_id
        )


def sync_now(runner: SyncRunner, repo: SourceRepo, source_id: uuid.UUID) -> SyncRunOut:
    row = repo.get(source_id)
    if row is None:
        raise SourceNotFoundError(str(source_id))
    outcome = runner.run(source_id, trigger="manual", user_id=repo.user_id)
    run = repo.get_run(outcome.run_id)
    if run is None:  # pragma: no cover - committed by the runner
        raise SourceNotFoundError(str(source_id))
    repo.db.refresh(run)
    return run_out(run, repo.user_id)


def sync_all(runner: SyncRunner, repo: SourceRepo) -> SyncAllAccepted:
    ids = repo.active_source_ids()
    sources = {
        s.id: s for s in repo.db.scalars(select(Source).where(Source.id.in_(ids)))
    }
    queued = [i for i in ids if sources[i].source_type in SYNCABLE_SOURCE_TYPES]
    skipped = [i for i in ids if i not in queued]
    if queued:
        runner.submit_many(queued, trigger="manual", user_id=repo.user_id)
    return SyncAllAccepted(queued_source_ids=queued, skipped_source_ids=skipped)


def due_source_ids(
    database: Database, *, now: datetime | None = None
) -> list[uuid.UUID]:
    """Sources with at least one active subscription whose interval elapsed.

    Subscriptions are private (RLS), so they are read per user in a
    user-scoped transaction; no role bypasses RLS. The shortest interval among
    subscribers wins; consecutive failures back off exponentially (capped).
    """
    now = now or utcnow()
    with database.session() as db:
        user_ids = list(db.scalars(select(User.id).where(User.status == "active")))
    intervals: dict[uuid.UUID, int] = {}
    for user_id in user_ids:
        with database.session(user_id=user_id) as db:
            for source_id, hours in SourceRepo(db, user_id).active_intervals():
                intervals[source_id] = min(hours, intervals.get(source_id, hours))
    if not intervals:
        return []
    with database.session() as db:
        sources = db.scalars(
            select(Source).where(
                Source.id.in_(list(intervals)),
                Source.source_type.in_(sorted(SYNCABLE_SOURCE_TYPES)),
            )
        ).all()
    due: list[uuid.UUID] = []
    for source in sorted(
        sources, key=lambda s: (s.last_attempt_at is not None, s.name)
    ):
        factor = min(2**source.consecutive_failures, MAX_BACKOFF_FACTOR)
        wait = timedelta(hours=intervals[source.id] * factor)
        if source.last_attempt_at is None or source.last_attempt_at + wait <= now:
            due.append(source.id)
    return due
