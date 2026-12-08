import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class User(IdMixin, TimestampMixin, Base):
    """Identity row. RLS lets the runtime role see only the row of the current
    user (``id = app_current_user_id()``). Lookups before a user context exists
    (login, first-run check, account creation, password change) go through the
    SECURITY DEFINER functions wrapped by the identity repository. The runtime
    role cannot read ``password_hash`` directly, nor update ``role``,
    ``status``, ``email`` or ``password_hash`` (migration 0007)."""

    __tablename__ = "user"
    __table_args__ = (
        CheckConstraint("role in ('owner', 'member')", name="role"),
        CheckConstraint("status in ('active', 'disabled')", name="status"),
        # At most one owner account per installation.
        Index(
            "uq_user_single_owner",
            "role",
            unique=True,
            postgresql_where=text("role = 'owner'"),
        ),
    )

    email: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    # Not readable by the runtime role: never loaded by ORM queries.
    password_hash: Mapped[str] = mapped_column(
        Text, nullable=False, deferred=True, deferred_raiseload=True
    )
    display_name: Mapped[str | None] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="UTC"
    )
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="member"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="active"
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(IdMixin, Base):
    """Server-side session. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "session"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    user_agent: Mapped[str | None] = mapped_column(String(512))


class UserSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint("theme in ('system', 'light', 'dark')", name="theme"),
        CheckConstraint("followup_days between 1 and 90", name="followup_days"),
        CheckConstraint(
            "sync_interval_hours between 1 and 168", name="sync_interval_hours"
        ),
        CheckConstraint(
            "ai_monthly_budget_microusd >= 0", name="ai_budget_non_negative"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    theme: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="system"
    )
    followup_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="7"
    )
    sync_interval_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="6"
    )
    ai_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    ai_monthly_budget_microusd: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default="0"
    )
    matching_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    matching_config_hash: Mapped[str | None] = mapped_column(String(64))
    tone_prefs: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
