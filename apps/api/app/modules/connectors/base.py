"""Public contract for job board ingestion."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, ClassVar, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

type SourceType = Literal["greenhouse", "ashby"]
type Workplace = Literal["remote", "hybrid", "onsite", "unknown"]
type RawJob = dict[str, JsonValue]
type SeniorityLevel = Literal[
    "intern", "graduate", "junior", "entry", "senior", "staff", "principal", "lead"
]


class BoardConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    board_token: Annotated[
        str,
        StringConstraints(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$"),
    ]
    company_name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None
    ) = None


class ConnectorCapabilities(BaseModel, frozen=True):
    incremental: bool = False
    paginated: bool = False
    full_listing: bool = True
    stable_external_id: bool = True
    provides_posted_at: bool = True


class SeniorityHint(BaseModel):
    level: SeniorityLevel
    evidence: str


class Provenance(BaseModel):
    endpoint: str
    fetched_at: datetime
    http_status: int
    payload_hash: str
    raw: RawJob


class NormalizedJob(BaseModel):
    external_id: str
    source_type: SourceType
    board_token: str
    title: str
    company_name: str | None = None
    canonical_url: str
    apply_url: str | None = None
    location_raw: str | None = None
    city: str | None = None
    country: str | None = None
    workplace: Workplace = "unknown"
    employment_type: str | None = None
    department: str | None = None
    # Raw UNTRUSTED HTML. Sanitize before any HTML rendering.
    description_html: str | None = None
    description_text: str | None = None  # Render as text only.
    posted_at: datetime | None = None
    updated_at: datetime | None = None
    seniority_hint: SeniorityHint | None = None
    provenance: Provenance


class ErrorCode(StrEnum):
    INVALID_CONFIG = "invalid_config"
    UNKNOWN_BOARD = "unknown_board"
    INVALID_CURSOR = "invalid_cursor"
    UNSAFE_URL = "unsafe_url"
    RESPONSE_TOO_LARGE = "response_too_large"
    UNSUPPORTED_RESPONSE = "unsupported_response"
    HTTP_ERROR = "http_error"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    MALFORMED_PAYLOAD = "malformed_payload"
    MALFORMED_JOB = "malformed_job"


class FetchError(BaseModel):
    code: ErrorCode
    message: str
    http_status: int | None = None
    item_index: int | None = None


class ConfigError(FetchError):
    code: Literal[
        ErrorCode.INVALID_CONFIG, ErrorCode.UNKNOWN_BOARD, ErrorCode.INVALID_CURSOR
    ]


class FetchStats(BaseModel):
    received: int = 0
    normalized: int = 0
    skipped: int = 0
    requests: int = 0
    duration_ms: int = 0


class FetchResult(BaseModel):
    jobs: list[NormalizedJob] = Field(default_factory=list)
    next_cursor: str | None = None
    stats: FetchStats = Field(default_factory=FetchStats)
    errors: list[ConfigError | FetchError] = Field(default_factory=list)
    complete: bool = False


class Connector(Protocol):
    key: ClassVar[SourceType]
    capabilities: ClassVar[ConnectorCapabilities]
    config_model: ClassVar[type[BoardConfig]]

    def validate_config(
        self, config: BoardConfig | dict[str, object]
    ) -> BoardConfig: ...

    async def fetch(
        self, config: BoardConfig | dict[str, object], cursor: str | None = None
    ) -> FetchResult: ...
