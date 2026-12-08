from sqlalchemy import create_engine, pool

from alembic import context
from app.core.config import Settings
from app.db.base import Base


def run_migrations() -> None:
    database_url = Settings().database_url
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
    finally:
        engine.dispose()


run_migrations()
