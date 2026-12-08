"""Structured CV content (``cv.v1``), JSON Resume–like.

Every item (work, education, project, skill, language) and every highlight
bullet carries a stable fact ``id``. Tailoring patches reference these ids;
they never invent new ones. ``hidden`` items stay in the content (so the
original facts are never lost) but are not rendered.
"""

import hashlib
import json
import re
import secrets
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "cv.v1"
SECTIONS = ("work", "education", "projects", "skills", "languages")
Section = Literal["work", "education", "projects", "skills", "languages"]


def _no_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed.")
    return value


NoNul = AfterValidator(_no_nul)
FactId = Annotated[str, Field(pattern=r"^[a-z]{1,4}_[a-z0-9]{4,16}$")]
Short = Annotated[str, Field(min_length=1, max_length=300), NoNul]
Text = Annotated[str, Field(max_length=5000), NoNul]
PartialDate = Annotated[
    str, Field(pattern=r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")
]
Url = Annotated[str, Field(max_length=2000, pattern=r"^https?://\S+$")]


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def _id_field(prefix: str) -> Any:
    """Stable fact id; generated when a client submits a new item without one."""
    return Field(default_factory=lambda: new_id(prefix))


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(_M):
    network: Short | None = None
    url: Url
    username: Short | None = None


class Basics(_M):
    name: Short | None = None
    label: Short | None = None
    email: Annotated[str, Field(max_length=320), NoNul] | None = None
    phone: Annotated[str, Field(max_length=50), NoNul] | None = None
    url: Url | None = None
    location: Short | None = None
    summary: Text | None = None
    profiles: Annotated[list[Profile], Field(max_length=20)] = []


class Highlight(_M):
    id: FactId = _id_field("h")
    text: Annotated[str, Field(min_length=1, max_length=1000), NoNul]
    hidden: bool = False


Highlights = Annotated[list[Highlight], Field(max_length=50)]
Keywords = Annotated[list[Short], Field(max_length=100)]


class WorkItem(_M):
    id: FactId = _id_field("w")
    name: Short | None = Field(default=None, description="Employer.")
    position: Short | None = None
    location: Short | None = None
    start_date: PartialDate | None = None
    end_date: PartialDate | None = None
    current: bool = False
    summary: Text | None = None
    highlights: Highlights = []
    keywords: Keywords = []
    hidden: bool = False


class EducationItem(_M):
    id: FactId = _id_field("e")
    institution: Short | None = None
    study_type: Short | None = Field(default=None, description="Degree.")
    area: Short | None = None
    location: Short | None = None
    start_date: PartialDate | None = None
    end_date: PartialDate | None = None
    score: Annotated[str, Field(max_length=100), NoNul] | None = None
    highlights: Highlights = []
    hidden: bool = False


class ProjectItem(_M):
    id: FactId = _id_field("p")
    name: Short
    description: Text | None = None
    url: Url | None = None
    start_date: PartialDate | None = None
    end_date: PartialDate | None = None
    highlights: Highlights = []
    keywords: Keywords = []
    hidden: bool = False


class SkillItem(_M):
    id: FactId = _id_field("s")
    name: Short
    category: Short | None = None
    level: Annotated[str, Field(max_length=50), NoNul] | None = None
    hidden: bool = False


class LanguageItem(_M):
    id: FactId = _id_field("l")
    language: Short
    fluency: Annotated[str, Field(max_length=100), NoNul] | None = None
    hidden: bool = False


class ResumeContent(_M):
    schema_version: Literal["cv.v1"] = "cv.v1"
    basics: Basics = Basics()
    work: Annotated[list[WorkItem], Field(max_length=100)] = []
    education: Annotated[list[EducationItem], Field(max_length=50)] = []
    projects: Annotated[list[ProjectItem], Field(max_length=100)] = []
    skills: Annotated[list[SkillItem], Field(max_length=300)] = []
    languages: Annotated[list[LanguageItem], Field(max_length=30)] = []

    @model_validator(mode="after")
    def unique_ids(self) -> "ResumeContent":
        seen: set[str] = set()
        for fact_id in all_ids(self):
            if fact_id in seen:
                raise ValueError(f"Duplicate fact id {fact_id!r}.")
            seen.add(fact_id)
        return self


def all_ids(content: ResumeContent) -> list[str]:
    ids: list[str] = []
    for section in SECTIONS:
        for item in getattr(content, section):
            ids.append(item.id)
            for h in getattr(item, "highlights", []):
                ids.append(h.id)
    return ids


def canonical_json(content: ResumeContent) -> str:
    return json.dumps(
        content.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def content_hash(content: ResumeContent) -> str:
    return hashlib.sha256(canonical_json(content).encode("utf-8")).hexdigest()


_ID_PREFIX = {
    "work": "w",
    "education": "e",
    "projects": "p",
    "skills": "s",
    "languages": "l",
}


def assign_missing_ids(raw: dict[str, Any]) -> dict[str, Any]:
    """Give new items/highlights in a user-submitted document an id, so
    manual edits may add facts without inventing ids client-side."""
    data = dict(raw)
    for section, prefix in _ID_PREFIX.items():
        items = data.get(section)
        if not isinstance(items, list):
            continue
        fixed = []
        for item in items:
            if isinstance(item, dict):
                item = dict(item)
                if not item.get("id"):
                    item["id"] = new_id(prefix)
                hls = item.get("highlights")
                if isinstance(hls, list):
                    item["highlights"] = [
                        {**h, "id": h.get("id") or new_id("h")}
                        if isinstance(h, dict)
                        else h
                        for h in hls
                    ]
            fixed.append(item)
        data[section] = fixed
    return data


_WS = re.compile(r"\s+")


def item_text(item: BaseModel) -> str:
    """All visible text of an item (for keyword matching and fact checks)."""
    parts: list[str] = []
    for name, value in item:
        if name in ("id", "hidden", "start_date", "end_date"):
            continue
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            for v in value:
                if isinstance(v, str):
                    parts.append(v)
                elif isinstance(v, Highlight):
                    parts.append(v.text)
    return _WS.sub(" ", " ".join(parts)).strip()


def facts_corpus(content: ResumeContent) -> str:
    parts = [
        content.basics.label or "",
        content.basics.summary or "",
        content.basics.name or "",
        content.basics.location or "",
    ]
    years: set[str] = set()
    for section in SECTIONS:
        for item in getattr(content, section):
            parts.append(item_text(item))
            for attr in ("start_date", "end_date"):
                value = getattr(item, attr, None)
                if value:
                    years.add(value[:4])  # years are facts; month numbers are not
    parts.append(" ".join(sorted(years)))
    return " \n".join(p for p in parts if p)
