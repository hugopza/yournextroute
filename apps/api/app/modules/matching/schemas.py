from typing import Literal

from pydantic import BaseModel, Field

MatchLabel = Literal["strong", "good", "stretch", "low", "unknown"]
Confidence = Literal["low", "medium", "high"]
DimensionKey = Literal["experience", "skills", "role", "company_type", "location"]


class MatchEvidence(BaseModel):
    dimension: DimensionKey
    quote: str = Field(description="Text quoted from the job posting.")
    note: str | None = None


class MatchFlag(BaseModel):
    code: Literal["seniority", "years"]
    message: str
    quote: str | None = None


class MatchDimension(BaseModel):
    key: DimensionKey
    weight: int
    score: int | None = Field(
        description="0-100, or null when it could not be assessed."
    )
    note: str | None = None


class Match(BaseModel):
    """Compatibility between one job and the requesting user's profile.

    A compatibility score, not a probability of being hired.
    """

    score: int | None = Field(
        description="0-100; null when the profile has no data to compare."
    )
    label: MatchLabel
    strengths: list[str]
    gaps: list[str]
    hard_flags: list[MatchFlag]
    evidence: list[MatchEvidence]
    dimensions: list[MatchDimension]
    confidence: Confidence
    coverage: float = Field(description="Share of the weights that could be assessed.")
    blocks_recommended: bool = Field(
        description="True when a seniority flag keeps the job out of Recommended."
    )
    profile_empty: bool
    rules_version: str
