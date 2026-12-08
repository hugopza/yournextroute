from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.ids import uuid7
from app.core.security.passwords import (
    burn_verification_time,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.core.security.tokens import hash_token, new_session_token
from app.db.session import set_context
from app.modules.identity import repo
from app.modules.identity.models import AuthSession, User, UserSettings
from app.modules.identity.schemas import NewAccount, SettingsUpdate
from app.modules.profile import service as profile_service
from app.modules.profile.repo import ProfileRepo

# Persist sliding-expiry refreshes at most this often per session.
SESSION_TOUCH_INTERVAL = timedelta(minutes=5)


class SetupNotAllowedError(Exception):
    """First-run setup is only possible while no user exists."""


class EmailTakenError(Exception):
    pass


class InvalidPasswordError(Exception):
    """The current password given for a password change is wrong."""


@dataclass(frozen=True)
class IssuedSession:
    token: str
    expires_at: datetime
    user: User


def setup_required(db: Session) -> bool:
    return not repo.users_exist(db)


def _create_user(db: Session, request: NewAccount, *, role: str) -> User:
    if repo.lookup_credentials(db, request.email) is not None:
        raise EmailTakenError
    user_id = uuid7()
    try:
        with db.begin_nested():
            repo.create_user(
                db,
                user_id=user_id,
                email=request.email,
                password_hash=hash_password(request.password.get_secret_value()),
                display_name=request.display_name,
                timezone=request.timezone,
                role=role,
            )
    except IntegrityError as exc:  # concurrent insert of the same email/owner
        raise EmailTakenError from exc
    set_context(db, user_id=user_id)
    user = repo.get_user_by_id(db, user_id)
    assert user is not None
    repo.SettingsRepo(db, user.id).create_default()
    profile_service.create_empty_profile(ProfileRepo(db, user.id))
    return user


def create_owner(db: Session, request: NewAccount) -> User:
    """Create the single owner account; only on an empty installation."""
    repo.lock_user_creation(db)
    if repo.users_exist(db):
        raise SetupNotAllowedError
    return _create_user(db, request, role="owner")


def setup_owner(
    db: Session, request: NewAccount, *, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    user = create_owner(db, request)
    return issue_session(db, user, ttl=ttl, user_agent=user_agent)


def change_password(
    db: Session,
    user: User,
    *,
    current_password: str,
    new_password: str,
    ttl: timedelta,
    user_agent: str | None,
) -> IssuedSession:
    """Verify the current password, store the new one and revoke every session
    of the user (including the current one, which is replaced by a new one)."""
    credentials = repo.lookup_credentials(db, user.email)
    if credentials is None or not verify_password(
        credentials.password_hash, current_password
    ):
        raise InvalidPasswordError
    set_context(db, user_id=user.id)
    repo.set_password_hash(db, hash_password(new_password))
    repo.delete_user_sessions(db, user.id)
    return issue_session(db, user, ttl=ttl, user_agent=user_agent)


def register_member(
    db: Session, request: NewAccount, *, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    repo.lock_user_creation(db)
    if not repo.users_exist(db):
        raise SetupNotAllowedError  # the first account must go through setup
    user = _create_user(db, request, role="member")
    return issue_session(db, user, ttl=ttl, user_agent=user_agent)


def authenticate(db: Session, email: str, password: str) -> User | None:
    credentials = repo.lookup_credentials(db, email.strip().lower())
    if credentials is None:
        burn_verification_time(password)
        return None
    if not verify_password(credentials.password_hash, password):
        return None
    if credentials.status != "active":
        return None
    set_context(db, user_id=credentials.user_id)
    if needs_rehash(credentials.password_hash):
        repo.set_password_hash(db, hash_password(password))
    return repo.get_user_by_id(db, credentials.user_id)


def issue_session(
    db: Session, user: User, *, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    now = utcnow()
    set_context(db, user_id=user.id)
    repo.delete_expired_sessions(db, user.id, now)
    token = new_session_token()
    expires_at = now + ttl
    repo.add_session(
        db,
        AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            last_seen_at=now,
            expires_at=expires_at,
            user_agent=(user_agent or "")[:512] or None,
        ),
    )
    user.last_login_at = now
    db.flush()
    return IssuedSession(token=token, expires_at=expires_at, user=user)


def resolve_session(db: Session, token: str) -> tuple[AuthSession, User] | None:
    """Find a live session for ``token`` and bind ``db`` to its user."""
    token_hash = hash_token(token)
    set_context(db, token_hash=token_hash)
    auth_session = repo.get_session_by_token_hash(db, token_hash)
    if auth_session is None or auth_session.expires_at <= utcnow():
        return None
    set_context(db, user_id=auth_session.user_id)
    user = repo.get_user_by_id(db, auth_session.user_id)
    if user is None or user.status != "active":
        return None
    return auth_session, user


def touch_session(db: Session, auth_session: AuthSession, *, ttl: timedelta) -> bool:
    """Sliding expiry. Returns True when the expiry was extended (the caller
    then re-sends the cookie with the new Max-Age)."""
    now = utcnow()
    if now - auth_session.last_seen_at < SESSION_TOUCH_INTERVAL:
        return False
    auth_session.last_seen_at = now
    auth_session.expires_at = now + ttl
    db.flush()
    return True


def logout(db: Session, token: str) -> None:
    token_hash = hash_token(token)
    set_context(db, token_hash=token_hash)
    repo.delete_session_by_token_hash(db, token_hash)


def get_settings(db: Session, user: User) -> UserSettings:
    settings_repo = repo.SettingsRepo(db, user.id)
    return settings_repo.get() or settings_repo.create_default()


def update_settings(db: Session, user: User, update: SettingsUpdate) -> UserSettings:
    settings = get_settings(db, user)
    for field, value in update.model_dump(
        exclude_unset=True, exclude_none=True
    ).items():
        setattr(settings, field, value)
    db.flush()
    db.refresh(settings)
    return settings
