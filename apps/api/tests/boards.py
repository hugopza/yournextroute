"""Fictional job boards served through httpx.MockTransport (no network).

All companies, jobs and URLs here are invented for tests (``.test`` style
tokens, ``example`` names). Payload shapes follow the public Greenhouse and
Ashby board APIs as consumed by ``app.modules.connectors``.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.modules.connectors import AshbyConnector, GreenhouseConnector
from app.modules.connectors.base import Connector
from app.modules.connectors.safe_fetch import SafeFetcher

GREENHOUSE_HOST = "boards-api.greenhouse.io"
ASHBY_HOST = "api.ashbyhq.com"


def gh_job(
    job_id: int,
    title: str,
    *,
    location: str = "Dublin, Ireland",
    company: str = "Examplecorp",
    token: str = "examplecorp",
    content: str | None = None,
    published: str = "2026-11-20T09:00:00+00:00",
) -> dict[str, Any]:
    return {
        "id": job_id,
        "title": title,
        "absolute_url": f"https://job-boards.greenhouse.io/{token}/jobs/{job_id}",
        "location": {"name": location},
        "company_name": company,
        "first_published": published,
        "updated_at": published,
        "departments": [{"id": 1, "name": "Engineering"}],
        "content": content
        if content is not None
        else f"<p>Fictional role: {title}.</p>",
    }


def ashby_job(
    job_id: str,
    title: str,
    *,
    token: str = "fictionalabs",
    location: str = "Cork, Ireland",
    workplace: str = "Hybrid",
    url: str | None = None,
) -> dict[str, Any]:
    return {
        "id": job_id,
        "title": title,
        "department": "Engineering",
        "employmentType": "FullTime",
        "location": location,
        "publishedAt": "2026-11-25T10:00:00+00:00",
        "isListed": True,
        "isRemote": False,
        "workplaceType": workplace,
        "jobUrl": url or f"https://jobs.ashbyhq.com/{token}/{job_id}",
        "applyUrl": (url or f"https://jobs.ashbyhq.com/{token}/{job_id}")
        + "/application",
        "descriptionHtml": f"<p>Fictional Ashby role: {title}.</p>",
        "descriptionPlain": f"Fictional Ashby role: {title}.",
    }


@dataclass
class FakeBoards:
    """Mutable board contents keyed by (host, token). A board may instead hold
    an HTTP status (e.g. 503) to simulate a failing fetch."""

    boards: dict[tuple[str, str], list[dict[str, Any]] | int] = field(
        default_factory=dict
    )
    requests: int = 0

    def set_greenhouse(self, token: str, jobs: list[dict[str, Any]] | int) -> None:
        self.boards[(GREENHOUSE_HOST, token)] = jobs

    def set_ashby(self, token: str, jobs: list[dict[str, Any]] | int) -> None:
        self.boards[(ASHBY_HOST, token)] = jobs

    def _respond(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        host = request.headers["host"]
        path = request.url.path
        token = (
            path.split("/boards/")[1].split("/")[0]
            if host == GREENHOUSE_HOST
            else path.rsplit("/", 1)[-1]
        )
        board = self.boards.get((host, token))
        if board is None:
            return httpx.Response(404, json={"error": "not found"})
        if isinstance(board, int):
            return httpx.Response(board, json={"error": "unavailable"})
        return httpx.Response(
            200,
            json={"jobs": board},
            headers={"content-type": "application/json"},
        )

    def fetcher(self) -> SafeFetcher:
        async def resolve(_host: str) -> list[str]:
            return ["93.184.216.34"]

        return SafeFetcher(
            resolver=resolve,
            transport=httpx.MockTransport(self._respond),
            max_retries=0,
        )

    def connector_factory(self) -> Callable[[str], Connector | None]:
        def factory(source_type: str) -> Connector | None:
            if source_type == "greenhouse":
                return GreenhouseConnector(self.fetcher())
            if source_type == "ashby":
                return AshbyConnector(self.fetcher())
            return None

        return factory


def random_token(prefix: str = "board") -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"
