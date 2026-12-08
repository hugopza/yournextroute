import uuid
from collections.abc import Callable, Sequence
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.errors import problem_responses
from app.core.query import InvalidCursorError
from app.modules.applications import service
from app.modules.applications.export import export_csv
from app.modules.applications.repo import ApplicationFilters, ApplicationRepo
from app.modules.applications.schemas import (
    ApplicationCreate,
    ApplicationDetail,
    ApplicationKind,
    ApplicationMutation,
    ApplicationPage,
    ApplicationSort,
    ApplicationStatus,
    ApplicationUpdate,
    Board,
    Channel,
    ContactAttach,
    EventCreate,
    FollowUpBucket,
    FollowUpOut,
    FollowUpPage,
    FollowUpSnooze,
    FollowUpStatus,
    LogSent,
    StatusChange,
)
from app.modules.identity.deps import CurrentAuth

router = APIRouter(
    prefix="/api/v1/applications",
    tags=["applications"],
    responses=problem_responses(401),
)
follow_ups_router = APIRouter(
    prefix="/api/v1/follow-ups", tags=["follow-ups"], responses=problem_responses(401)
)

T = TypeVar("T")


def get_application_repo(auth: CurrentAuth) -> ApplicationRepo:
    """The only way to obtain an ApplicationRepo: bound to the authenticated user."""
    return ApplicationRepo(auth.db, auth.user.id)


Repo = Annotated[ApplicationRepo, Depends(get_application_repo)]
Cursor = Annotated[str | None, Query(max_length=64)]
Limit = Annotated[int, Query(ge=1, le=100)]
Filter = Annotated[str | None, Query(min_length=1, max_length=200)]
Statuses = Annotated[list[ApplicationStatus] | None, Query()]


def _call(fn: Callable[[], T]) -> T:
    """Map domain errors to problem+json responses."""
    try:
        return fn()
    except service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except service.InvalidRequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except InvalidCursorError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _filters(
    status: Sequence[str] | None,
    kind: str | None,
    company_id: uuid.UUID | None,
    channel: str | None,
    has_open_follow_up: bool | None,
    q: str | None,
    sort: str = "last_activity",
) -> ApplicationFilters:
    return ApplicationFilters(
        statuses=tuple(dict.fromkeys(status or [])),
        kind=kind,
        company_id=company_id,
        channel=channel,
        has_open_follow_up=has_open_follow_up,
        q=q,
        sort=sort,
    )


def _mutation_status(response: Response, result: ApplicationMutation) -> None:
    if result.replayed:
        response.status_code = 200


@router.get("", operation_id="list_applications", responses=problem_responses(422))
def list_applications(
    repo: Repo,
    status: Statuses = None,
    kind: ApplicationKind | None = None,
    company_id: uuid.UUID | None = None,
    channel: Channel | None = None,
    has_open_follow_up: bool | None = None,
    q: Filter = None,
    sort: ApplicationSort = "last_activity",
    cursor: Cursor = None,
    limit: Limit = 50,
) -> ApplicationPage:
    """Table view. ``status`` may repeat. ``q`` matches company, title, job
    title and notes."""
    filters = _filters(status, kind, company_id, channel, has_open_follow_up, q, sort)
    return _call(
        lambda: service.list_applications(repo, filters, cursor=cursor, limit=limit)
    )


@router.get("/board", operation_id="get_application_board")
def get_board(
    repo: Repo,
    status: Statuses = None,
    kind: ApplicationKind | None = None,
    company_id: uuid.UUID | None = None,
    channel: Channel | None = None,
    has_open_follow_up: bool | None = None,
    q: Filter = None,
) -> Board:
    """Kanban: one column per status in pipeline order, each with its full
    count and up to 100 most recently active applications."""
    filters = _filters(status, kind, company_id, channel, has_open_follow_up, q)
    return service.board(repo, filters)


@router.get(
    "/export.csv",
    operation_id="export_applications_csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV file"}},
)
def export_applications(
    repo: Repo,
    status: Statuses = None,
    kind: ApplicationKind | None = None,
    company_id: uuid.UUID | None = None,
    channel: Channel | None = None,
    has_open_follow_up: bool | None = None,
    q: Filter = None,
) -> Response:
    """CSV (UTF-8) of the user's applications with the list filters. Cells
    that a spreadsheet would read as a formula are prefixed with ``'``."""
    filters = _filters(status, kind, company_id, channel, has_open_follow_up, q)
    return Response(
        content=export_csv(repo, filters),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="applications.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "",
    operation_id="create_application",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def create_application(
    body: ApplicationCreate, repo: Repo, response: Response
) -> ApplicationMutation:
    """Start an application from a job (``job_id``, kind posted) or from a
    company without a job (``company_id``, kind spontaneous). 409 when an
    active application for the job exists (re-applying after rejected,
    withdrawn or closed is allowed). 200 when replayed."""
    result = _call(lambda: service.create_application(repo, body))
    _mutation_status(response, result)
    return result


@router.post(
    "/log-sent",
    operation_id="log_application_sent",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def log_sent(body: LogSent, repo: Repo, response: Response) -> ApplicationMutation:
    """Quick "log sent" (one request): finds the application (by id, the
    active one for the job, or the latest unsent spontaneous one at the
    company) or creates it, appends a ``sent`` event, attaches the contacts,
    records the channel and CV label and schedules the follow-up
    (sent_at + follow-up days from settings, default 7). Idempotent with
    ``idempotency_key`` (200 on replay)."""
    result = _call(lambda: service.log_sent(repo, body))
    _mutation_status(response, result)
    return result


@router.get(
    "/{application_id}",
    operation_id="get_application",
    responses=problem_responses(404),
)
def get_application(application_id: uuid.UUID, repo: Repo) -> ApplicationDetail:
    """Detail with contacts, follow-ups and the timeline (newest first)."""
    return _call(lambda: service.get_detail(repo, application_id))


@router.patch(
    "/{application_id}",
    operation_id="update_application",
    responses=problem_responses(404, 422),
)
def update_application(
    application_id: uuid.UUID, body: ApplicationUpdate, repo: Repo
) -> ApplicationDetail:
    """Edit title, notes, CV label and channels. Status: use ``/status``."""
    return _call(lambda: service.update_application(repo, application_id, body))


@router.post(
    "/{application_id}/status",
    operation_id="change_application_status",
    responses=problem_responses(404, 409, 422),
)
def change_status(
    application_id: uuid.UUID, body: StatusChange, repo: Repo
) -> ApplicationMutation:
    """Manual status change (any status to any other), recorded as a
    ``status_changed`` event; the returned ``event_id`` can be undone."""
    return _call(lambda: service.change_status(repo, application_id, body))


@router.post(
    "/{application_id}/events",
    operation_id="add_application_event",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def add_event(
    application_id: uuid.UUID, body: EventCreate, repo: Repo, response: Response
) -> ApplicationMutation:
    """Log a note, a human reply, an automatic acknowledgement (never counted
    as a reply, no status change), a bounce or a scheduled interview."""
    result = _call(lambda: service.add_event(repo, application_id, body))
    _mutation_status(response, result)
    return result


@router.post(
    "/{application_id}/events/{event_id}/undo",
    operation_id="undo_application_event",
    responses=problem_responses(404, 409),
)
def undo_event(
    application_id: uuid.UUID, event_id: uuid.UUID, repo: Repo
) -> ApplicationMutation:
    """Append a ``reverted`` event for ``event_id`` and recompute the status
    and follow-up. History is never deleted. Repeating is a no-op replay."""
    return _call(lambda: service.undo(repo, application_id, event_id))


@router.post(
    "/{application_id}/contacts",
    operation_id="attach_application_contact",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def attach_contact(
    application_id: uuid.UUID, body: ContactAttach, repo: Repo
) -> ApplicationDetail:
    return _call(lambda: service.attach_contact(repo, application_id, body))


@router.delete(
    "/{application_id}/contacts/{contact_id}",
    operation_id="detach_application_contact",
    status_code=204,
    responses=problem_responses(404),
)
def detach_contact(
    application_id: uuid.UUID, contact_id: uuid.UUID, repo: Repo
) -> Response:
    _call(lambda: service.detach_contact(repo, application_id, contact_id))
    return Response(status_code=204)


# ------------------------------------------------------------------ follow-ups


@follow_ups_router.get(
    "", operation_id="list_follow_ups", responses=problem_responses(422)
)
def list_follow_ups(
    repo: Repo,
    status: FollowUpStatus | None = "open",
    due: FollowUpBucket = "all",
    cursor: Cursor = None,
    limit: Limit = 50,
) -> FollowUpPage:
    """Follow-ups ordered by due date. ``due``: ``overdue`` (before now),
    ``due`` (overdue or due within 24 h), ``upcoming`` (later), ``all``."""
    return _call(
        lambda: service.list_follow_ups(
            repo, status=status, bucket=due, cursor=cursor, limit=limit
        )
    )


@follow_ups_router.post(
    "/{follow_up_id}/complete",
    operation_id="complete_follow_up",
    responses=problem_responses(404, 409),
)
def complete_follow_up(follow_up_id: uuid.UUID, repo: Repo) -> FollowUpOut:
    return _call(lambda: service.complete_follow_up(repo, follow_up_id))


@follow_ups_router.post(
    "/{follow_up_id}/snooze",
    operation_id="snooze_follow_up",
    responses=problem_responses(404, 409, 422),
)
def snooze_follow_up(
    follow_up_id: uuid.UUID, body: FollowUpSnooze, repo: Repo
) -> FollowUpOut:
    """Move the due date to ``until`` or ``days`` from now."""
    return _call(lambda: service.snooze_follow_up(repo, follow_up_id, body))


@follow_ups_router.post(
    "/{follow_up_id}/cancel",
    operation_id="cancel_follow_up",
    responses=problem_responses(404, 409),
)
def cancel_follow_up(follow_up_id: uuid.UUID, repo: Repo) -> FollowUpOut:
    """Cancel by the user (never restored automatically)."""
    return _call(lambda: service.cancel_follow_up(repo, follow_up_id))
