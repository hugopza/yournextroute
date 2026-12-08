"""Ashby public job posting API adapter."""

from typing import ClassVar

from .base import BoardConfig, NormalizedJob, Provenance, SourceType
from .board import BoardConnector
from .dedup import canonicalize_url
from .normalize import (
    as_mapping,
    description_text,
    explicit_workplace,
    normalize_country,
    parse_location,
    plain_description_text,
    seniority_hint,
    text,
    timestamp,
)


class AshbyConnector(BoardConnector):
    key: ClassVar[SourceType] = "ashby"
    host = "api.ashbyhq.com"

    def endpoint(self, config: BoardConfig) -> str:
        return f"https://{self.host}/posting-api/job-board/{config.board_token}?includeCompensation=true"

    def normalize(
        self, provenance: Provenance, config: BoardConfig
    ) -> NormalizedJob | None:
        raw = provenance.raw
        if raw.get("isListed") is False:
            return None
        job_id = text(raw.get("id"))
        title = text(raw.get("title"))
        url = text(raw.get("jobUrl"))
        if job_id is None or title is None or url is None:
            raise ValueError("Missing or invalid job ID, title or URL.")
        location = text(raw.get("location"))
        postal = as_mapping(as_mapping(raw.get("address")).get("postalAddress"))
        parsed_city, parsed_country = parse_location(location)
        workplace = explicit_workplace(raw.get("workplaceType"))
        if workplace == "unknown" and raw.get("isRemote") is True:
            workplace = "remote"
        html = raw.get("descriptionHtml")
        html = html if isinstance(html, str) else None
        apply_url = text(raw.get("applyUrl"))
        return NormalizedJob(
            external_id=job_id,
            source_type=self.key,
            board_token=config.board_token,
            title=title,
            company_name=text(raw.get("companyName")) or config.company_name,
            canonical_url=canonicalize_url(url),
            apply_url=canonicalize_url(apply_url) if apply_url else None,
            location_raw=location,
            city=text(postal.get("addressLocality")) or parsed_city,
            country=normalize_country(postal.get("addressCountry")) or parsed_country,
            workplace=workplace,
            employment_type=text(raw.get("employmentType")),
            department=text(raw.get("department")),
            description_html=html,
            description_text=plain_description_text(raw.get("descriptionPlain"))
            or description_text(html),
            posted_at=timestamp(raw.get("publishedAt")),
            updated_at=timestamp(raw.get("updatedAt")),
            seniority_hint=seniority_hint(title),
            provenance=provenance,
        )
