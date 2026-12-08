"""Engine, sessions and the per-transaction RLS context.

Every transaction opened by a session from :class:`Database` starts with
``set_config('app.user_id', ..., true)`` and
``set_config('app.session_token_hash', ..., true)`` taken from ``session.info``.
The settings are transaction-local, so a pooled connection can never carry one
user's context into another request. A session without a bound user sees no
private rows (fail-closed RLS).

Every new connection is checked: if the connected role is a superuser, has
BYPASSRLS, or owns relations in ``public`` (owners bypass RLS unless FORCE is
set) -- directly or through (transitive) membership in a role that does -- the
connection is refused. ``pg_has_role(..., 'MEMBER')`` covers both inherited
privileges and roles reachable with ``SET ROLE``.

Engines use ``hide_parameters=True`` so bound values (profile content, emails,
password hashes) never appear in SQLAlchemy exception messages or logs.
"""

import uuid
from typing import Any

from sqlalchemy import Connection, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

USER_ID_KEY = "user_id"
TOKEN_HASH_KEY = "session_token_hash"

_SET_CONTEXT = text(
    "select set_config('app.user_id', :user_id, true), "
    "set_config('app.session_token_hash', :token_hash, true)"
)


class UnsafeDatabaseRoleError(RuntimeError):
    """The runtime connection uses a role that could bypass row-level security."""


_ROLE_CHECK_SQL = """
select current_user::text,
       exists (select 1 from pg_roles r
               where (r.rolsuper or r.rolbypassrls)
                 and pg_has_role(current_user, r.oid, 'MEMBER')),
       exists (select 1 from pg_class c
               join pg_namespace n on n.oid = c.relnamespace
               where n.nspname = 'public'
                 and c.relkind in ('r', 'p', 'v', 'm', 'f')
                 and pg_has_role(current_user, c.relowner, 'MEMBER'))
"""


def _check_runtime_role(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute(_ROLE_CHECK_SQL)
        rolname, bypass, owns_relations = cursor.fetchone()
    finally:
        cursor.close()
    dbapi_connection.commit()
    if bypass or owns_relations:
        raise UnsafeDatabaseRoleError(
            f"Role '{rolname}' can bypass row-level security (superuser, BYPASSRLS or "
            "relation owner, directly or through role membership). Set "
            "APP_DATABASE_URL to the non-owner runtime role (ynr_app)."
        )


def _apply_context(session: Session, connection: Connection) -> None:
    user_id = session.info.get(USER_ID_KEY)
    token_hash = session.info.get(TOKEN_HASH_KEY)
    connection.execute(
        _SET_CONTEXT,
        {"user_id": str(user_id) if user_id else "", "token_hash": token_hash or ""},
    )


def _after_begin(
    session: Session, _tx: SessionTransaction, connection: Connection
) -> None:
    _apply_context(session, connection)


class Database:
    def __init__(self, url: str, *, check_role: bool = True) -> None:
        self.engine: Engine = create_engine(
            url, pool_pre_ping=True, hide_parameters=True
        )
        if check_role:
            event.listen(self.engine, "connect", _check_runtime_role)
        self._sessionmaker = sessionmaker(self.engine, expire_on_commit=False)
        event.listen(self._sessionmaker, "after_begin", _after_begin)

    def session(self, *, user_id: uuid.UUID | None = None) -> Session:
        session = self._sessionmaker()
        if user_id is not None:
            session.info[USER_ID_KEY] = user_id
        return session

    def dispose(self) -> None:
        self.engine.dispose()


def set_context(
    session: Session,
    *,
    user_id: uuid.UUID | None = None,
    token_hash: str | None = None,
) -> None:
    """Bind the session (current and future transactions) to a user and/or a
    presented session token hash, applying it immediately."""
    if user_id is not None:
        session.info[USER_ID_KEY] = user_id
    if token_hash is not None:
        session.info[TOKEN_HASH_KEY] = token_hash
    _apply_context(session, session.connection())


def bound_user_id(session: Session) -> uuid.UUID | None:
    value = session.info.get(USER_ID_KEY)
    return value if isinstance(value, uuid.UUID) else None
