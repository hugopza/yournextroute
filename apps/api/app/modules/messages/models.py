"""Draft messages (private). Generated from deterministic templates (no AI)
or written by the user; sending is always manual -- ``used`` only records
that the user sent it."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

CHANNELS = ("email", "linkedin_invite", "linkedin_message", "cover_letter", "follow_up")
STATUSES = ("draft", "used")


class DraftMessage(IdMixin, TimestampMixin, Base):
    __tablename__ = "draft_message"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["application.user_id", "application.id"],
            ondelete="CASCADE",
            name="fk_draft_message_application_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "contact_id"],
            ["contact.user_id", "contact.id"],
            # Migration: ON DELETE SET NULL (contact_id) -- PostgreSQL 15+.
            name="fk_draft_message_contact_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "attached_cv_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            name="fk_draft_message_attached_cv_same_user",
        ),
        CheckConstraint(
            "channel in ('email', 'linkedin_invite', 'linkedin_message', "
            "'cover_letter', 'follow_up')",
            name="channel",
        ),
        CheckConstraint("status in ('draft', 'used')", name="status"),
        CheckConstraint("origin in ('template', 'manual')", name="origin"),
        Index("ix_draft_message_user_id_application_id", "user_id", "application_id"),
        Index("ix_draft_message_user_id_company_id", "user_id", "company_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    application_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id")
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    attached_cv_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    origin: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="template"
    )
    template_version: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(
        String(8), nullable=False, server_default="en"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="draft"
    )
    # Placeholders left for the user, missing information, checks.
    meta: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


__all__ = ["DraftMessage"]
