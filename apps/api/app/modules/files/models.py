import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin

FILE_KINDS = ("cv_upload", "cv_export")


class StoredFile(IdMixin, Base):
    """Private file metadata; the bytes live in :mod:`app.core.storage`.
    Rows are immutable (trigger) -- a file never changes after upload."""

    __tablename__ = "stored_file"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("storage_key"),
        Index("ix_stored_file_user_id_sha256", "user_id", "sha256"),
        CheckConstraint("kind in ('cv_upload', 'cv_export')", name="kind"),
        CheckConstraint("size_bytes >= 0", name="size_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = ["StoredFile"]
