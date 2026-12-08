"""Companies (shared catalog, optionally private via ``owner_user_id``),
per-user company state and private contacts."""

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

ATS_TYPES = (
    "greenhouse",
    "ashby",
    "lever",
    "personio",
    "workable",
    "teamtailor",
    "smartrecruiters",
    "recruitee",
    "other",
    "unknown",
)


class Company(IdMixin, TimestampMixin, Base):
    """Shared catalog row (``owner_user_id`` NULL) or a private manual entry
    visible only to its owner. RLS policy ``company_visibility`` enforces the
    same rule as the repositories."""

    __tablename__ = "company"
    __table_args__ = (
        Index(
            "uq_company_shared_domain",
            "domain",
            unique=True,
            postgresql_where=text("owner_user_id is null and domain is not null"),
        ),
        Index("ix_company_name_norm", "name_norm"),
        Index("ix_company_owner_user_id", "owner_user_id"),
        CheckConstraint(
            "ats_type is null or ats_type in ("
            + ", ".join(f"'{t}'" for t in ATS_TYPES)
            + ")",
            name="ats_type",
        ),
    )

    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    name_norm: Mapped[str] = mapped_column(String(300), nullable=False)
    website: Mapped[str | None] = mapped_column(String(2000))
    domain: Mapped[str | None] = mapped_column(String(253))
    description: Mapped[str | None] = mapped_column(Text)
    sector: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(100))
    careers_url: Mapped[str | None] = mapped_column(String(2000))
    linkedin_company_url: Mapped[str | None] = mapped_column(String(2000))
    ats_type: Mapped[str | None] = mapped_column(String(32))
    ats_token: Mapped[str | None] = mapped_column(String(128))
    ats_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    is_startup: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    founded_year: Mapped[int | None] = mapped_column(Integer)
    size_hint: Mapped[str | None] = mapped_column(String(100))
    stage: Mapped[str | None] = mapped_column(String(200))
    tech_tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # Where public facts came from: {"sources": [url, ...], "imported_at": ...}.
    provenance: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class UserCompany(IdMixin, TimestampMixin, Base):
    """A user's private state for a company (watch flag, notes, fit reason)."""

    __tablename__ = "user_company"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id"),
        UniqueConstraint("user_id", "id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id", ondelete="CASCADE"), nullable=False
    )
    watching: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    notes: Mapped[str | None] = mapped_column(Text)
    fit_reason: Mapped[str | None] = mapped_column(Text)


CONTACT_KINDS = ("generic_email", "person")
CONTACT_VERIFICATION = ("verified", "unverified", "inferred")
CONTACT_CONFIDENCE = ("high", "medium", "low")


class Contact(IdMixin, TimestampMixin, Base):
    """Third-party contact details: private per user, always with provenance.
    ``inferred`` addresses must be labelled as such and never used unreviewed."""

    __tablename__ = "contact"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        Index("ix_contact_user_id_company_id", "user_id", "company_id"),
        Index(
            "uq_contact_user_company_email",
            "user_id",
            "company_id",
            text("lower(email)"),
            unique=True,
            postgresql_where=text("email is not null"),
        ),
        CheckConstraint(
            "kind in ('generic_email', 'person')",
            name="kind",
        ),
        CheckConstraint(
            "verification in ('verified', 'unverified', 'inferred')",
            name="verification",
        ),
        CheckConstraint(
            "confidence is null or confidence in ('high', 'medium', 'low')",
            name="confidence",
        ),
        CheckConstraint("name is not null or email is not null", name="name_or_email"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str | None] = mapped_column(String(300))
    role: Mapped[str | None] = mapped_column(String(300))
    email: Mapped[str | None] = mapped_column(String(320))
    profile_url: Mapped[str | None] = mapped_column(String(2000))
    verification: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="unverified"
    )
    confidence: Mapped[str | None] = mapped_column(String(16))
    source_url: Mapped[str | None] = mapped_column(String(2000))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


__all__ = ["Company", "Contact", "UserCompany"]
