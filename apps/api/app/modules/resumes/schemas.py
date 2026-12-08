import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.modules.files.service import StoredFileOut
from app.modules.profile.schemas import ProfileFacts
from app.modules.resumes.cv_schema import ResumeContent
from app.modules.resumes.tailoring import (
    REWRITE_FIELDS,
    Keyword,
    Patch,
    PatchOp,
    PatchSection,
)

VersionKind = Literal["original_import", "manual", "tailored"]


def _no_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed.")
    return value


Name = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_no_nul)]
Note = Annotated[str, Field(max_length=1000), AfterValidator(_no_nul)]


class ResumeVersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    resume_id: uuid.UUID
    version_no: int
    parent_version_id: uuid.UUID | None
    kind: VersionKind
    content_hash: str
    source_file_id: uuid.UUID | None
    job_id: uuid.UUID | None
    company_id: uuid.UUID | None
    change_notes: dict[str, Any]
    locked_at: datetime | None = Field(
        description="Set when the version was sent; it can never change."
    )
    created_at: datetime


class ResumeVersionOut(ResumeVersionSummary):
    content: ResumeContent


class ResumeOut(BaseModel):
    id: uuid.UUID
    name: str
    is_base: bool
    created_at: datetime
    updated_at: datetime
    latest_version: ResumeVersionSummary | None
    versions_count: int


class ResumeDetail(ResumeOut):
    versions: list[ResumeVersionSummary] = Field(description="Newest first.")


class ResumeCreate(BaseModel):
    """A résumé written by hand (no file). Items without ``id`` get one."""

    model_config = ConfigDict(extra="forbid")

    name: Name
    is_base: bool = True
    content: ResumeContent


class ResumeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    is_base: bool | None = None


class VersionEdit(BaseModel):
    """Full replacement content; creates a new ``manual`` version (the
    edited version is never changed). Items without ``id`` get one."""

    model_config = ConfigDict(extra="forbid")

    content: ResumeContent
    note: Note | None = None


class ImportStats(BaseModel):
    lines: int
    pages: int
    work: int
    education: int
    projects: int
    skills: int
    languages: int


class UnparsedSection(BaseModel):
    heading: str
    lines: list[str]


class ImportDraft(BaseModel):
    """Parsed draft for review. Nothing is saved except the original file:
    confirm with ``POST /resumes/import/confirm``."""

    source_file: StoredFileOut
    draft: ResumeContent
    suggested_profile: ProfileFacts = Field(
        description="Profile facts derived from the draft (all unconfirmed)."
    )
    sections_detected: list[str]
    unparsed_sections: list[UnparsedSection]
    warnings: list[str]
    stats: ImportStats
    notice: str


class ImportConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file_id: uuid.UUID
    name: Name
    content: ResumeContent = Field(description="The reviewed (possibly edited) draft.")
    apply_to_profile: bool = Field(
        default=False,
        description="Also replace the profile facts (creates a profile version).",
    )
    profile_facts: ProfileFacts | None = Field(
        default=None,
        description="Reviewed profile facts; derived from ``content`` when omitted.",
    )


class ImportConfirmed(BaseModel):
    resume: ResumeOut
    version: ResumeVersionOut
    profile_version_id: uuid.UUID | None
    profile_warnings: list[str]


class TailoringCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version_id: uuid.UUID
    job_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None


class TailoringOut(BaseModel):
    id: uuid.UUID
    base_version_id: uuid.UUID
    job_id: uuid.UUID | None
    company_id: uuid.UUID | None
    status: Literal["open", "materialised", "discarded"]
    engine: str
    keywords: list[Keyword]
    patches: list[Patch]
    result_version_id: uuid.UUID | None
    ai_used: bool = Field(
        default=False, description="Always false: the 'none' AI provider is active."
    )
    created_at: datetime
    updated_at: datetime


class UserPatchCreate(BaseModel):
    """A change written by the user. ``rewrite`` is only possible here."""

    model_config = ConfigDict(extra="forbid")

    op: PatchOp
    section: PatchSection
    parent_id: Annotated[str, Field(max_length=40)] | None = None
    target_id: Annotated[str, Field(max_length=40)] | None = None
    order: (
        Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=300)]
        | None
    ) = None
    field: REWRITE_FIELDS | None = None
    new_text: Annotated[str, Field(max_length=5000), AfterValidator(_no_nul)] | None = (
        None
    )
    reason: Note | None = None


class PatchDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepted", "rejected", "pending"]


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["pdf", "docx"] = "pdf"


class ExportOut(BaseModel):
    id: uuid.UUID
    resume_version_id: uuid.UUID
    format: Literal["pdf", "docx"]
    template: str
    created_at: datetime
    file: StoredFileOut
