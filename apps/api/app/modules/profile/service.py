import hashlib
import json
import uuid
from typing import Any

from app.modules.profile.models import ProfileVersion, UserProfile
from app.modules.profile.repo import ProfileRepo
from app.modules.profile.schemas import (
    ProfileFacts,
    ProfileOut,
    ProfilePreferences,
    ProfileUpdate,
    ProfileVersionOut,
    ProfileVersionPage,
    ProfileVersionSummary,
)


class ProfileNotFoundError(LookupError):
    pass


def content_hash(facts: dict[str, Any], preferences: dict[str, Any]) -> str:
    """SHA-256 of the canonical JSON of facts + preferences."""
    canonical = json.dumps(
        {"facts": facts, "preferences": preferences},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_empty_profile(repo: ProfileRepo) -> UserProfile:
    return repo.create_empty()


def _get_or_create(repo: ProfileRepo, *, for_update: bool = False) -> UserProfile:
    profile = repo.get(for_update=for_update)
    if profile is None:
        profile = repo.create_empty()
        if for_update:
            profile = repo.get(for_update=True) or profile
    return profile


def _to_out(repo: ProfileRepo, profile: UserProfile) -> ProfileOut:
    current = (
        repo.get_version(profile.current_version_id)
        if profile.current_version_id
        else None
    )
    return ProfileOut(
        facts=ProfileFacts.model_validate(profile.facts),
        preferences=ProfilePreferences.model_validate(profile.preferences),
        current_version=ProfileVersionSummary.model_validate(current)
        if current
        else None,
        updated_at=profile.updated_at,
    )


def get_profile(repo: ProfileRepo) -> ProfileOut:
    return _to_out(repo, _get_or_create(repo))


def update_profile(
    repo: ProfileRepo, update: ProfileUpdate, *, origin: str = "manual"
) -> ProfileOut:
    """Replace the profile content and record an immutable version.

    If the content is identical to the current version, no new version is
    created (the hash would be the same; versions represent real changes).
    """
    profile = _get_or_create(repo, for_update=True)  # row lock serialises version_no
    facts = update.facts.model_dump(mode="json")
    preferences = update.preferences.model_dump(mode="json")
    digest = content_hash(facts, preferences)

    current = (
        repo.get_version(profile.current_version_id)
        if profile.current_version_id
        else None
    )
    if current is not None and current.content_hash == digest:
        return _to_out(repo, profile)

    version = repo.add_version(
        version_no=repo.max_version_no() + 1,
        facts=facts,
        preferences=preferences,
        content_hash=digest,
        origin=origin,
    )
    profile.facts = facts
    profile.preferences = preferences
    profile.current_version_id = version.id
    repo.db.flush()
    repo.db.refresh(profile)
    return _to_out(repo, profile)


def list_versions(
    repo: ProfileRepo, *, cursor: str | None, limit: int
) -> ProfileVersionPage:
    before: int | None = None
    if cursor:
        try:
            before = int(cursor)
        except ValueError as exc:
            raise ValueError("Invalid cursor.") from exc
    rows = list(repo.list_versions(before_version_no=before, limit=limit + 1))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return ProfileVersionPage(
        items=[ProfileVersionSummary.model_validate(r) for r in rows],
        next_cursor=str(rows[-1].version_no) if has_more and rows else None,
    )


def get_version(repo: ProfileRepo, version_id: uuid.UUID) -> ProfileVersionOut:
    version: ProfileVersion | None = repo.get_version(version_id)
    if version is None:
        raise ProfileNotFoundError(str(version_id))
    return ProfileVersionOut.model_validate(version)
