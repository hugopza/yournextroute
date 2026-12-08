import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PeriodName = Literal["7d", "30d", "90d", "all"]
ActionType = Literal["follow_up_overdue", "follow_up_due", "preparing"]


class PeriodOut(BaseModel):
    name: PeriodName
    start: datetime | None = Field(description="Null for 'all'.")
    end: datetime
    previous_start: datetime | None
    previous_end: datetime | None


class Metric(BaseModel):
    current: int
    previous: int | None = Field(
        description="Same metric for the preceding period of equal length; null for 'all'."
    )


class OverviewMetrics(BaseModel):
    new_opportunities: Metric = Field(
        description=(
            "Visible jobs first seen in the period, excluding dismissed jobs and "
            "possible duplicates."
        )
    )
    applications_sent: Metric = Field(
        description=(
            "Applications whose first non-reverted sent event (or manual change "
            "to Sent) is in the period; once per application."
        )
    )
    human_replies: Metric = Field(
        description=(
            "Applications whose first non-reverted human reply (reply_human event "
            "or change to Replied) is in the period. Automatic acknowledgements "
            "are never counted."
        )
    )
    interviews: Metric = Field(
        description=(
            "Applications whose first interview_scheduled event (or change to "
            "Interview) is in the period."
        )
    )
    companies_contacted: Metric = Field(
        description=(
            "Distinct companies with at least one non-reverted sent event in the "
            "period (not the same as applications sent)."
        )
    )


class PendingAction(BaseModel):
    type: ActionType
    application_id: uuid.UUID
    follow_up_id: uuid.UUID | None
    company_name: str
    title: str | None
    due_at: datetime | None


class SourceIssue(BaseModel):
    id: uuid.UUID
    name: str
    health: str
    last_error: str | None
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    consecutive_failures: int


class SyncStatus(BaseModel):
    last_sync_at: datetime | None = Field(
        description="Latest sync attempt over the user's subscribed sources."
    )
    last_success_at: datetime | None
    sources_total: int
    failing_sources: list[SourceIssue]


class Overview(BaseModel):
    period: PeriodOut
    metrics: OverviewMetrics
    pipeline: dict[str, int] = Field(
        description="Current count per status (snapshot, not period-based)."
    )
    pending_actions: list[PendingAction]
    sync: SyncStatus
