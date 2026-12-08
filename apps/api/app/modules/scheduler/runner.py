"""In-process scheduler (ARCHITECTURE §6).

One APScheduler ``BackgroundScheduler`` per process, started from the FastAPI
lifespan when ``SCHEDULER_ENABLED=true``. Only the leader schedules: leadership
is a Postgres session advisory lock held on a dedicated connection for the
process lifetime. A standby retries on every tick, so it takes over when the
leader's connection dies. What is due is decided by SQL (``due_source_ids``),
so restarts and duplicate ticks are harmless; each source sync is additionally
guarded by its own advisory lock.
"""

import logging
import threading
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.db.session import Database
from app.modules.sources import service as sources
from app.modules.sources.locks import (
    SCHEDULER_LEADER_LOCK_CLASS,
    SCHEDULER_LEADER_LOCK_OBJECT,
)
from app.modules.sources.service import SyncRunner

log = logging.getLogger(__name__)


class LeaderLock:
    def __init__(self, database: Database) -> None:
        self._database = database
        self._conn: Connection | None = None
        self._mutex = threading.Lock()

    @property
    def held(self) -> bool:
        return self._conn is not None

    def ensure(self) -> bool:
        """Return True if this process is (still, or now) the leader."""
        with self._mutex:
            if self._conn is not None:
                try:
                    self._conn.execute(text("select 1"))
                    self._conn.commit()
                    return True
                except Exception:
                    log.warning("scheduler leader connection lost")
                    self._drop()
            conn = self._database.engine.connect()
            try:
                acquired = bool(
                    conn.execute(
                        text("select pg_try_advisory_lock(:c, :o)"),
                        {
                            "c": SCHEDULER_LEADER_LOCK_CLASS,
                            "o": SCHEDULER_LEADER_LOCK_OBJECT,
                        },
                    ).scalar_one()
                )
                conn.commit()
            except Exception:
                conn.close()
                raise
            if not acquired:
                conn.close()
                return False
            self._conn = conn
            return True

    def _drop(self) -> None:
        if self._conn is not None:
            try:
                self._conn.invalidate()
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def release(self) -> None:
        with self._mutex:
            if self._conn is None:
                return
            try:
                self._conn.execute(
                    text("select pg_advisory_unlock(:c, :o)"),
                    {
                        "c": SCHEDULER_LEADER_LOCK_CLASS,
                        "o": SCHEDULER_LEADER_LOCK_OBJECT,
                    },
                )
                self._conn.commit()
                self._conn.close()
            except Exception:
                self._drop()
            self._conn = None


class SyncScheduler:
    def __init__(
        self,
        database: Database,
        runner: SyncRunner,
        *,
        tick_seconds: int = 60,
    ) -> None:
        self.database = database
        self.runner = runner
        self.tick_seconds = tick_seconds
        self.leader = LeaderLock(database)
        self._scheduler: BackgroundScheduler | None = None

    def tick(self, now: datetime | None = None) -> dict[str, str]:
        """One scheduling pass: sync every due source if this process leads."""
        try:
            if not self.leader.ensure():
                return {}
            due = sources.due_source_ids(self.database, now=now)
            if not due:
                return {}
            outcomes = self.runner.run_many(due, trigger="schedule", user_id=None)
            return {str(k): v for k, v in outcomes.items()}
        except Exception:
            log.exception("scheduler tick failed")
            return {}

    def start(self) -> None:
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(
            self.tick,
            "interval",
            seconds=self.tick_seconds,
            id="sources.sync_due",
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now().astimezone(),
        )
        scheduler.start()
        self._scheduler = scheduler

    def shutdown(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
        self.leader.release()
