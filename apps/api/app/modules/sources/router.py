import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.core.errors import problem_responses
from app.modules.identity.deps import CurrentAuth
from app.modules.sources import service
from app.modules.sources.repo import SourceRepo
from app.modules.sources.schemas import (
    SourceCreate,
    SourceList,
    SourceOut,
    SubscriptionUpdate,
    SyncAllAccepted,
    SyncRunList,
    SyncRunOut,
)
from app.modules.sources.service import SyncRunner
from app.modules.sources.sync import SourceNotSyncableError, SyncAlreadyRunningError

router = APIRouter(
    prefix="/api/v1/sources", tags=["sources"], responses=problem_responses(401)
)


def get_source_repo(auth: CurrentAuth) -> SourceRepo:
    """The only way to obtain a SourceRepo: bound to the authenticated user."""
    return SourceRepo(auth.db, auth.user.id)


def get_sync_runner(request: Request) -> SyncRunner:
    runner: SyncRunner | None = getattr(request.app.state, "sync_runner", None)
    if runner is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    return runner


Repo = Annotated[SourceRepo, Depends(get_source_repo)]
Runner = Annotated[SyncRunner, Depends(get_sync_runner)]
_SOURCE_404 = HTTPException(status_code=404, detail="Source not found.")


@router.get("", operation_id="list_sources")
def list_sources(repo: Repo) -> SourceList:
    """Sources the user is subscribed to (active or paused)."""
    return service.list_sources(repo)


@router.post(
    "",
    operation_id="create_source",
    status_code=201,
    responses=problem_responses(404, 422),
)
def create_source(body: SourceCreate, repo: Repo) -> SourceOut:
    """Subscribe to a public ATS board (reusing the shared source if it exists).
    No network request is made here; use the sync endpoint to fetch."""
    try:
        return service.subscribe(repo, body)
    except service.CompanyNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Company not found.") from exc


@router.post("/sync", operation_id="sync_all_sources", status_code=202)
def sync_all(repo: Repo, runner: Runner) -> SyncAllAccepted:
    """Queue a background sync of every active subscription. Poll the sources
    (``last_run``) or their runs for progress."""
    return service.sync_all(runner, repo)


@router.get("/{source_id}", operation_id="get_source", responses=problem_responses(404))
def get_source(source_id: uuid.UUID, repo: Repo) -> SourceOut:
    try:
        return service.get_source(repo, source_id)
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc


@router.patch(
    "/{source_id}",
    operation_id="update_source_subscription",
    responses=problem_responses(404, 422),
)
def update_source(
    source_id: uuid.UUID, body: SubscriptionUpdate, repo: Repo
) -> SourceOut:
    """Change the user's subscription (status active/paused, interval)."""
    try:
        return service.update_subscription(repo, source_id, body)
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc


@router.post(
    "/{source_id}/pause", operation_id="pause_source", responses=problem_responses(404)
)
def pause_source(source_id: uuid.UUID, repo: Repo) -> SourceOut:
    try:
        return service.update_subscription(
            repo, source_id, SubscriptionUpdate(status="paused")
        )
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc


@router.post(
    "/{source_id}/resume",
    operation_id="resume_source",
    responses=problem_responses(404),
)
def resume_source(source_id: uuid.UUID, repo: Repo) -> SourceOut:
    try:
        return service.update_subscription(
            repo, source_id, SubscriptionUpdate(status="active")
        )
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc


@router.delete(
    "/{source_id}",
    operation_id="delete_source_subscription",
    status_code=204,
    responses=problem_responses(404),
)
def delete_source(source_id: uuid.UUID, repo: Repo) -> Response:
    """Unsubscribe. The shared source, its jobs and history stay intact."""
    try:
        service.remove_subscription(repo, source_id)
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc
    return Response(status_code=204)


@router.post(
    "/{source_id}/sync",
    operation_id="sync_source",
    responses=problem_responses(404, 409),
)
def sync_source(source_id: uuid.UUID, repo: Repo, runner: Runner) -> SyncRunOut:
    """Fetch this source now and return the finished run. 409 if a sync of the
    source is already running or no connector exists for its type."""
    try:
        return service.sync_now(runner, repo, source_id)
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc
    except SyncAlreadyRunningError as exc:
        raise HTTPException(
            status_code=409, detail="A sync of this source is already running."
        ) from exc
    except SourceNotSyncableError as exc:
        raise HTTPException(
            status_code=409, detail="No connector is available for this source type."
        ) from exc


@router.get(
    "/{source_id}/runs",
    operation_id="list_source_runs",
    responses=problem_responses(404, 422),
)
def list_runs(
    source_id: uuid.UUID,
    repo: Repo,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SyncRunList:
    try:
        return service.list_runs(repo, source_id, limit=limit)
    except service.SourceNotFoundError as exc:
        raise _SOURCE_404 from exc
