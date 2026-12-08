"""Applications CRM tables (all private, owner RLS).

``application_event`` is append-only (no UPDATE/DELETE grant for the runtime
role and a ``BEFORE UPDATE`` trigger). ``application.status`` and its date
columns are a projection rebuilt from non-reverted events
(:mod:`app.modules.applications.projection`). An event is reverted when a
``reverted`` event points at it through ``reverts_event_id``.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

STATUSES = (
    "saved",
    "preparing",
    "sent",
    "replied",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "closed",
)
TERMINAL_STATUSES = frozenset({"rejected", "withdrawn", "closed"})
CHANNELS = ("email", "linkedin", "web", "other")
ORIGINS = ("manual", "gmail", "ai", "system")
EVENT_TYPES = (
    "created",
    "status_changed",
    "sent",
    "reply_human",
    "reply_auto",
    "bounce",
    "interview_scheduled",
    "note",
    "follow_up_due",
    "contact_added",
    "contact_removed",
    "reverted",
)
FOLLOW_UP_STATUSES = ("open", "done", "cancelled")


def _uid() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )


class Application(IdMixin, TimestampMixin, Base):
    __tablename__ = "application"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        Index("ix_application_user_id_status", "user_id", "status"),
        Index("ix_application_user_id_company_id", "user_id", "company_id"),
        Index(
            "uq_application_active_job",
            "user_id",
            "job_id",
            unique=True,
            postgresql_where=text(
                "job_id is not null and status not in ('rejected', 'withdrawn', 'closed')"
            ),
        ),
        ForeignKeyConstraint(
            ["user_id", "resume_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            name="fk_application_resume_version_same_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id"), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id")
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="saved"
    )
    status_origin: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="manual"
    )
    channels: Mapped[list[str]] = mapped_column(
        ARRAY(String(16)), nullable=False, server_default=text("'{}'::varchar[]")
    )
    # Free label for the CV sent (kept for applications logged before
    # résumé versions existed); ``resume_version_id`` is the structured link.
    cv_label: Mapped[str | None] = mapped_column(String(300))
    # The résumé version sent with this application (locked once sent).
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    notes: Mapped[str | None] = mapped_column(Text)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_human_reply_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ApplicationContact(IdMixin, TimestampMixin, Base):
    __tablename__ = "application_contact"
    __table_args__ = (
        UniqueConstraint("user_id", "application_id", "contact_id"),
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["application.user_id", "application.id"],
            ondelete="CASCADE",
            name="fk_application_contact_application_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "contact_id"],
            ["contact.user_id", "contact.id"],
            ondelete="CASCADE",
            name="fk_application_contact_contact_same_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # Role of the contact in this process (recruiter, hiring manager, referrer...).
    role: Mapped[str | None] = mapped_column(String(100))


class ApplicationEvent(IdMixin, Base):
    __tablename__ = "application_event"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["application.user_id", "application.id"],
            ondelete="CASCADE",
            name="fk_application_event_application_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "reverts_event_id"],
            ["application_event.user_id", "application_event.id"],
            name="fk_application_event_reverts_same_user",
        ),
        UniqueConstraint(
            "user_id",
            "application_id",
            "id",
            name="uq_application_event_user_id_application_id_id",
        ),
        ForeignKeyConstraint(
            ["user_id", "application_id", "reverts_event_id"],
            [
                "application_event.user_id",
                "application_event.application_id",
                "application_event.id",
            ],
            name="fk_application_event_reverts_same_application",
        ),
        Index(
            "ix_application_event_application_id_occurred_at",
            "application_id",
            "occurred_at",
        ),
        Index(
            "ix_application_event_user_id_type_occurred_at",
            "user_id",
            "type",
            "occurred_at",
        ),
        Index(
            "uq_application_event_reverts_event_id",
            "reverts_event_id",
            unique=True,
            postgresql_where=text("reverts_event_id is not null"),
        ),
        ForeignKeyConstraint(
            ["user_id", "resume_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            name="fk_application_event_resume_version_same_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    origin: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="manual"
    )
    channel: Mapped[str | None] = mapped_column(String(16))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str | None] = mapped_column(String(16))
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    explanation: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    reverts_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # ``sent`` events: the résumé version that went out (locked).
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class FollowUpTask(IdMixin, TimestampMixin, Base):
    __tablename__ = "follow_up_task"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["application.user_id", "application.id"],
            ondelete="CASCADE",
            name="fk_follow_up_task_application_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "source_event_id"],
            ["application_event.user_id", "application_event.id"],
            name="fk_follow_up_task_source_event_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "cancelled_by_event_id"],
            ["application_event.user_id", "application_event.id"],
            name="fk_follow_up_task_cancelled_by_event_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "application_id", "source_event_id"],
            [
                "application_event.user_id",
                "application_event.application_id",
                "application_event.id",
            ],
            name="fk_follow_up_task_source_event_id_same_application",
        ),
        ForeignKeyConstraint(
            ["user_id", "application_id", "cancelled_by_event_id"],
            [
                "application_event.user_id",
                "application_event.application_id",
                "application_event.id",
            ],
            name="fk_follow_up_task_cancelled_by_event_id_same_application",
        ),
        Index(
            "uq_follow_up_task_open_application",
            "application_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_follow_up_task_user_id_status_due_at", "user_id", "status", "due_at"),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    # The ``sent`` event this follow-up belongs to.
    source_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    original_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="open"
    )
    origin: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="system"
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(32))
    cancelled_by_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyRequest(IdMixin, Base):
    """A reserved client idempotency key with the fingerprint of the request
    that claimed it and the result to replay."""

    __tablename__ = "idempotency_request"
    __table_args__ = (
        UniqueConstraint("user_id", "key"),
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["application.user_id", "application.id"],
            ondelete="CASCADE",
            name="fk_idempotency_request_application_same_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    application_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = [
    "Application",
    "ApplicationContact",
    "ApplicationEvent",
    "FollowUpTask",
    "IdempotencyRequest",
]
