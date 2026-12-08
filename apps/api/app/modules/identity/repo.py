"""Identity persistence.

``user`` is not RLS-protected (login needs it before a user context exists),
so these functions are the only sanctioned access path. ``session`` and
``user_settings`` are RLS-protected; :class:`SettingsRepo` is bound to one user.
"""

import uuid
from datetime import datetime

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.modules.identity.models import AuthSession, User, UserSettings

# Serialises first-run setup / registration so "no users yet" cannot race.
_USER_CREATION_LOCK_KEY = 0x594E5201


def lock_user_creation(db: Session) -> None:
    db.execute(text("select pg_advisory_xact_lock(:k)"), {"k": _USER_CREATION_LOCK_KEY})


def count_users(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User)) or 0


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    return db.get(User, user_id)


def add_user(db: Session, user: User) -> User:
    db.add(user)
    db.flush()
    return user


def get_session_by_token_hash(db: Session, token_hash: str) -> AuthSession | None:
    # RLS only exposes this row when app.session_token_hash matches it.
    return db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))


def add_session(db: Session, auth_session: AuthSession) -> AuthSession:
    db.add(auth_session)
    db.flush()
    return auth_session


def delete_session_by_token_hash(db: Session, token_hash: str) -> None:
    db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash))


def delete_expired_sessions(db: Session, user_id: uuid.UUID, now: datetime) -> None:
    db.execute(
        delete(AuthSession).where(
            AuthSession.user_id == user_id, AuthSession.expires_at <= now
        )
    )


class SettingsRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    def get(self) -> UserSettings | None:
        return self.db.scalar(
            select(UserSettings).where(UserSettings.user_id == self.user_id)
        )

    def create_default(self) -> UserSettings:
        settings = UserSettings(user_id=self.user_id)
        self.db.add(settings)
        self.db.flush()
        self.db.refresh(settings)
        return settings
