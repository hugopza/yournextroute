"""Postgres session-level advisory locks.

A lock is held on a dedicated connection for as long as the context is open
and released explicitly (or by Postgres when the connection dies), so a crash
can never leave a source locked forever.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.engine import Engine

# Two-key advisory locks: (class, object). Classes are arbitrary constants
# private to this application.
SOURCE_SYNC_LOCK_CLASS = 0x594E5201
SCHEDULER_LEADER_LOCK_CLASS = 0x594E5202
SCHEDULER_LEADER_LOCK_OBJECT = 1


@contextmanager
def source_sync_lock(engine: Engine, source_id: uuid.UUID) -> Iterator[bool]:
    """Yield True if this process now holds the sync lock for ``source_id``."""
    params = {"c": SOURCE_SYNC_LOCK_CLASS, "s": str(source_id)}
    with engine.connect() as conn:
        acquired = bool(
            conn.execute(
                text("select pg_try_advisory_lock(:c, hashtext(:s))"), params
            ).scalar_one()
        )
        conn.commit()
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    conn.execute(
                        text("select pg_advisory_unlock(:c, hashtext(:s))"), params
                    )
                    conn.commit()
                except Exception:
                    # Never return a connection that may still hold the lock.
                    conn.invalidate()
                    raise
