"""Matching for one user: loads the user's profile, computes matches on the fly
and caches them in-process by (job content hash, profile version, rules
version, day, startup flag). No migrations, no stored scores."""

import threading
import uuid
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.modules.companies.models import Company
from app.modules.jobs.models import Job
from app.modules.matching.rules import (
    RULES_VERSION,
    JobInput,
    ProfileInput,
    compute_match,
)
from app.modules.matching.schemas import Match
from app.modules.profile.models import UserProfile

_CACHE_MAX = 20_000
_cache: OrderedDict[tuple[str, str, str, str, bool], Match] = OrderedDict()
_lock = threading.Lock()


def clear_cache() -> None:
    with _lock:
        _cache.clear()


@dataclass(frozen=True)
class MatchContext:
    """Everything needed to match jobs for the requesting user."""

    profile: ProfileInput
    profile_key: str
    today: date
    db: Session

    def match_jobs(self, jobs: Iterable[Job]) -> dict[uuid.UUID, Match]:
        job_list = list(jobs)
        startup = _startup_flags(
            self.db, {j.company_id for j in job_list if j.company_id}
        )
        out: dict[uuid.UUID, Match] = {}
        for job in job_list:
            is_startup = startup.get(job.company_id, False) if job.company_id else False
            key = (
                job.content_hash,
                self.profile_key,
                RULES_VERSION,
                self.today.isoformat(),
                is_startup,
            )
            with _lock:
                cached = _cache.get(key)
                if cached is not None:
                    _cache.move_to_end(key)
            if cached is None:
                cached = compute_match(
                    JobInput(
                        title=job.title,
                        description=job.description_text or "",
                        location_raw=job.location_raw,
                        city=job.city,
                        country=job.country,
                        workplace=job.workplace,
                        department=job.department,
                        company_is_startup=is_startup,
                    ),
                    self.profile,
                    self.today,
                )
                with _lock:
                    _cache[key] = cached
                    while len(_cache) > _CACHE_MAX:
                        _cache.popitem(last=False)
            out[job.id] = cached
        return out


def _startup_flags(db: Session, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, bool]:
    if not company_ids:
        return {}
    rows = db.execute(
        select(Company.id, Company.is_startup).where(Company.id.in_(company_ids))
    ).all()
    return {cid: bool(flag) for cid, flag in rows}


def build_context(db: Session, user_id: uuid.UUID) -> MatchContext:
    """Context from the requesting user's own profile (user_id filter + RLS)."""
    row = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    facts = row.facts if row else {}
    prefs = row.preferences if row else {}
    version = str(row.current_version_id) if row and row.current_version_id else "none"
    return MatchContext(
        profile=ProfileInput.from_dicts(facts, prefs),
        profile_key=f"{user_id}:{version}",
        today=utcnow().date(),
        db=db,
    )


def is_recommended(match: Match, min_score: int) -> bool:
    """Unscored jobs (empty profile) are not penalised; seniority flags exclude."""
    if match.blocks_recommended:
        return False
    return match.score is None or match.score >= min_score


def sort_key_matches(items: Sequence[tuple[Job, Match]]) -> list[tuple[Job, Match]]:
    """Highest score first; unscored last; ties by newest."""
    return sorted(
        items,
        key=lambda jm: (
            -(jm[1].score if jm[1].score is not None else -1),
            -jm[0].first_seen_at.timestamp(),
            str(jm[0].id),
        ),
    )
