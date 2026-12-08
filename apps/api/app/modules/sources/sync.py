"""Run one source: fetch with the pure connector, upsert into the catalog,
record a ``sync_run``.

Guarantees:
- One sync per source at a time: a Postgres advisory lock (plus the partial
  unique index on running ``sync_run`` rows as a second guard).
- Idempotent: re-running with the same listing changes nothing but
  ``last_seen_at`` timestamps.
- A failed or partial fetch never closes jobs. Only a complete fetch without
  item errors counts as a full listing for expiry.
- Errors are isolated per source; a crash marks the run ``failed``.

Runs without a user context: it only touches shared catalog tables.
"""

import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.db.session import Database
from app.modules.companies import service as companies
from app.modules.companies.models import Company
from app.modules.connectors import AshbyConnector, GreenhouseConnector
from app.modules.connectors.base import Connector, FetchResult
from app.modules.jobs import ingest
from app.modules.sources.locks import source_sync_lock
from app.modules.sources.models import SYNCABLE_SOURCE_TYPES, Source, SyncRun

log = logging.getLogger(__name__)

ConnectorFactory = Callable[[str], Connector | None]
FAILING_AFTER = 3
MAX_STORED_ERRORS = 50


def default_connector_factory(source_type: str) -> Connector | None:
    if source_type == "greenhouse":
        return GreenhouseConnector()
    if source_type == "ashby":
        return AshbyConnector()
    return None


class SyncAlreadyRunningError(RuntimeError):
    pass


class SourceNotSyncableError(RuntimeError):
    pass


class SourceNotFoundError(LookupError):
    pass


@dataclass(frozen=True)
class SyncOutcome:
    run_id: uuid.UUID
    status: str


def sync_source(
    database: Database,
    source_id: uuid.UUID,
    *,
    trigger: str,
    triggered_by_user_id: uuid.UUID | None = None,
    connector_factory: ConnectorFactory = default_connector_factory,
) -> SyncOutcome:
    with source_sync_lock(database.engine, source_id) as acquired:
        if not acquired:
            raise SyncAlreadyRunningError(str(source_id))
        return _sync_locked(
            database,
            source_id,
            trigger=trigger,
            triggered_by_user_id=triggered_by_user_id,
            connector_factory=connector_factory,
        )


def _start_run(
    db: Session,
    source_id: uuid.UUID,
    trigger: str,
    triggered_by_user_id: uuid.UUID | None,
) -> tuple[uuid.UUID, str, dict[str, Any], uuid.UUID | None]:
    now = utcnow()
    source = db.get(Source, source_id)
    if source is None:
        raise SourceNotFoundError(str(source_id))
    if source.source_type not in SYNCABLE_SOURCE_TYPES:
        source.health = "unsupported"
        db.commit()
        raise SourceNotSyncableError(source.source_type)
    # We hold the advisory lock, so any "running" row is left over from a crash.
    db.execute(
        update(SyncRun)
        .where(SyncRun.source_id == source_id, SyncRun.status == "running")
        .values(
            status="failed",
            finished_at=now,
            error_code="stale",
            error_message="Run was interrupted before it finished.",
        )
    )
    run = SyncRun(
        source_id=source_id,
        trigger=trigger,
        triggered_by_user_id=triggered_by_user_id,
        status="running",
        started_at=now,
        errors=[],
    )
    db.add(run)
    source.last_attempt_at = now
    config: dict[str, Any] = {"board_token": source.board_token}
    company_name = source.config.get("company_name")
    if not company_name and source.company_id is not None:
        company = db.get(Company, source.company_id)
        company_name = company.name if company is not None else None
    if company_name:
        config["company_name"] = company_name
    db.flush()
    run_id = run.id
    db.commit()
    return run_id, source.source_type, config, source.company_id


def _sync_locked(
    database: Database,
    source_id: uuid.UUID,
    *,
    trigger: str,
    triggered_by_user_id: uuid.UUID | None,
    connector_factory: ConnectorFactory,
) -> SyncOutcome:
    with database.session() as db:
        run_id, source_type, config, company_id = _start_run(
            db, source_id, trigger, triggered_by_user_id
        )

    result: FetchResult | None = None
    crash: str | None = None
    connector = connector_factory(source_type)
    if connector is None:
        crash = f"No connector for source type '{source_type}'."
    else:
        try:
            result = asyncio.run(connector.fetch(config))
        except Exception as exc:  # isolation: a connector bug fails this run only
            log.exception("connector crashed for source %s", source_id)
            crash = f"Connector error: {type(exc).__name__}"

    with database.session() as db:
        try:
            status = _record(
                db,
                run_id=run_id,
                source_id=source_id,
                company_id=company_id,
                result=result,
                crash=crash,
            )
            db.commit()
            return SyncOutcome(run_id, status)
        except SQLAlchemyError:
            db.rollback()
            log.exception("sync persistence failed for source %s", source_id)
            _mark_failed(db, run_id, source_id, "persistence_error")
            db.commit()
            return SyncOutcome(run_id, "failed")


def _mark_failed(
    db: Session, run_id: uuid.UUID, source_id: uuid.UUID, code: str
) -> None:
    now = utcnow()
    run = db.get(SyncRun, run_id)
    source = db.get(Source, source_id)
    if run is not None:
        run.status = "failed"
        run.finished_at = now
        run.error_code = code
        run.error_message = "The sync could not be completed."
    if source is not None:
        source.consecutive_failures += 1
        source.health = (
            "failing" if source.consecutive_failures >= FAILING_AFTER else "degraded"
        )
        source.last_error = code


def _resolve_company(
    db: Session, source: Source, company_id: uuid.UUID | None, result: FetchResult
) -> uuid.UUID | None:
    if company_id is not None:
        return company_id
    name = source.config.get("company_name") or next(
        (j.company_name for j in result.jobs if j.company_name), None
    )
    if not name:
        return None
    company = companies.get_or_create_shared_company(db, str(name))
    source.company_id = company.id
    return company.id


def _record(
    db: Session,
    *,
    run_id: uuid.UUID,
    source_id: uuid.UUID,
    company_id: uuid.UUID | None,
    result: FetchResult | None,
    crash: str | None,
) -> str:
    now = utcnow()
    run = db.get(SyncRun, run_id)
    source = db.get(Source, source_id)
    if run is None or source is None:
        raise SourceNotFoundError(str(source_id))
    run.finished_at = now

    if result is None or (not result.jobs and not result.complete):
        errors = [e.model_dump(mode="json") for e in (result.errors if result else [])]
        run.status = "failed"
        run.errors = errors[:MAX_STORED_ERRORS]
        run.error_code = errors[0]["code"] if errors else "connector_error"
        run.error_message = (
            errors[0]["message"] if errors else (crash or "Fetch failed.")
        )
        run.fetched_count = 0
        source.consecutive_failures += 1
        source.health = (
            "failing" if source.consecutive_failures >= FAILING_AFTER else "degraded"
        )
        source.last_error = run.error_message
        return run.status

    errors = [e.model_dump(mode="json") for e in result.errors]
    resolved_company = _resolve_company(db, source, company_id, result)
    counts = {"created": 0, "updated": 0, "unchanged": 0, "linked": 0}
    item_errors = 0
    reopened = 0
    for index, job in enumerate(result.jobs):
        try:
            with db.begin_nested():
                outcome = ingest.upsert_job(
                    db,
                    source_id=source_id,
                    company_id=resolved_company,
                    job=job,
                    now=now,
                )
        except (ValueError, SQLAlchemyError) as exc:
            item_errors += 1
            errors.append(
                {
                    "code": "item_persistence_error",
                    "message": f"Job could not be stored ({type(exc).__name__}).",
                    "http_status": None,
                    "item_index": index,
                }
            )
            continue
        counts[outcome.outcome] += 1
        reopened += int(outcome.reopened)

    full_listing = result.complete and item_errors == 0
    closed = 0
    if full_listing:
        closing = ingest.close_missing(
            db,
            source_id=source_id,
            seen_external_ids={j.external_id for j in result.jobs},
            sync_run_id=run_id,
            now=now,
        )
        closed = len(closing.closed_job_ids)

    run.status = "succeeded" if full_listing else "partial"
    run.is_full_listing = full_listing
    run.fetched_count = len(result.jobs)
    run.created_count = counts["created"]
    run.updated_count = counts["updated"] + counts["linked"]
    run.unchanged_count = counts["unchanged"]
    run.closed_count = closed
    run.reopened_count = reopened
    run.item_error_count = item_errors + sum(
        1 for e in result.errors if e.item_index is not None
    )
    run.errors = errors[:MAX_STORED_ERRORS]
    if errors:
        run.error_code = str(errors[0]["code"])
        run.error_message = str(errors[0]["message"])
    source.last_success_at = now
    if full_listing:
        source.consecutive_failures = 0
        source.health = "ok"
        source.last_error = None
    else:
        source.health = "degraded"
    return run.status
