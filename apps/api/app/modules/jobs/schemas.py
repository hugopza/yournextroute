import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.matching.schemas import Match

JobStatus = Literal["open", "closed_evidence", "unknown"]
Workplace = Literal["remote", "hybrid", "onsite", "unknown"]
UserJobState = Literal["new", "saved", "dismissed"]
JobSort = Literal[
    "newest", "oldest", "posted", "last_seen", "title", "company", "match"
]
JobFit = Literal["all", "recommended", "low"]


class JobSummary(BaseModel):
    id: uuid.UUID
    title: str
    company_id: uuid.UUID | None
    company_name: str | None
    location_raw: str | None
    city: str | None
    country: str | None
    workplace: Workplace
    employment_type: str | None
    department: str | None
    seniority: str | None = Field(
        description="Hint derived from the title only; may be absent or imprecise."
    )
    canonical_url: str
    apply_url: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    status: JobStatus
    closed_at: datetime | None
    possible_duplicate_of_id: uuid.UUID | None
    is_private: bool
    state: UserJobState
    has_notes: bool
    match: Match | None = Field(
        default=None,
        description="Compatibility with the requesting user's profile "
        "(deterministic rules; not a probability of being hired).",
    )


class JobProvenance(BaseModel):
    source_id: uuid.UUID
    source_type: str
    source_name: str
    external_id: str
    source_url: str
    first_seen_at: datetime
    last_seen_at: datetime
    gone_at: datetime | None


class JobDetail(JobSummary):
    description_html_safe: str | None = Field(
        description="Sanitised (nh3 allowlist) HTML. Raw source HTML is never returned."
    )
    description_text: str | None
    seniority_evidence: str | None
    closed_evidence: dict[str, Any] | None
    notes: str | None
    sources: list[JobProvenance]


class JobPage(BaseModel):
    items: list[JobSummary]
    next_cursor: str | None


class UserJobUpdate(BaseModel):
    """Partial update of the user's private state for a job."""

    model_config = ConfigDict(extra="forbid")

    state: UserJobState | None = None
    notes: Annotated[str, Field(max_length=10_000)] | None = None


class UserJobOut(BaseModel):
    job_id: uuid.UUID
    state: UserJobState
    state_changed_at: datetime | None
    notes: str | None
    updated_at: datetime
