import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

Channel = Literal[
    "email", "linkedin_invite", "linkedin_message", "cover_letter", "follow_up"
]
MessageStatus = Literal["draft", "used"]


def _no_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed.")
    return value


Subject = Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_no_nul)]
Body = Annotated[str, Field(min_length=1, max_length=20_000), AfterValidator(_no_nul)]
Detail = Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_no_nul)]


class MessageCheck(BaseModel):
    rule: str
    ok: bool
    detail: str


class MessageOut(BaseModel):
    id: uuid.UUID
    channel: Channel
    status: MessageStatus
    subject: str | None
    body: str
    application_id: uuid.UUID | None
    company_id: uuid.UUID | None
    job_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    attached_cv_version_id: uuid.UUID | None
    origin: Literal["template", "manual"]
    template_version: str | None
    prompt_version: str | None
    language: str
    max_chars: int | None = Field(description="LinkedIn invite character limit.")
    placeholders: list[str] = Field(
        description="Unresolved [placeholders] in the text."
    )
    missing_info: list[str]
    checks: list[MessageCheck]
    warnings: list[str]
    used_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MessagePage(BaseModel):
    items: list[MessageOut]
    next_cursor: str | None


class _Targets(BaseModel):
    application_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    attached_cv_version_id: uuid.UUID | None = Field(
        default=None,
        description="The CV version attached; the text may say so only when set.",
    )


class MessageGenerate(_Targets):
    """Draft from a deterministic template (no AI)."""

    model_config = ConfigDict(extra="forbid")

    channel: Channel
    verified_detail: Detail | None = Field(
        default=None,
        description=(
            "Something about the company you verified yourself. Without it the "
            "draft keeps a [placeholder] instead of inventing one."
        ),
    )
    max_chars: Annotated[int, Field(ge=50, le=300)] | None = Field(
        default=None, description="LinkedIn invite limit (default 200, max 300)."
    )
    language: Literal["en"] | None = None


class MessageCreate(_Targets):
    """A message written by hand."""

    model_config = ConfigDict(extra="forbid")

    channel: Channel
    subject: Subject | None = None
    body: Body
    max_chars: Annotated[int, Field(ge=50, le=300)] | None = None


class MessageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: Subject | None = None
    body: Body | None = None
    contact_id: uuid.UUID | None = None
    attached_cv_version_id: uuid.UUID | None = None
