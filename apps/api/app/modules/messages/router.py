import uuid
from collections.abc import Callable
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.errors import problem_responses
from app.core.query import InvalidCursorError
from app.modules.identity.deps import CurrentAuth
from app.modules.messages import service
from app.modules.messages.schemas import (
    Channel,
    MessageCreate,
    MessageGenerate,
    MessageOut,
    MessagePage,
    MessageStatus,
    MessageUpdate,
)
from app.modules.messages.service import MessageRepo

router = APIRouter(
    prefix="/api/v1/messages", tags=["messages"], responses=problem_responses(401)
)

T = TypeVar("T")


def get_message_repo(auth: CurrentAuth) -> MessageRepo:
    """The only way to obtain a MessageRepo: bound to the authenticated user."""
    return MessageRepo(auth.db, auth.user.id)


Repo = Annotated[MessageRepo, Depends(get_message_repo)]


def _call(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (service.InvalidRequestError, InvalidCursorError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/generate",
    operation_id="generate_message",
    status_code=201,
    responses=problem_responses(404, 422),
)
def generate(body: MessageGenerate, repo: Repo) -> MessageOut:
    """Draft a message from a deterministic template using only confirmed
    profile facts, the job, the company name and a detail you verified.
    Missing facts become [placeholders]; nothing is sent."""
    return _call(lambda: service.generate(repo, body))


@router.post(
    "",
    operation_id="create_message",
    status_code=201,
    responses=problem_responses(404, 422),
)
def create(body: MessageCreate, repo: Repo) -> MessageOut:
    return _call(lambda: service.create(repo, body))


@router.get("", operation_id="list_messages", responses=problem_responses(422))
def list_messages(
    repo: Repo,
    application_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    status: MessageStatus | None = None,
    channel: Channel | None = None,
    cursor: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessagePage:
    return _call(
        lambda: service.list_messages(
            repo,
            application_id=application_id,
            company_id=company_id,
            status=status,
            channel=channel,
            cursor=cursor,
            limit=limit,
        )
    )


@router.get(
    "/{message_id}", operation_id="get_message", responses=problem_responses(404)
)
def get(message_id: uuid.UUID, repo: Repo) -> MessageOut:
    return _call(lambda: service.get(repo, message_id))


@router.patch(
    "/{message_id}",
    operation_id="update_message",
    responses=problem_responses(404, 409, 422),
)
def update(message_id: uuid.UUID, body: MessageUpdate, repo: Repo) -> MessageOut:
    """Edit a draft (a used message is frozen: 409)."""
    return _call(lambda: service.update(repo, message_id, body))


@router.delete(
    "/{message_id}",
    operation_id="delete_message",
    status_code=204,
    response_class=Response,
    responses=problem_responses(404, 409),
)
def delete(message_id: uuid.UUID, repo: Repo) -> Response:
    _call(lambda: service.delete(repo, message_id))
    return Response(status_code=204)


@router.post(
    "/{message_id}/mark-used",
    operation_id="mark_message_used",
    responses=problem_responses(404, 409),
)
def mark_used(message_id: uuid.UUID, repo: Repo) -> MessageOut:
    """You sent it (manually). Freezes the draft and locks the attached CV."""
    return _call(lambda: service.mark_used(repo, message_id))
