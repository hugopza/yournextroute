"""Identity persistence.

``user`` is RLS-protected (only the current user's row is visible) and the
runtime role has no INSERT and only narrow column grants on it, so every access
that happens before a user context exists goes through the SECURITY DEFINER
functions of migration 0007, wrapped here. ``session`` and ``user_settings``
are RLS-protected; :class:`SettingsRepo` is bound to one user.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.modules.identity.models import AuthSession, User, UserSettings

# Serialises first-run setup / registration so "no users yet" cannot race.
_USER_CREATION_LOCK_KEY = 0x594E5201


@dataclass(frozen=True)
class Credentials:
    user_id: uuid.UUID
    password_hash: str
    status: str


def lock_user_creation(db: Session) -> None:
    db.execute(text("select pg_advisory_xact_lock(:k)"), {"k": _USER_CREATION_LOCK_KEY})


def users_exist(db: Session) -> bool:
    return bool(db.scalar(text("select auth_users_exist()")))


def lookup_credentials(db: Session, email: str) -> Credentials | None:
    row = db.execute(
        text("select id, password_hash, status from auth_lookup_user(:email)"),
        {"email": email},
    ).first()
    if row is None:
        return None
    return Credentials(
        user_id=row.id, password_hash=row.password_hash, status=row.status
    )


def active_user_ids(db: Session) -> list[uuid.UUID]:
    return list(db.scalars(text("select app_active_user_ids()")))


def create_user(
    db: Session,
    *,
    user_id: uuid.UUID,
    email: str,
    password_hash: str,
    display_name: str | None,
    timezone: str,
    role: str,
) -> None:
    db.execute(
        text(
            "select auth_create_user(:id, :email, :password_hash, :display_name, "
            ":timezone, :role)"
        ),
        {
            "id": user_id,
            "email": email,
            "password_hash": password_hash,
            "display_name": display_name,
            "timezone": timezone,
            "role": role,
        },
    )


def set_password_hash(db: Session, password_hash: str) -> None:
    """Change the password of the user bound to ``db`` (RLS context)."""
    db.execute(
        text("select auth_set_password_hash(:password_hash)"),
        {"password_hash": password_hash},
    )


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    """Visible only when ``db`` is bound to ``user_id`` (RLS)."""
    return db.get(User, user_id)


def get_session_by_token_hash(db: Session, token_hash: str) -> AuthSession | None:
    # RLS only exposes this row when app.session_token_hash matches it.
    return db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))


def add_session(db: Session, auth_session: AuthSession) -> AuthSession:
    db.add(auth_session)
    db.flush()
    return auth_session


def delete_session_by_token_hash(db: Session, token_hash: str) -> None:
    db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash))


def delete_user_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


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
