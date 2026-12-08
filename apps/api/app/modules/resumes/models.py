"""Résumés: ``resume`` (a named CV), immutable ``resume_version`` rows,
``resume_tailoring`` (a deterministic patch suggestion awaiting review) and
``resume_export`` (rendered PDF/DOCX files of a version).

``resume_version`` is append-only: a ``BEFORE UPDATE`` trigger rejects any
change except setting ``locked_at`` once (when the version is used in a sent
application or message), and the runtime role may only UPDATE that column.
Any edit creates a new version (``parent_version_id`` chain).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin

VERSION_KINDS = ("original_import", "manual", "tailored")
TAILORING_STATUSES = ("open", "materialised", "discarded")
EXPORT_FORMATS = ("pdf", "docx")


def _uid() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )


class Resume(IdMixin, TimestampMixin, Base):
    __tablename__ = "resume"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        Index("ix_resume_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_base: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )


class ResumeVersion(IdMixin, Base):
    __tablename__ = "resume_version"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("resume_id", "version_no"),
        ForeignKeyConstraint(
            ["user_id", "resume_id"],
            ["resume.user_id", "resume.id"],
            ondelete="CASCADE",
            name="fk_resume_version_resume_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "parent_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            name="fk_resume_version_parent_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "source_file_id"],
            ["stored_file.user_id", "stored_file.id"],
            name="fk_resume_version_source_file_same_user",
        ),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        CheckConstraint(
            "kind in ('original_import', 'manual', 'tailored')", name="kind"
        ),
        Index("ix_resume_version_user_id_resume_id", "user_id", "resume_id"),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    resume_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id")
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id")
    )
    # Per-change justification, restored-from, accepted/rejected patches.
    change_notes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ResumeTailoring(IdMixin, TimestampMixin, Base):
    __tablename__ = "resume_tailoring"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "base_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            ondelete="CASCADE",
            name="fk_resume_tailoring_base_version_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "result_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            name="fk_resume_tailoring_result_version_same_user",
        ),
        CheckConstraint(
            "status in ('open', 'materialised', 'discarded')", name="status"
        ),
        Index(
            "ix_resume_tailoring_user_id_base_version_id", "user_id", "base_version_id"
        ),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    base_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id")
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="open"
    )
    engine: Mapped[str] = mapped_column(String(32), nullable=False)
    keywords: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    patches: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    result_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ResumeExport(IdMixin, Base):
    __tablename__ = "resume_export"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "resume_version_id"],
            ["resume_version.user_id", "resume_version.id"],
            ondelete="CASCADE",
            name="fk_resume_export_resume_version_same_user",
        ),
        ForeignKeyConstraint(
            ["user_id", "file_id"],
            ["stored_file.user_id", "stored_file.id"],
            name="fk_resume_export_file_same_user",
        ),
        CheckConstraint("format in ('pdf', 'docx')", name="format"),
        Index(
            "ix_resume_export_user_id_resume_version_id", "user_id", "resume_version_id"
        ),
    )

    user_id: Mapped[uuid.UUID] = _uid()
    resume_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False)
    template: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = ["Resume", "ResumeExport", "ResumeTailoring", "ResumeVersion"]
