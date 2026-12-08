import uuid

from app.core.clock import utcnow
from app.core.query import decode_offset_cursor, encode_offset_cursor
from app.modules.jobs.models import Job, UserJob
from app.modules.jobs.repo import JobFilters, JobRepo
from app.modules.jobs.schemas import (
    JobDetail,
    JobFit,
    JobPage,
    JobProvenance,
    JobSummary,
    UserJobOut,
    UserJobUpdate,
)
from app.modules.matching.rules import DEFAULT_MIN_SCORE
from app.modules.matching.schemas import Match
from app.modules.matching.service import (
    MatchContext,
    is_recommended,
    sort_key_matches,
)


class JobNotFoundError(LookupError):
    pass


def _summary(job: Job, state: UserJob | None, match: Match | None = None) -> JobSummary:
    return JobSummary(
        id=job.id,
        title=job.title,
        company_id=job.company_id,
        company_name=job.company_name,
        location_raw=job.location_raw,
        city=job.city,
        country=job.country,
        workplace=job.workplace,  # type: ignore[arg-type]
        employment_type=job.employment_type,
        department=job.department,
        seniority=job.seniority,
        canonical_url=job.canonical_url,
        apply_url=job.apply_url,
        posted_at=job.posted_at,
        first_seen_at=job.first_seen_at,
        last_seen_at=job.last_seen_at,
        status=job.status,  # type: ignore[arg-type]
        closed_at=job.closed_at,
        possible_duplicate_of_id=job.possible_duplicate_of_id,
        is_private=job.owner_user_id is not None,
        state=state.state if state else "new",  # type: ignore[arg-type]
        has_notes=bool(state and state.notes),
        match=match,
    )


def list_jobs(
    repo: JobRepo,
    filters: JobFilters,
    *,
    cursor: str | None,
    limit: int,
    matching: MatchContext,
    fit: JobFit = "all",
    min_score: int = DEFAULT_MIN_SCORE,
) -> JobPage:
    offset = decode_offset_cursor(cursor)
    if fit == "all" and filters.sort != "match":
        # Plain DB pagination; matches are computed for the visible page only.
        rows = list(repo.list_rows(filters, offset=offset, limit=limit + 1))
        has_more = len(rows) > limit
        page = rows[:limit]
        matches = matching.match_jobs(job for job, _ in page)
        return JobPage(
            items=[_summary(job, state, matches[job.id]) for job, state in page],
            next_cursor=encode_offset_cursor(offset + limit) if has_more else None,
        )
    # Fit filter / match sort need every candidate scored (cached per job).
    all_rows = list(repo.list_rows(filters, offset=0, limit=None))
    matches = matching.match_jobs(job for job, _ in all_rows)
    if fit == "recommended":
        all_rows = [r for r in all_rows if is_recommended(matches[r[0].id], min_score)]
    elif fit == "low":
        all_rows = [
            r for r in all_rows if not is_recommended(matches[r[0].id], min_score)
        ]
    if filters.sort == "match":
        states = {job.id: state for job, state in all_rows}
        ordered = sort_key_matches([(job, matches[job.id]) for job, _ in all_rows])
        all_rows = [(job, states[job.id]) for job, _ in ordered]  # type: ignore[misc]
    page = all_rows[offset : offset + limit]
    return JobPage(
        items=[_summary(job, state, matches[job.id]) for job, state in page],
        next_cursor=encode_offset_cursor(offset + limit)
        if len(all_rows) > offset + limit
        else None,
    )


def get_job(repo: JobRepo, job_id: uuid.UUID, matching: MatchContext) -> JobDetail:
    row = repo.get_row(job_id)
    if row is None:
        raise JobNotFoundError(str(job_id))
    job, state = row
    sources = [
        JobProvenance(
            source_id=source.id,
            source_type=source.source_type,
            source_name=source.name,
            external_id=provenance.external_id,
            source_url=provenance.source_url,
            first_seen_at=provenance.first_seen_at,
            last_seen_at=provenance.last_seen_at,
            gone_at=provenance.gone_at,
        )
        for provenance, source in repo.provenance(job.id)
    ]
    return JobDetail(
        **_summary(job, state, matching.match_jobs([job])[job.id]).model_dump(),
        description_html_safe=job.description_html_safe,
        description_text=job.description_text,
        seniority_evidence=job.seniority_evidence,
        closed_evidence=job.closed_evidence,
        notes=state.notes if state else None,
        sources=sources,
    )


def update_user_job(
    repo: JobRepo, job_id: uuid.UUID, body: UserJobUpdate
) -> UserJobOut:
    if not repo.exists(job_id):
        raise JobNotFoundError(str(job_id))
    state = repo.get_user_job(job_id) or repo.add_user_job(job_id)
    now = utcnow()
    fields = body.model_fields_set
    if "state" in fields and body.state is not None and body.state != state.state:
        state.state = body.state
        state.state_changed_at = now
    if "notes" in fields:
        state.notes = body.notes
    state.updated_at = now
    repo.db.flush()
    return UserJobOut(
        job_id=job_id,
        state=state.state,  # type: ignore[arg-type]
        state_changed_at=state.state_changed_at,
        notes=state.notes,
        updated_at=state.updated_at,
    )
