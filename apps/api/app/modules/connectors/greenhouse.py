"""Greenhouse Job Board API adapter."""

from html import unescape
from typing import ClassVar

from .base import BoardConfig, NormalizedJob, Provenance, SourceType
from .board import BoardConnector
from .dedup import canonicalize_url
from .normalize import (
    as_mapping,
    description_text,
    location_workplace,
    parse_location,
    seniority_hint,
    text,
    timestamp,
)


class GreenhouseConnector(BoardConnector):
    key: ClassVar[SourceType] = "greenhouse"
    host = "boards-api.greenhouse.io"

    def endpoint(self, config: BoardConfig) -> str:
        return f"https://{self.host}/v1/boards/{config.board_token}/jobs?content=true"

    def normalize(self, provenance: Provenance, config: BoardConfig) -> NormalizedJob:
        raw = provenance.raw
        job_id = raw.get("id")
        title = text(raw.get("title"))
        url = text(raw.get("absolute_url"))
        if type(job_id) is not int or job_id <= 0 or title is None or url is None:
            raise ValueError("Missing or invalid job ID, title or URL.")
        location = text(as_mapping(raw.get("location")).get("name"))
        city, country = parse_location(location)
        departments = raw.get("departments")
        department = None
        if isinstance(departments, list):
            names = [
                name
                for item in departments
                if (name := text(as_mapping(item).get("name")))
            ]
            department = "; ".join(dict.fromkeys(names)) or None
        html = raw.get("content")
        html = unescape(html) if isinstance(html, str) else None
        return NormalizedJob(
            external_id=str(job_id),
            source_type=self.key,
            board_token=config.board_token,
            title=title,
            company_name=text(raw.get("company_name")) or config.company_name,
            canonical_url=canonicalize_url(url),
            location_raw=location,
            city=city,
            country=country,
            workplace=location_workplace(location),
            department=department,
            description_html=html,
            description_text=description_text(html),
            posted_at=timestamp(raw.get("first_published")),
            updated_at=timestamp(raw.get("updated_at")),
            seniority_hint=seniority_hint(title),
            provenance=provenance,
        )
