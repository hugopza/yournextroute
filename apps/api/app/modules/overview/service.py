"""Overview metrics (PRODUCT_SPEC §5.1, UX §5, ARCHITECTURE §4.4).

Periods are rolling windows ending now: ``7d`` = [now - 7 days, now), compared
with the preceding window of equal length; ``all`` has no start and no
comparison. Application metrics are derived from the **same projection**
that computes the status (:func:`app.modules.applications.projection.project`
over non-reverted events), never from the current status column: a signal is
an event of the given type or an *effective* transition into the matching
status. A status change the projection ignores (e.g. an automatic Replied
invalidated by undoing Sent) therefore never counts, and the numbers stay
consistent after an undo. Event time = ``occurred_at``. The projection runs
in Python over the user's events (one query); fine for a personal CRM, to be
materialised if event volumes grow.

Definitions:

* ``new_opportunities``: jobs visible to the user (shared or their own) whose
  ``first_seen_at`` falls in the period, excluding jobs the user dismissed and
  jobs flagged as possible duplicates. (No match threshold yet: matching
  arrives later.)
* ``applications_sent``: applications whose **first** sent signal falls in the
  period, counted once per application regardless of contacts, channels or
  later messages. Sent signal = a ``sent`` event or an effective move to
  Sent (which also schedules the follow-up).
* ``human_replies``: applications whose first human reply falls in the
  period. Human reply = a ``reply_human`` event or an effective move to
  Replied. ``reply_auto`` (automatic acknowledgements) and ``bounce`` are
  never counted.
* ``interviews``: applications whose first interview signal falls in the
  period (an ``interview_scheduled`` event or an effective move to
  Interview).
* ``companies_contacted``: distinct companies with at least one sent signal
  (same definition as above) in the period (any, not only the first). Shown separately: two applications at
  one company are 2 applications sent but 1 company contacted.
* ``pipeline``: current status snapshot of all applications (not periodic).
* ``pending_actions``: open follow-ups that are overdue or due within 24 h,
  and applications in ``preparing``.
* ``sync``: latest attempt/success over the user's subscribed sources and the
  sources whose health is ``failing`` or ``degraded``.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.modules.applications import projection
from app.modules.applications.models import (
    STATUSES,
    Application,
    ApplicationEvent,
    FollowUpTask,
)
from app.modules.companies.models import Company
from app.modules.jobs.models import Job, UserJob
from app.modules.overview.schemas import (
    Metric,
    Overview,
    OverviewMetrics,
    PendingAction,
    PeriodName,
    PeriodOut,
    SourceIssue,
    SyncStatus,
)
from app.modules.sources.repo import SourceRepo

PERIOD_DAYS = {"7d": 7, "30d": 30, "90d": 90}
ACTIONS_LIMIT = 20
MetricFn = Callable[[datetime | None, datetime], int]


@dataclass(frozen=True)
class Signal:
    application_id: uuid.UUID
    company_id: uuid.UUID
    kind: str  # projection.SIGNAL_*
    at: datetime


class OverviewQueries:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id
        self._signals: list[Signal] | None = None

    def signals(self) -> list[Signal]:
        """Sent / human reply / interview signals of every application,
        computed by the status projection over non-reverted events."""
        if self._signals is not None:
            return self._signals
        companies = dict(
            self.db.execute(
                select(Application.id, Application.company_id).where(
                    Application.user_id == self.user_id
                )
            ).all()
        )
        events = self.db.scalars(
            select(ApplicationEvent)
            .where(ApplicationEvent.user_id == self.user_id)
            .order_by(
                ApplicationEvent.application_id,
                ApplicationEvent.occurred_at,
                case((ApplicationEvent.type == "created", 0), else_=1),
                ApplicationEvent.recorded_at,
                ApplicationEvent.id,
            )
        ).all()
        by_app: dict[uuid.UUID, list[ApplicationEvent]] = defaultdict(list)
        for event in events:
            by_app[event.application_id].append(event)
        result: list[Signal] = []
        for app_id, app_events in by_app.items():
            reverted = {e.reverts_event_id for e in app_events if e.reverts_event_id}
            active = [
                e for e in app_events if e.type != "reverted" and e.id not in reverted
            ]
            proj = projection.project(active)
            for index, kind in proj.signals:
                result.append(
                    Signal(app_id, companies[app_id], kind, active[index].occurred_at)
                )
        self._signals = result
        return result

    def _first_signal_count(
        self, kind: str, start: datetime | None, end: datetime
    ) -> int:
        first: dict[uuid.UUID, datetime] = {}
        for sig in self.signals():
            if sig.kind == kind and (
                sig.application_id not in first or sig.at < first[sig.application_id]
            ):
                first[sig.application_id] = sig.at
        return sum(
            1 for at in first.values() if at < end and (start is None or at >= start)
        )

    def applications_sent(self, start: datetime | None, end: datetime) -> int:
        return self._first_signal_count(projection.SIGNAL_SENT, start, end)

    def human_replies(self, start: datetime | None, end: datetime) -> int:
        return self._first_signal_count(projection.SIGNAL_REPLY, start, end)

    def interviews(self, start: datetime | None, end: datetime) -> int:
        return self._first_signal_count(projection.SIGNAL_INTERVIEW, start, end)

    def companies_contacted(self, start: datetime | None, end: datetime) -> int:
        return len(
            {
                sig.company_id
                for sig in self.signals()
                if sig.kind == projection.SIGNAL_SENT
                and sig.at < end
                and (start is None or sig.at >= start)
            }
        )

    def new_opportunities(self, start: datetime | None, end: datetime) -> int:
        stmt = (
            select(func.count(Job.id))
            .outerjoin(
                UserJob,
                and_(UserJob.job_id == Job.id, UserJob.user_id == self.user_id),
            )
            .where(
                or_(Job.owner_user_id.is_(None), Job.owner_user_id == self.user_id),
                Job.possible_duplicate_of_id.is_(None),
                or_(UserJob.id.is_(None), UserJob.state != "dismissed"),
                Job.first_seen_at < end,
            )
        )
        if start is not None:
            stmt = stmt.where(Job.first_seen_at >= start)
        return int(self.db.scalar(stmt) or 0)

    def pipeline(self) -> dict[str, int]:
        counts = dict.fromkeys(STATUSES, 0)
        for status, n in self.db.execute(
            select(Application.status, func.count(Application.id))
            .where(Application.user_id == self.user_id)
            .group_by(Application.status)
        ).all():
            counts[status] = int(n)
        return counts

    def pending_actions(self, now: datetime) -> list[PendingAction]:
        actions: list[PendingAction] = []
        follow_ups = self.db.execute(
            select(FollowUpTask, Application, Company)
            .join(
                Application,
                and_(
                    Application.id == FollowUpTask.application_id,
                    Application.user_id == FollowUpTask.user_id,
                ),
            )
            .join(Company, Company.id == Application.company_id)
            .where(
                FollowUpTask.user_id == self.user_id,
                FollowUpTask.status == "open",
                FollowUpTask.due_at < now + timedelta(days=1),
            )
            .order_by(FollowUpTask.due_at)
            .limit(ACTIONS_LIMIT)
        ).all()
        for task, app, company in follow_ups:
            actions.append(
                PendingAction(
                    type="follow_up_overdue" if task.due_at < now else "follow_up_due",
                    application_id=app.id,
                    follow_up_id=task.id,
                    company_name=company.name,
                    title=app.title,
                    due_at=task.due_at,
                )
            )
        preparing = self.db.execute(
            select(Application, Company)
            .join(Company, Company.id == Application.company_id)
            .where(
                Application.user_id == self.user_id,
                Application.status == "preparing",
            )
            .order_by(Application.last_activity_at.desc())
            .limit(ACTIONS_LIMIT)
        ).all()
        for app, company in preparing:
            actions.append(
                PendingAction(
                    type="preparing",
                    application_id=app.id,
                    follow_up_id=None,
                    company_name=company.name,
                    title=app.title,
                    due_at=None,
                )
            )
        return actions

    def sync_status(self) -> SyncStatus:
        rows = SourceRepo(self.db, self.user_id).list_rows()
        attempts = [s.last_attempt_at for s, _ in rows if s.last_attempt_at]
        successes = [s.last_success_at for s, _ in rows if s.last_success_at]
        return SyncStatus(
            last_sync_at=max(attempts) if attempts else None,
            last_success_at=max(successes) if successes else None,
            sources_total=len(rows),
            failing_sources=[
                SourceIssue(
                    id=s.id,
                    name=s.name,
                    health=s.health,
                    last_error=s.last_error,
                    last_attempt_at=s.last_attempt_at,
                    last_success_at=s.last_success_at,
                    consecutive_failures=s.consecutive_failures,
                )
                for s, _ in rows
                if s.health in ("failing", "degraded")
            ],
        )


def build_overview(db: Session, user_id: uuid.UUID, period: PeriodName) -> Overview:
    now = utcnow()
    q = OverviewQueries(db, user_id)
    days = PERIOD_DAYS.get(period)
    start = now - timedelta(days=days) if days else None
    prev_start = now - timedelta(days=2 * days) if days else None

    def metric(fn: MetricFn) -> Metric:
        current = fn(start, now)
        previous = fn(prev_start, start) if start is not None else None
        return Metric(current=current, previous=previous)

    return Overview(
        period=PeriodOut(
            name=period,
            start=start,
            end=now,
            previous_start=prev_start,
            previous_end=start,
        ),
        metrics=OverviewMetrics(
            new_opportunities=metric(q.new_opportunities),
            applications_sent=metric(q.applications_sent),
            human_replies=metric(q.human_replies),
            interviews=metric(q.interviews),
            companies_contacted=metric(q.companies_contacted),
        ),
        pipeline=q.pipeline(),
        pending_actions=q.pending_actions(now),
        sync=q.sync_status(),
    )
