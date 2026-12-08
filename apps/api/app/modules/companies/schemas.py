import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ShortText = Annotated[str, Field(min_length=1, max_length=300)]
Notes = Annotated[str, Field(max_length=10_000)]
Url = Annotated[str, Field(max_length=2000, pattern=r"^https?://\S+$")]
Email = Annotated[
    str, Field(max_length=320, pattern=r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")
]
ContactKind = Literal["generic_email", "person"]
Verification = Literal["verified", "unverified", "inferred"]
Confidence = Literal["high", "medium", "low"]
CompanySort = Literal["name", "open_jobs", "recent"]


class CompanyOut(BaseModel):
    id: uuid.UUID
    name: str
    website: str | None
    domain: str | None
    description: str | None
    sector: str | None
    city: str | None
    country: str | None
    careers_url: str | None
    linkedin_company_url: str | None
    ats_type: str | None
    ats_verified: bool
    is_startup: bool
    founded_year: int | None
    size_hint: str | None
    stage: str | None
    tech_tags: list[str]
    is_private: bool = Field(
        description="True for a manual entry visible only to the current user."
    )
    open_jobs_count: int
    watching: bool
    created_at: datetime
    updated_at: datetime


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    kind: ContactKind
    name: str | None
    role: str | None
    email: str | None
    profile_url: str | None
    verification: Verification
    confidence: Confidence | None
    source_url: str | None
    verified_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class CompanyDetail(CompanyOut):
    provenance_urls: list[str]
    notes: str | None
    fit_reason: str | None
    contacts: list[ContactOut]


class CompanyPage(BaseModel):
    items: list[CompanyOut]
    next_cursor: str | None


class CompanyCreate(BaseModel):
    """A private manual company, visible only to its creator."""

    model_config = ConfigDict(extra="forbid")

    name: ShortText
    website: Url | None = None
    description: Notes | None = None
    sector: ShortText | None = None
    city: ShortText | None = None
    country: ShortText | None = None
    careers_url: Url | None = None
    linkedin_company_url: Url | None = None
    is_startup: bool = False


class UserCompanyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    watching: bool | None = None
    notes: Notes | None = None


class UserCompanyOut(BaseModel):
    company_id: uuid.UUID
    watching: bool
    notes: str | None
    fit_reason: str | None
    updated_at: datetime


class ContactCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID
    kind: ContactKind
    name: ShortText | None = None
    role: ShortText | None = None
    email: Email | None = None
    profile_url: Url | None = None
    verification: Verification = "unverified"
    confidence: Confidence | None = None
    source_url: Url | None = None
    verified_at: datetime | None = None
    notes: Notes | None = None


class ContactUpdate(BaseModel):
    """Partial update: only fields present in the body change (null clears)."""

    model_config = ConfigDict(extra="forbid")

    kind: ContactKind | None = None
    name: ShortText | None = None
    role: ShortText | None = None
    email: Email | None = None
    profile_url: Url | None = None
    verification: Verification | None = None
    confidence: Confidence | None = None
    source_url: Url | None = None
    verified_at: datetime | None = None
    notes: Notes | None = None


class ContactPage(BaseModel):
    items: list[ContactOut]
    next_cursor: str | None
