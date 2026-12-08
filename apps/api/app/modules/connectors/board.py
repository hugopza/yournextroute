"""Shared snapshot ingestion for unpaginated public board APIs."""

import hashlib
import json
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from time import monotonic
from typing import ClassVar, Never

from pydantic import ValidationError

from .base import (
    BoardConfig,
    ConfigError,
    ConnectorCapabilities,
    ErrorCode,
    FetchError,
    FetchResult,
    FetchStats,
    NormalizedJob,
    Provenance,
    SourceType,
)
from .safe_fetch import SafeFetcher, SafeFetchError


def _reject_constant(_value: str) -> Never:
    raise ValueError("Non-standard JSON constant.")


class BoardConnector(ABC):
    key: ClassVar[SourceType]
    host: ClassVar[str]
    config_model: ClassVar[type[BoardConfig]] = BoardConfig
    capabilities: ClassVar[ConnectorCapabilities] = ConnectorCapabilities()

    def __init__(self, fetcher: SafeFetcher | None = None) -> None:
        self._fetcher = fetcher if fetcher is not None else SafeFetcher()

    def validate_config(self, config: BoardConfig | dict[str, object]) -> BoardConfig:
        # Validate even instances constructed or copied without Pydantic validation.
        candidate = config.model_dump() if isinstance(config, BoardConfig) else config
        return self.config_model.model_validate(candidate)

    async def fetch(
        self, config: BoardConfig | dict[str, object], cursor: str | None = None
    ) -> FetchResult:
        start = monotonic()
        result = FetchResult()
        try:
            await self._fetch(config, cursor, result)
        finally:
            result.stats.duration_ms = int((monotonic() - start) * 1000)
        return result

    async def _fetch(
        self,
        config: BoardConfig | dict[str, object],
        cursor: str | None,
        result: FetchResult,
    ) -> None:
        if cursor is not None:
            result.errors.append(
                ConfigError(
                    code=ErrorCode.INVALID_CURSOR,
                    message="This connector has no cursor.",
                )
            )
            return
        try:
            board = self.validate_config(config)
        except ValidationError:
            result.errors.append(
                ConfigError(
                    code=ErrorCode.INVALID_CONFIG,
                    message="Invalid board configuration.",
                )
            )
            return

        try:
            response = await self._fetcher.get(
                self.endpoint(board), allowed_hosts={self.host}
            )
        except SafeFetchError as exc:
            result.stats.requests = exc.requests
            result.errors.append(
                FetchError(code=exc.code, message=str(exc), http_status=exc.status)
            )
            return

        result.stats.requests = response.requests
        if response.status == 404:
            result.errors.append(
                ConfigError(
                    code=ErrorCode.UNKNOWN_BOARD,
                    message="Unknown job board.",
                    http_status=404,
                )
            )
            return
        if response.status != 200:
            result.errors.append(
                FetchError(
                    code=ErrorCode.HTTP_ERROR,
                    message="Job board returned an unexpected HTTP status.",
                    http_status=response.status,
                )
            )
            return

        try:
            payload = json.loads(response.body, parse_constant=_reject_constant)
            if not isinstance(payload, dict) or not isinstance(
                payload.get("jobs"), list
            ):
                raise ValueError("Expected a jobs array.")
        except (ValueError, RecursionError):
            result.errors.append(
                FetchError(
                    code=ErrorCode.MALFORMED_PAYLOAD,
                    message="Expected a JSON object with a jobs array.",
                    http_status=200,
                )
            )
            return

        fetched_at = datetime.now(UTC)
        seen: set[str] = set()
        stats: FetchStats = result.stats
        stats.received = len(payload["jobs"])
        for index, raw in enumerate(payload["jobs"]):
            try:
                if not isinstance(raw, dict):
                    raise ValueError("Expected a job object.")
                payload_bytes = json.dumps(
                    raw,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                    allow_nan=False,
                ).encode("ascii")
                provenance = Provenance(
                    endpoint=response.url,
                    fetched_at=fetched_at,
                    http_status=200,
                    payload_hash=hashlib.sha256(payload_bytes).hexdigest(),
                    raw=raw,
                )
                job = self.normalize(provenance, board)
                if job is not None:
                    if job.external_id in seen:
                        raise ValueError("Duplicate job ID.")
                    seen.add(job.external_id)
                    result.jobs.append(job)
            except (ValueError, RecursionError):
                result.errors.append(
                    FetchError(
                        code=ErrorCode.MALFORMED_JOB,
                        message="Job failed normalization.",
                        http_status=200,
                        item_index=index,
                    )
                )

        stats.normalized = len(result.jobs)
        stats.skipped = stats.received - stats.normalized
        result.complete = not result.errors

    @abstractmethod
    def endpoint(self, config: BoardConfig) -> str: ...

    @abstractmethod
    def normalize(
        self, provenance: Provenance, config: BoardConfig
    ) -> NormalizedJob | None: ...
