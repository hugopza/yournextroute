"""Jobs (shared catalog, optionally private via ``owner_user_id``), their
per-source provenance and per-user state."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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

JOB_STATUSES = ("open", "closed_evidence", "unknown")
WORKPLACES = ("remote", "hybrid", "onsite", "unknown")


class Job(IdMixin, TimestampMixin, Base):
    """A posting. ``description_html`` is the raw, untrusted source HTML and is
    never returned by the API; ``description_html_safe`` is the nh3 output."""

    __tablename__ = "job"
    __table_args__ = (
        Index("ix_job_company_id", "company_id"),
        Index("ix_job_canonical_url_hash", "canonical_url_hash"),
        Index("ix_job_fingerprint", "fingerprint"),
        Index("ix_job_status_last_seen_at", "status", text("last_seen_at desc")),
        Index("ix_job_owner_user_id", "owner_user_id"),
        CheckConstraint(
            "status in ('open', 'closed_evidence', 'unknown')", name="status"
        ),
        CheckConstraint(
            "workplace in ('remote', 'hybrid', 'onsite', 'unknown')", name="workplace"
        ),
        CheckConstraint(
            "status <> 'closed_evidence' or closed_at is not null",
            name="closed_has_timestamp",
        ),
    )

    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE")
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id", ondelete="SET NULL")
    )
    company_name: Mapped[str | None] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    canonical_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    apply_url: Mapped[str | None] = mapped_column(String(2000))
    location_raw: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(100))
    workplace: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="unknown"
    )
    employment_type: Mapped[str | None] = mapped_column(String(100))
    department: Mapped[str | None] = mapped_column(String(300))
    seniority: Mapped[str | None] = mapped_column(String(32))
    seniority_evidence: Mapped[str | None] = mapped_column(String(200))
    description_html: Mapped[str | None] = mapped_column(Text)
    description_html_safe: Mapped[str | None] = mapped_column(Text)
    description_text: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="open"
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Which rule closed the job, e.g. {"rule": "absent_from_full_listing", ...}.
    closed_evidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # sha256(company | title | location): a candidate signal only, never a merge key.
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    possible_duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id", ondelete="SET NULL")
    )


class JobSource(IdMixin, TimestampMixin, Base):
    """Provenance of a job in one source. ``(source_id, external_id)`` is the
    primary identity; all provenances of a job are kept."""

    __tablename__ = "job_source"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id"),
        Index("ix_job_source_job_id", "job_id"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    endpoint: Mapped[str | None] = mapped_column(String(2000))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    missing_runs: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    gone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


USER_JOB_STATES = ("new", "saved", "dismissed")


class UserJob(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_job"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id"),
        UniqueConstraint("user_id", "id"),
        Index("ix_user_job_user_id_state", "user_id", "state"),
        CheckConstraint("state in ('new', 'saved', 'dismissed')", name="state"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id", ondelete="CASCADE"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, server_default="new")
    state_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
