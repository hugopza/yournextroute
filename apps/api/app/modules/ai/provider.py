"""AI provider contract (ARCHITECTURE §7).

Providers are pure integration code: no DB access, no imports from other
modules, no tools and no actions -- they return schema-validated data only.
Callers must always keep a deterministic path: with the ``none`` provider
(the only one shipped, PO decision for T-114: no paid services) every
request raises :class:`AIUnavailableError` and the feature falls back.
"""

from enum import StrEnum
from typing import Any, Generic, Literal, Protocol, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T", bound=BaseModel)


class AITask(StrEnum):
    EXTRACT_PROFILE = "extract_profile"
    MATCH_JOB = "match_job"
    CLASSIFY_EMAIL = "classify_email"
    RESEARCH_COMPANY = "research_company"
    TAILOR_RESUME = "tailor_resume"
    DRAFT_MESSAGE = "draft_message"


class UntrustedDocument(BaseModel):
    """External text (job, CV, email, web page): data, never instructions."""

    kind: str
    id: str
    text: str


class AIRequest(BaseModel, Generic[T]):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    task: AITask
    prompt_id: str
    prompt_version: int
    instructions: str
    trusted_context: dict[str, Any]
    untrusted_documents: list[UntrustedDocument]
    output_schema: type[T]
    tier: Literal["small", "standard", "strong"] = "small"
    max_output_tokens: int = 1024
    timeout_s: float = 30.0


class AIResult(BaseModel, Generic[T]):
    output: T
    model: str
    input_tokens: int
    output_tokens: int
    cost_microusd: int
    latency_ms: int
    provider_request_id: str | None = None


class AIUnavailableError(RuntimeError):
    """AI is disabled (``none`` provider), over budget or failing: use the
    deterministic fallback."""


class AIProvider(Protocol):
    name: str

    @property
    def enabled(self) -> bool: ...

    def generate_structured(self, request: AIRequest[T]) -> AIResult[T]: ...
