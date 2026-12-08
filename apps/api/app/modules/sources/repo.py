"""Source catalog access and private subscriptions, bound to one user.

Users only see sources they are subscribed to (status ``active`` or
``paused``); subscriptions always filter by ``user_id`` (owner RLS
underneath). ``source`` and ``sync_run`` are shared catalog tables.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.modules.sources.models import Source, SourceSubscription, SyncRun

VISIBLE_STATUSES = ("active", "paused")


def find_source(db: Session, source_type: str, board_token: str) -> Source | None:
    return db.scalar(
        select(Source).where(
            Source.source_type == source_type, Source.board_token == board_token
        )
    )


def add_source(db: Session, source: Source) -> Source:
    db.add(source)
    db.flush()
    return source


class SourceRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    def get(
        self, source_id: uuid.UUID
    ) -> Row[Source, SourceSubscription] | None:
        return self.db.execute(
            select(Source, SourceSubscription)
            .join(SourceSubscription, SourceSubscription.source_id == Source.id)
            .where(
                SourceSubscription.user_id == self.user_id,
                SourceSubscription.status.in_(VISIBLE_STATUSES),
                Source.id == source_id,
            )
        ).first()

    def list_rows(self) -> Sequence[Row[Source, SourceSubscription]]:
        return self.db.execute(
            select(Source, SourceSubscription)
            .join(SourceSubscription, SourceSubscription.source_id == Source.id)
            .where(
                SourceSubscription.user_id == self.user_id,
                SourceSubscription.status.in_(VISIBLE_STATUSES),
            )
            .order_by(Source.name, Source.id)
        ).all()

    def active_source_ids(self) -> list[uuid.UUID]:
        return list(
            self.db.scalars(
                select(SourceSubscription.source_id).where(
                    SourceSubscription.user_id == self.user_id,
                    SourceSubscription.status == "active",
                )
            )
        )

    def active_intervals(self) -> Sequence[Row[uuid.UUID, int]]:
        return self.db.execute(
            select(
                SourceSubscription.source_id, SourceSubscription.interval_hours
            ).where(
                SourceSubscription.user_id == self.user_id,
                SourceSubscription.status == "active",
            )
        ).all()

    def get_subscription_any(self, source_id: uuid.UUID) -> SourceSubscription | None:
        return self.db.scalar(
            select(SourceSubscription).where(
                SourceSubscription.user_id == self.user_id,
                SourceSubscription.source_id == source_id,
            )
        )

    def add_subscription(
        self, source_id: uuid.UUID, *, interval_hours: int, status: str = "active"
    ) -> SourceSubscription:
        subscription = SourceSubscription(
            user_id=self.user_id,
            source_id=source_id,
            status=status,
            interval_hours=interval_hours,
        )
        self.db.add(subscription)
        self.db.flush()
        return subscription

    def runs(self, source_id: uuid.UUID, *, limit: int) -> Sequence[SyncRun]:
        return self.db.scalars(
            select(SyncRun)
            .where(SyncRun.source_id == source_id)
            .order_by(SyncRun.started_at.desc(), SyncRun.id.desc())
            .limit(limit)
        ).all()

    def get_run(self, run_id: uuid.UUID) -> SyncRun | None:
        return self.db.get(SyncRun, run_id)
