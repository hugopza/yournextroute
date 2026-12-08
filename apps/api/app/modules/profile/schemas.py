"""Structured profile contract.

Everything is optional and empty by default: the system never pre-fills or
assumes facts (nationality, work authorisation, seniority, ...). Items carry
``confirmed`` so imported/AI-extracted facts can later be distinguished from
facts the user confirmed; manual entries default to confirmed.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ShortText = Annotated[str, Field(min_length=1, max_length=200)]
LongText = Annotated[str, Field(max_length=10_000)]
# Partial dates as found in CVs: YYYY, YYYY-MM or YYYY-MM-DD.
PartialDate = Annotated[
    str, Field(pattern=r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
]
Url = Annotated[str, Field(max_length=2000, pattern=r"^https?://\S+$")]
Tags = Annotated[list[ShortText], Field(max_length=100)]

WorkMode = Literal["remote", "hybrid", "onsite"]
Seniority = Literal[
    "intern",
    "junior",
    "mid",
    "senior",
    "staff",
    "principal",
    "lead",
    "manager",
    "director",
    "executive",
]


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool = True


class ExperienceItem(_Item):
    title: ShortText
    company: ShortText
    location: ShortText | None = None
    start_date: PartialDate | None = None
    end_date: PartialDate | None = None
    current: bool = False
    description: LongText | None = None
    highlights: Annotated[
        list[Annotated[str, Field(max_length=1000)]], Field(max_length=50)
    ] = []
    skills: Tags = []


class EducationItem(_Item):
    institution: ShortText
    degree: ShortText | None = None
    field_of_study: ShortText | None = None
    start_date: PartialDate | None = None
    end_date: PartialDate | None = None
    description: LongText | None = None


class ProjectItem(_Item):
    name: ShortText
    role: ShortText | None = None
    url: Url | None = None
    start_date: PartialDate | None = None
    end_date: PartialDate | None = None
    description: LongText | None = None
    skills: Tags = []


class LanguageItem(_Item):
    language: ShortText
    # Free text or CEFR level (A1..C2, native); not validated against a list.
    level: Annotated[str, Field(max_length=50)] | None = None


class SkillItem(_Item):
    name: ShortText
    level: Annotated[str, Field(max_length=50)] | None = None
    years: Annotated[int, Field(ge=0, le=60)] | None = None


class ProfileFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: Annotated[str, Field(max_length=300)] | None = None
    summary: LongText | None = None
    experience: Annotated[list[ExperienceItem], Field(max_length=100)] = []
    education: Annotated[list[EducationItem], Field(max_length=50)] = []
    projects: Annotated[list[ProjectItem], Field(max_length=100)] = []
    languages: Annotated[list[LanguageItem], Field(max_length=30)] = []
    skills: Annotated[list[SkillItem], Field(max_length=300)] = []


class ProfilePreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    locations: Tags = []
    open_to_relocation: bool | None = None
    target_roles: Tags = []
    seniority: Annotated[list[Seniority], Field(max_length=10)] = []
    company_types: Tags = []
    sectors: Tags = []
    work_modes: Annotated[list[WorkMode], Field(max_length=3)] = []
    # Only what the user chooses to state; never inferred. Null = not provided.
    work_authorization: Annotated[str, Field(max_length=500)] | None = None


class ProfileUpdate(BaseModel):
    """Full replacement of the profile content."""

    model_config = ConfigDict(extra="forbid")

    facts: ProfileFacts
    preferences: ProfilePreferences


class ProfileVersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_no: int
    content_hash: str
    origin: Literal["manual", "import", "ai_extract_confirmed"]
    created_at: datetime


class ProfileVersionOut(ProfileVersionSummary):
    facts: ProfileFacts
    preferences: ProfilePreferences


class ProfileOut(BaseModel):
    facts: ProfileFacts
    preferences: ProfilePreferences
    current_version: ProfileVersionSummary | None
    updated_at: datetime


class ProfileVersionPage(BaseModel):
    items: list[ProfileVersionSummary]
    next_cursor: str | None
