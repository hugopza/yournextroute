"""Request dependencies: the per-request DB session and the authenticated,
user-bound context. Routes reach private data only through ``CurrentAuth``."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import Database
from app.modules.identity import service
from app.modules.identity.models import AuthSession, User


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_database(request: Request) -> Database:
    database: Database | None = request.app.state.database
    if database is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    return database


def get_db(database: Annotated[Database, Depends(get_database)]) -> Iterator[Session]:
    """One transaction per request: committed when the endpoint returns,
    rolled back on any exception (scope="function" => before the response)."""
    db = database.session()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


AppSettings = Annotated[Settings, Depends(get_settings)]
DbSession = Annotated[Session, Depends(get_db, scope="function")]


def session_ttl(settings: Settings) -> timedelta:
    return timedelta(days=settings.session_ttl_days)


def set_session_cookie(
    response: Response, settings: Settings, token: str, expires_at: datetime
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=int(session_ttl(settings).total_seconds()),
        expires=expires_at,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: AuthSession
    db: Session  # bound to ``user`` (RLS context set for every transaction)


_UNAUTHENTICATED = HTTPException(status_code=401, detail="Not authenticated.")


def get_auth(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> AuthContext:
    token = request.cookies.get(settings.session_cookie_name)
    if not token or len(token) > 256:
        raise _UNAUTHENTICATED
    resolved = service.resolve_session(db, token)
    if resolved is None:
        raise _UNAUTHENTICATED
    auth_session, user = resolved
    if service.touch_session(db, auth_session, ttl=session_ttl(settings)):
        set_session_cookie(response, settings, token, auth_session.expires_at)
    return AuthContext(user=user, session=auth_session, db=db)


CurrentAuth = Annotated[AuthContext, Depends(get_auth)]
