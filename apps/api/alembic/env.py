"""Alembic environment.

Migrations run as the owner/migrator role from ``DATABASE_URL`` (locally the
compose superuser ``ynr``). After an online upgrade, if ``APP_DATABASE_URL`` is
set, the runtime role ``ynr_app`` (created NOLOGIN by migration 0002) is given
LOGIN and the password from that URL, so local setup is a single command.

Programmatic callers (tests) may override both URLs through
``config.attributes["database_url"]`` / ``config.attributes["app_database_url"]``.
"""

from sqlalchemy import Connection, create_engine, make_url, pool, text

from alembic import context
from app.core.config import Settings
from app.db import models  # noqa: F401  (populate metadata)
from app.db.base import Base
from app.db.rls import APP_ROLE


def _sync_app_role_login(connection: Connection, app_database_url: str) -> None:
    url = make_url(app_database_url)
    if url.username != APP_ROLE:
        raise RuntimeError(
            f"APP_DATABASE_URL must connect as the '{APP_ROLE}' role (got '{url.username}')."
        )
    exists = connection.execute(
        text("select 1 from pg_roles where rolname = :r"), {"r": APP_ROLE}
    ).scalar()
    if not exists or not url.password:
        return
    statement = connection.execute(
        text(
            "select format('ALTER ROLE %I WITH LOGIN PASSWORD %L', cast(:r as text), cast(:p as text))"
        ),
        {"r": APP_ROLE, "p": url.password},
    ).scalar_one()
    connection.exec_driver_sql(statement)


def run_migrations() -> None:
    config = context.config
    settings = Settings()
    database_url = config.attributes.get("database_url") or settings.database_url
    app_database_url = (
        config.attributes.get("app_database_url") or settings.app_database_url
    )
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before running Alembic migrations.")

    if context.is_offline_mode():
        context.configure(
            url=database_url,
            target_metadata=Base.metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(database_url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
            if app_database_url:
                with connection.begin():
                    _sync_app_role_login(connection, app_database_url)
    finally:
        engine.dispose()


run_migrations()
