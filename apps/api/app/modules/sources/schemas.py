import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

BoardSourceType = Literal["greenhouse", "ashby", "lever"]
SourceType = Literal["greenhouse", "ashby", "lever", "manual"]
SourceHealth = Literal["unknown", "ok", "degraded", "failing", "unsupported"]
SubscriptionStatus = Literal["active", "paused"]
IntervalHours = Annotated[int, Field(ge=1, le=168)]
BoardToken = Annotated[
    str, Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
]


class SourceCreate(BaseModel):
    """Subscribe to a public ATS board. The board is shared: if another user
    already added it, the existing catalog source is reused."""

    model_config = ConfigDict(extra="forbid")

    source_type: BoardSourceType
    board_token: BoardToken
    company_name: Annotated[str, Field(min_length=1, max_length=300)] | None = Field(
        default=None,
        description="Verified display name, used when the board omits it. "
        "Only applied when the source is created.",
    )
    company_id: uuid.UUID | None = None
    interval_hours: IntervalHours = 6


class SubscriptionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SubscriptionStatus | None = None
    interval_hours: IntervalHours | None = None


class SubscriptionOut(BaseModel):
    status: SubscriptionStatus
    interval_hours: int
    created_at: datetime
    updated_at: datetime


class SyncRunOut(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    trigger: Literal["schedule", "manual", "import"]
    triggered_by_me: bool
    status: Literal["running", "succeeded", "partial", "failed"]
    started_at: datetime
    finished_at: datetime | None
    is_full_listing: bool
    fetched_count: int
    created_count: int
    updated_count: int
    unchanged_count: int
    closed_count: int
    reopened_count: int
    item_error_count: int
    error_code: str | None
    error_message: str | None
    errors: list[dict[str, Any]]


class SourceOut(BaseModel):
    id: uuid.UUID
    source_type: SourceType
    board_token: str | None
    name: str
    company_id: uuid.UUID | None
    health: SourceHealth
    syncable: bool = Field(
        description="False when no connector exists yet (e.g. lever)."
    )
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    consecutive_failures: int
    last_error: str | None
    subscription: SubscriptionOut
    last_run: SyncRunOut | None


class SourceList(BaseModel):
    items: list[SourceOut]


class SyncRunList(BaseModel):
    items: list[SyncRunOut]


class SyncAllAccepted(BaseModel):
    queued_source_ids: list[uuid.UUID]
    skipped_source_ids: list[uuid.UUID] = Field(
        description="Subscribed sources without a connector (not synced)."
    )
