"""Upsert connector output into the shared job catalog.

Layered deduplication, cheapest first (ARCHITECTURE §4.5, T-107):

1. ``(source_id, external_id)`` -> the same ``job_source``; update in place.
2. Canonical URL hash -> attach a new provenance to the existing shared job,
   but only when that job has no provenance from this source yet (two distinct
   external ids of one board are never merged).
3. Fingerprint (company | title | location) -> never merged automatically; a
   new job is created and ``possible_duplicate_of_id`` points at the candidate
   when the connector dedup helpers consider it a match.

Expiry needs evidence: a job is ``closed_evidence`` only after a *successful
full listing* of every source that carried it no longer lists it. Failed or
partial fetches never touch ``missing_runs``.

Everything here runs without a user context: only shared rows
(``owner_user_id IS NULL``) are visible or written (RLS ``job_visibility``).
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, exists, func, select
from sqlalchemy.orm import Session

from app.core.query import sha256_hex
from app.core.sanitize import sanitize_html
from app.modules.connectors.base import NormalizedJob, Provenance, SeniorityHint
from app.modules.connectors.dedup import dedup_keys, fingerprint_decision
from app.modules.jobs.models import Job, JobSource

# A job is closed once this many consecutive successful full listings of every
# source that carried it no longer list it.
MISSING_RUNS_TO_CLOSE = 1
FINGERPRINT_CANDIDATES = 5

Outcome = Literal["created", "updated", "unchanged", "linked"]


@dataclass
class UpsertResult:
    outcome: Outcome
    job_id: uuid.UUID
    reopened: bool = False


@dataclass
class CloseResult:
    closed_job_ids: list[uuid.UUID] = field(default_factory=list)
    missing_marked: int = 0


def _content_hash(job: NormalizedJob) -> str:
    canonical = json.dumps(
        {
            "title": job.title,
            "description": job.description_text,
            "description_html": job.description_html,
            "location": job.location_raw,
            "workplace": job.workplace,
            "seniority": job.seniority_hint.level if job.seniority_hint else None,
            "employment_type": job.employment_type,
            "department": job.department,
            "apply_url": job.apply_url,
            "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fingerprint(job: NormalizedJob) -> str | None:
    key = dedup_keys(job).company_title_location
    return sha256_hex("|".join(key)) if key else None


def _apply_fields(
    row: Job, job: NormalizedJob, company_id: uuid.UUID | None, canonical: str
) -> None:
    row.company_id = company_id
    row.company_name = (job.company_name or "")[:300] or None
    row.title = job.title[:500]
    row.canonical_url = canonical
    row.canonical_url_hash = sha256_hex(canonical)
    row.apply_url = job.apply_url
    row.location_raw = job.location_raw[:500] if job.location_raw else None
    row.city = job.city
    row.country = job.country
    row.workplace = job.workplace
    row.employment_type = job.employment_type
    row.department = job.department[:300] if job.department else None
    row.seniority = job.seniority_hint.level if job.seniority_hint else None
    row.seniority_evidence = (
        job.seniority_hint.evidence[:200] if job.seniority_hint else None
    )
    # Raw HTML is kept for re-processing but never returned by the API.
    row.description_html = job.description_html
    row.description_html_safe = sanitize_html(job.description_html)
    row.description_text = job.description_text
    row.posted_at = job.posted_at
    row.source_updated_at = job.updated_at
    row.content_hash = _content_hash(job)
    row.fingerprint = _fingerprint(job)


def _reopen(row: Job) -> bool:
    if row.status == "open":
        return False
    row.status = "open"
    row.closed_at = None
    row.closed_evidence = None
    return True


def _as_normalized(
    row: Job, provenance: JobSource, source_key: tuple[str, str]
) -> NormalizedJob | None:
    """Rebuild a connector-shaped job from a stored row for the dedup helpers."""
    source_type, board_token = source_key
    if source_type not in {"greenhouse", "ashby"}:
        return None
    return NormalizedJob(
        external_id=provenance.external_id,
        source_type=source_type,  # type: ignore[arg-type]
        board_token=board_token,
        title=row.title,
        company_name=row.company_name,
        canonical_url=row.canonical_url,
        location_raw=row.location_raw,
        city=row.city,
        country=row.country,
        workplace=row.workplace,  # type: ignore[arg-type]
        description_text=row.description_text,
        posted_at=row.posted_at,
        seniority_hint=SeniorityHint(
            level=row.seniority,  # type: ignore[arg-type]
            evidence=row.seniority_evidence or row.seniority,
        )
        if row.seniority
        else None,
        provenance=Provenance(
            endpoint=provenance.endpoint or "",
            fetched_at=provenance.last_seen_at,
            http_status=200,
            payload_hash=provenance.payload_hash or "",
            raw={},
        ),
    )


def _possible_duplicate(
    db: Session, job: NormalizedJob, fingerprint: str | None
) -> uuid.UUID | None:
    if fingerprint is None:
        return None
    from app.modules.sources.models import Source  # local: avoid import cycle

    rows = db.execute(
        select(Job, JobSource, Source.source_type, Source.board_token)
        .join(JobSource, JobSource.job_id == Job.id)
        .join(Source, Source.id == JobSource.source_id)
        .where(Job.owner_user_id.is_(None), Job.fingerprint == fingerprint)
        .order_by(Job.first_seen_at)
        .limit(FINGERPRINT_CANDIDATES)
    ).all()
    for row, provenance, source_type, board_token in rows:
        candidate = _as_normalized(row, provenance, (source_type, board_token or ""))
        if candidate is None:
            continue
        if fingerprint_decision(job, candidate) != "no_match":
            # Even a "merge" decision is only flagged: never auto-merge.
            return row.id
    return None


def upsert_job(
    db: Session,
    *,
    source_id: uuid.UUID,
    company_id: uuid.UUID | None,
    job: NormalizedJob,
    now: datetime,
) -> UpsertResult:
    keys = dedup_keys(job)  # raises ValueError for unusable URLs
    canonical = keys.canonical_url

    # Layer 1: same source, same external id.
    provenance = db.scalar(
        select(JobSource).where(
            JobSource.source_id == source_id, JobSource.external_id == job.external_id
        )
    )
    if provenance is not None:
        row = db.get(Job, provenance.job_id)
        if row is None:  # job invisible (should not happen for shared rows)
            raise ValueError("Job provenance points at an invisible job.")
        provenance.last_seen_at = now
        provenance.missing_runs = 0
        provenance.gone_at = None
        provenance.source_url = job.canonical_url[:2000]
        provenance.payload_hash = job.provenance.payload_hash
        provenance.endpoint = job.provenance.endpoint[:2000]
        changed = row.content_hash != _content_hash(job)
        _apply_fields(row, job, company_id or row.company_id, canonical)
        row.last_seen_at = now
        reopened = _reopen(row)
        return UpsertResult(
            "updated" if changed else "unchanged", row.id, reopened=reopened
        )

    # Layer 2: same canonical URL from another source.
    same_source = exists().where(
        and_(JobSource.job_id == Job.id, JobSource.source_id == source_id)
    )
    row = db.scalar(
        select(Job)
        .where(
            Job.owner_user_id.is_(None),
            Job.canonical_url_hash == sha256_hex(canonical),
            ~same_source,
        )
        .order_by(Job.first_seen_at)
        .limit(1)
    )
    outcome: Outcome
    reopened = False
    if row is not None:
        row.last_seen_at = now
        reopened = _reopen(row)
        outcome = "linked"
    else:
        # Layer 3: fingerprint -> flag only.
        fingerprint = _fingerprint(job)
        row = Job(
            owner_user_id=None,
            first_seen_at=now,
            last_seen_at=now,
            status="open",
        )
        _apply_fields(row, job, company_id, canonical)
        row.possible_duplicate_of_id = _possible_duplicate(db, job, fingerprint)
        db.add(row)
        db.flush()
        outcome = "created"

    db.add(
        JobSource(
            job_id=row.id,
            source_id=source_id,
            external_id=job.external_id[:200],
            source_url=job.canonical_url[:2000],
            payload_hash=job.provenance.payload_hash,
            endpoint=job.provenance.endpoint[:2000],
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.flush()
    return UpsertResult(outcome, row.id, reopened=reopened)


def close_missing(
    db: Session,
    *,
    source_id: uuid.UUID,
    seen_external_ids: set[str],
    sync_run_id: uuid.UUID,
    now: datetime,
) -> CloseResult:
    """Call only after a successful, complete (full listing) fetch."""
    result = CloseResult()
    missing = db.scalars(
        select(JobSource).where(
            JobSource.source_id == source_id,
            JobSource.gone_at.is_(None),
            JobSource.external_id.not_in(seen_external_ids)
            if seen_external_ids
            else JobSource.id.is_not(None),
        )
    ).all()
    candidate_jobs: set[uuid.UUID] = set()
    for provenance in missing:
        provenance.missing_runs += 1
        result.missing_marked += 1
        if provenance.missing_runs >= MISSING_RUNS_TO_CLOSE:
            provenance.gone_at = now
            candidate_jobs.add(provenance.job_id)
    db.flush()

    for job_id in sorted(candidate_jobs):
        still_listed = db.scalar(
            select(func.count(JobSource.id)).where(
                JobSource.job_id == job_id, JobSource.gone_at.is_(None)
            )
        )
        row = db.get(Job, job_id)
        if row is None or still_listed or row.status == "closed_evidence":
            continue
        row.status = "closed_evidence"
        row.closed_at = now
        row.closed_evidence = {
            "rule": "absent_from_full_listing",
            "source_id": str(source_id),
            "sync_run_id": str(sync_run_id),
            "missing_runs_required": MISSING_RUNS_TO_CLOSE,
            "observed_at": now.isoformat(),
        }
        result.closed_job_ids.append(job_id)
    db.flush()
    return result
