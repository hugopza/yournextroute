import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

ApplicationStatus = Literal[
    "saved",
    "preparing",
    "sent",
    "replied",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "closed",
]
InitialStatus = Literal["saved", "preparing"]
ApplicationKind = Literal["posted", "spontaneous"]
Channel = Literal["email", "linkedin", "web", "other"]
Origin = Literal["manual", "gmail", "ai", "system"]
EventType = Literal[
    "created",
    "status_changed",
    "sent",
    "reply_human",
    "reply_auto",
    "bounce",
    "interview_scheduled",
    "note",
    "follow_up_due",
    "contact_added",
    "contact_removed",
    "reverted",
]
ManualEventType = Literal[
    "note", "reply_human", "reply_auto", "bounce", "interview_scheduled"
]
FollowUpStatus = Literal["open", "done", "cancelled"]
ApplicationSort = Literal["last_activity", "created", "applied", "company", "status"]
FollowUpBucket = Literal["overdue", "due", "upcoming", "all"]

IdempotencyKey = Annotated[
    str,
    Field(
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9_\-]+$",
        description=(
            "Client-generated key (e.g. a UUID). Repeating a request with the "
            "same key returns the original result instead of duplicating it."
        ),
    ),
]


def _no_nul(value: str) -> str:
    """PostgreSQL text cannot hold NUL; reject it as invalid input (422)."""
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed.")
    return value


NoNul = AfterValidator(_no_nul)
Title = Annotated[str, Field(min_length=1, max_length=500), NoNul]
CvLabel = Annotated[str, Field(min_length=1, max_length=300), NoNul]
Notes = Annotated[str, Field(max_length=10_000), NoNul]
MessageText = Annotated[str, Field(max_length=20_000), NoNul]
Role = Annotated[str, Field(min_length=1, max_length=100), NoNul]
ShortText = Annotated[str, Field(max_length=100), NoNul]


class CompanyRef(BaseModel):
    id: uuid.UUID
    name: str


class JobRef(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    canonical_url: str


class FollowUpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    application_id: uuid.UUID
    source_event_id: uuid.UUID | None
    due_at: datetime
    original_due_at: datetime
    status: FollowUpStatus
    origin: str
    cancel_reason: str | None
    cancelled_by_event_id: uuid.UUID | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ApplicationSummary(BaseModel):
    id: uuid.UUID
    company: CompanyRef
    job: JobRef | None
    kind: ApplicationKind
    title: str | None = Field(
        description="Job title snapshot, or the target role of a spontaneous application."
    )
    status: ApplicationStatus
    status_origin: Origin = Field(
        description="Origin of the event that set the current status."
    )
    channels: list[Channel]
    cv_label: str | None
    resume_version_id: uuid.UUID | None = Field(
        description="The résumé version sent (locked once the application is sent)."
    )
    applied_at: datetime | None = Field(
        description="First non-reverted sent event (projection)."
    )
    last_human_reply_at: datetime | None
    last_activity_at: datetime
    contacts_count: int
    open_follow_up: FollowUpOut | None
    follow_up_due: bool = Field(description="An open follow-up is due now.")
    created_at: datetime
    updated_at: datetime


class ApplicationPage(BaseModel):
    items: list[ApplicationSummary]
    next_cursor: str | None


class BoardColumn(BaseModel):
    status: ApplicationStatus
    count: int
    items: list[ApplicationSummary]


class Board(BaseModel):
    columns: list[BoardColumn]


class ApplicationContactOut(BaseModel):
    contact_id: uuid.UUID
    name: str | None
    email: str | None
    contact_role: str | None = Field(description="The contact's job title.")
    role: str | None = Field(description="Role of the contact in this process.")
    verification: str
    company_id: uuid.UUID
    attached_at: datetime


class EventOut(BaseModel):
    id: uuid.UUID
    type: EventType
    origin: Origin
    channel: Channel | None
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus | None
    payload: dict[str, Any]
    explanation: str | None
    occurred_at: datetime
    recorded_at: datetime
    reverts_event_id: uuid.UUID | None
    reverted_by_event_id: uuid.UUID | None
    reversible: bool
    resume_version_id: uuid.UUID | None = Field(
        description="Sent events: the résumé version that went out."
    )


class ApplicationDetail(ApplicationSummary):
    notes: str | None
    contacts: list[ApplicationContactOut]
    events: list[EventOut] = Field(description="Timeline, newest first.")
    follow_ups: list[FollowUpOut]
    other_active_at_company: int = Field(
        description="Other active applications at the same company."
    )


class ApplicationMutation(BaseModel):
    """Result of an action that may append an event (use ``event_id`` for undo)."""

    application: ApplicationDetail
    event_id: uuid.UUID | None
    replayed: bool = Field(
        default=False,
        description="True when the idempotency key matched an earlier request.",
    )
    created_application: bool = Field(
        default=False,
        description="Log sent only: True when a new application was created.",
    )


class ApplicationCreate(BaseModel):
    """From a job (``job_id``) or a company without a job (spontaneous)."""

    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    title: Title | None = None
    status: InitialStatus = "saved"
    channels: list[Channel] = Field(default_factory=list, max_length=4)
    cv_label: CvLabel | None = None
    notes: Notes | None = None
    idempotency_key: IdempotencyKey | None = None


class ApplicationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    channels: list[Channel] | None = Field(default=None, max_length=4)
    cv_label: CvLabel | None = None
    resume_version_id: uuid.UUID | None = Field(
        default=None,
        description="Link a résumé version; it is locked if the application was sent.",
    )
    notes: Notes | None = None


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ApplicationStatus
    occurred_at: AwareDatetime | None = None
    note: Notes | None = None
    idempotency_key: IdempotencyKey | None = None


class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ManualEventType
    occurred_at: AwareDatetime | None = None
    channel: Channel | None = None
    text: MessageText | None = None
    scheduled_at: AwareDatetime | None = Field(
        default=None, description="Required for interview_scheduled."
    )
    interview_kind: ShortText | None = None
    idempotency_key: IdempotencyKey | None = None


class LogSent(BaseModel):
    """Quick "log sent": resolves or creates the application, appends a
    ``sent`` event and schedules the follow-up in one transaction."""

    model_config = ConfigDict(extra="forbid")

    application_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    title: Title | None = None
    channel: Channel
    contact_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    cv_label: CvLabel | None = None
    resume_version_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "The résumé version sent. It is locked (never modifiable again) and "
            "recorded on the event and the application."
        ),
    )
    sent_at: AwareDatetime | None = Field(default=None, description="Defaults to now.")
    message: MessageText | None = None
    idempotency_key: IdempotencyKey | None = None


class ContactAttach(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_id: uuid.UUID
    role: Role | None = None


class FollowUpItem(FollowUpOut):
    company: CompanyRef
    application_title: str | None
    application_status: ApplicationStatus
    overdue: bool


class FollowUpPage(BaseModel):
    items: list[FollowUpItem]
    next_cursor: str | None


class FollowUpSnooze(BaseModel):
    model_config = ConfigDict(extra="forbid")

    until: AwareDatetime | None = None
    days: Annotated[int, Field(ge=1, le=90)] | None = None
