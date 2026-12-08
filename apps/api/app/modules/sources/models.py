"""Sources (shared catalog), private subscriptions and sync runs."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

SOURCE_TYPES = ("greenhouse", "ashby", "lever", "manual")
SYNCABLE_SOURCE_TYPES = frozenset({"greenhouse", "ashby"})
SOURCE_HEALTH = ("unknown", "ok", "degraded", "failing", "unsupported")


class Source(IdMixin, TimestampMixin, Base):
    """One public board. Runs once regardless of how many users subscribe."""

    __tablename__ = "source"
    __table_args__ = (
        UniqueConstraint("source_type", "board_token"),
        CheckConstraint(
            "source_type in ('greenhouse', 'ashby', 'lever', 'manual')",
            name="source_type",
        ),
        CheckConstraint(
            "health in ('unknown', 'ok', 'degraded', 'failing', 'unsupported')",
            name="health",
        ),
        CheckConstraint(
            "source_type = 'manual' or board_token is not null",
            name="board_token_required",
        ),
        Index("ix_source_company_id", "company_id"),
    )

    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    board_token: Mapped[str | None] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    # Non-secret connector configuration (e.g. verified company display name).
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id", ondelete="SET NULL")
    )
    health: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="unknown"
    )
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    last_error: Mapped[str | None] = mapped_column(Text)


SUBSCRIPTION_STATUSES = ("active", "paused", "removed")


class SourceSubscription(IdMixin, TimestampMixin, Base):
    __tablename__ = "source_subscription"
    __table_args__ = (
        UniqueConstraint("user_id", "source_id"),
        UniqueConstraint("user_id", "id"),
        CheckConstraint("status in ('active', 'paused', 'removed')", name="status"),
        CheckConstraint("interval_hours between 1 and 168", name="interval_hours"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="active"
    )
    interval_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="6"
    )


SYNC_TRIGGERS = ("schedule", "manual", "import")
SYNC_STATUSES = ("running", "succeeded", "partial", "failed")


class SyncRun(IdMixin, Base):
    """Lifecycle and counts of one fetch of one source. Shared (visible to the
    source's subscribers); holds no private data."""

    __tablename__ = "sync_run"
    __table_args__ = (
        Index(
            "uq_sync_run_one_running_per_source",
            "source_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
        Index("ix_sync_run_source_id_started_at", "source_id", text("started_at desc")),
        CheckConstraint("trigger in ('schedule', 'manual', 'import')", name="trigger"),
        CheckConstraint(
            "status in ('running', 'succeeded', 'partial', 'failed')", name="status"
        ),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    trigger: Mapped[str] = mapped_column(String(16), nullable=False)
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_full_listing: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    fetched_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    created_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    updated_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    unchanged_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    closed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    reopened_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    item_error_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    # [{"code", "message", "http_status", "item_index"}] from the connector (no secrets).
    errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
