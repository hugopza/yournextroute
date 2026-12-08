import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.errors import problem_responses
from app.core.query import InvalidCursorError
from app.modules.connectors.base import SeniorityLevel
from app.modules.identity.deps import CurrentAuth
from app.modules.jobs import service
from app.modules.jobs.repo import JobFilters, JobRepo
from app.modules.jobs.schemas import (
    JobDetail,
    JobFit,
    JobPage,
    JobSort,
    JobStatus,
    UserJobOut,
    UserJobState,
    UserJobUpdate,
    Workplace,
)
from app.modules.matching.rules import DEFAULT_MIN_SCORE
from app.modules.matching.service import MatchContext, build_context

router = APIRouter(
    prefix="/api/v1/jobs", tags=["jobs"], responses=problem_responses(401)
)


def get_job_repo(auth: CurrentAuth) -> JobRepo:
    """The only way to obtain a JobRepo: bound to the authenticated user."""
    return JobRepo(auth.db, auth.user.id)


Repo = Annotated[JobRepo, Depends(get_job_repo)]


def get_match_context(auth: CurrentAuth) -> MatchContext:
    """Matching always uses the requesting user's own profile."""
    return build_context(auth.db, auth.user.id)


Matching = Annotated[MatchContext, Depends(get_match_context)]
Filter = Annotated[str | None, Query(min_length=1, max_length=200)]
_JOB_404 = HTTPException(status_code=404, detail="Job not found.")


@router.get("", operation_id="list_jobs", responses=problem_responses(422))
def list_jobs(
    repo: Repo,
    matching: Matching,
    q: Filter = None,
    company_id: uuid.UUID | None = None,
    company: Filter = None,
    location: Filter = None,
    workplace: Workplace | None = None,
    seniority: SeniorityLevel | None = None,
    status: JobStatus | None = None,
    state: UserJobState | None = None,
    include_dismissed: bool = False,
    source_id: uuid.UUID | None = None,
    sort: JobSort = "newest",
    fit: JobFit = "all",
    min_score: Annotated[int, Query(ge=0, le=100)] = DEFAULT_MIN_SCORE,
    cursor: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> JobPage:
    """Jobs from the shared catalog plus the user's private ones. Dismissed jobs
    are hidden unless ``state=dismissed`` or ``include_dismissed=true``.

    ``fit=recommended`` keeps jobs scoring at least ``min_score`` without a
    seniority flag; ``fit=low`` returns the rest (never deleted, always
    recoverable); ``sort=match`` orders by compatibility score."""
    filters = JobFilters(
        q=q,
        company_id=company_id,
        company=company,
        location=location,
        workplace=workplace,
        seniority=seniority,
        status=status,
        state=state,
        include_dismissed=include_dismissed,
        source_id=source_id,
        sort=sort,
    )
    try:
        return service.list_jobs(
            repo,
            filters,
            cursor=cursor,
            limit=limit,
            matching=matching,
            fit=fit,
            min_score=min_score,
        )
    except InvalidCursorError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{job_id}", operation_id="get_job", responses=problem_responses(404))
def get_job(job_id: uuid.UUID, repo: Repo, matching: Matching) -> JobDetail:
    try:
        return service.get_job(repo, job_id, matching)
    except service.JobNotFoundError as exc:
        raise _JOB_404 from exc


@router.patch(
    "/{job_id}/user-state",
    operation_id="update_job_user_state",
    responses=problem_responses(404, 422),
)
def update_user_state(job_id: uuid.UUID, body: UserJobUpdate, repo: Repo) -> UserJobOut:
    """Save, dismiss or reset a job and keep private notes about it."""
    try:
        return service.update_user_job(repo, job_id, body)
    except service.JobNotFoundError as exc:
        raise _JOB_404 from exc
