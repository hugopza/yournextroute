import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.errors import problem_responses
from app.modules.identity.deps import CurrentAuth
from app.modules.profile import service
from app.modules.profile.repo import ProfileRepo
from app.modules.profile.schemas import (
    ProfileOut,
    ProfileUpdate,
    ProfileVersionOut,
    ProfileVersionPage,
)

router = APIRouter(
    prefix="/api/v1/profile", tags=["profile"], responses=problem_responses(401)
)


def get_profile_repo(auth: CurrentAuth) -> ProfileRepo:
    """The only way to obtain a ProfileRepo: bound to the authenticated user."""
    return ProfileRepo(auth.db, auth.user.id)


Repo = Annotated[ProfileRepo, Depends(get_profile_repo)]


@router.get("", operation_id="get_profile")
def get_profile(repo: Repo) -> ProfileOut:
    return service.get_profile(repo)


@router.put("", operation_id="update_profile", responses=problem_responses(422))
def update_profile(body: ProfileUpdate, repo: Repo) -> ProfileOut:
    """Replace the profile content. A change creates a new immutable version;
    an identical submission returns the current version unchanged."""
    return service.update_profile(repo, body)


@router.get(
    "/versions", operation_id="list_profile_versions", responses=problem_responses(422)
)
def list_versions(
    repo: Repo,
    cursor: Annotated[str | None, Query(max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProfileVersionPage:
    try:
        return service.list_versions(repo, cursor=cursor, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/versions/{version_id}",
    operation_id="get_profile_version",
    responses=problem_responses(404),
)
def get_version(version_id: uuid.UUID, repo: Repo) -> ProfileVersionOut:
    try:
        return service.get_version(repo, version_id)
    except service.ProfileNotFoundError as exc:
        raise HTTPException(
            status_code=404, detail="Profile version not found."
        ) from exc
