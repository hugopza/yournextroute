import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class ProfileVersion(IdMixin, Base):
    """Immutable snapshot of a profile (UPDATE is blocked by a trigger and the
    runtime role has no UPDATE/DELETE grant)."""

    __tablename__ = "profile_version"
    __table_args__ = (
        UniqueConstraint("user_id", "version_no"),
        UniqueConstraint("user_id", "id"),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        CheckConstraint(
            "origin in ('manual', 'import', 'ai_extract_confirmed')", name="origin"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    origin: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="manual"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_profile"
    __table_args__ = (
        # Composite FK: the current version must belong to the same user.
        ForeignKeyConstraint(
            ["user_id", "current_version_id"],
            ["profile_version.user_id", "profile_version.id"],
            name="fk_user_profile_current_version_same_user",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    facts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    preferences: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
