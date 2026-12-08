"""Profile persistence, bound to one user. Every query filters by ``user_id``
(RLS enforces the same rule underneath)."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.profile.models import ProfileVersion, UserProfile


class ProfileRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    def get(self, *, for_update: bool = False) -> UserProfile | None:
        stmt = select(UserProfile).where(UserProfile.user_id == self.user_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def create_empty(self) -> UserProfile:
        profile = UserProfile(user_id=self.user_id, facts={}, preferences={})
        self.db.add(profile)
        self.db.flush()
        self.db.refresh(profile)
        return profile

    def get_version(self, version_id: uuid.UUID) -> ProfileVersion | None:
        return self.db.scalar(
            select(ProfileVersion).where(
                ProfileVersion.user_id == self.user_id, ProfileVersion.id == version_id
            )
        )

    def max_version_no(self) -> int:
        return (
            self.db.scalar(
                select(func.max(ProfileVersion.version_no)).where(
                    ProfileVersion.user_id == self.user_id
                )
            )
            or 0
        )

    def add_version(
        self,
        *,
        version_no: int,
        facts: dict[str, Any],
        preferences: dict[str, Any],
        content_hash: str,
        origin: str,
    ) -> ProfileVersion:
        version = ProfileVersion(
            user_id=self.user_id,
            version_no=version_no,
            facts=facts,
            preferences=preferences,
            content_hash=content_hash,
            origin=origin,
        )
        self.db.add(version)
        self.db.flush()
        self.db.refresh(version)
        return version

    def list_versions(
        self, *, before_version_no: int | None, limit: int
    ) -> Sequence[ProfileVersion]:
        stmt = select(ProfileVersion).where(ProfileVersion.user_id == self.user_id)
        if before_version_no is not None:
            stmt = stmt.where(ProfileVersion.version_no < before_version_no)
        stmt = stmt.order_by(ProfileVersion.version_no.desc()).limit(limit)
        return self.db.scalars(stmt).all()
