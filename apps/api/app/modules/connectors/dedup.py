"""Pure deduplication signals. The caller decides which candidates to merge."""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from .base import NormalizedJob, SourceType

SIMILARITY_THRESHOLD = 0.92
_TRACKING_PARAMETERS = {
    "ashby_jid_source",
    "dclid",
    "fbclid",
    "gclid",
    "gh_src",
    "li_fat_id",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "ttclid",
    "wbraid",
    "gbraid",
}
type ListingKey = tuple[str, str, str]


def canonicalize_url(value: str) -> str:
    """Drop fragments and known tracking parameters while preserving job identifiers."""
    if "\\" in value or any(ord(char) < 32 for char in value):
        raise ValueError("Invalid job URL.")
    parts = urlsplit(value.strip())
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
    ):
        raise ValueError("Expected a web URL without credentials.")
    host = parts.hostname.lower()
    if any(char.isspace() or char == "%" for char in host):
        raise ValueError("Invalid job URL host.")
    authority = f"[{host}]" if ":" in host else host.encode("idna").decode("ascii")
    port = parts.port
    if port is not None and (parts.scheme, port) not in {("http", 80), ("https", 443)}:
        authority = f"{authority}:{port}"
    query = []
    for parameter in parts.query.split("&"):
        key = unquote_plus(parameter.partition("=")[0]).casefold()
        if key and not key.startswith("utm_") and key not in _TRACKING_PARAMETERS:
            query.append(parameter)
    return urlunsplit((parts.scheme, authority, parts.path or "/", "&".join(query), ""))


def _normalized(value: str | None) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[^\w+#&]+", " ", text).split())


@dataclass(frozen=True)
class DedupKeys:
    external_id: tuple[SourceType, str, str]
    canonical_url: str
    company_title_location: ListingKey | None


def dedup_keys(job: NormalizedJob) -> DedupKeys:
    company = _normalized(job.company_name)
    title = _normalized(job.title)
    location = _normalized(job.location_raw)
    if job.city and job.country:
        location = _normalized(f"{job.city} {job.country}")
    return DedupKeys(
        external_id=(job.source_type, job.board_token, job.external_id),
        canonical_url=canonicalize_url(job.canonical_url),
        company_title_location=(company, title, location)
        if company and title and location
        else None,
    )


def similarity_score(left: NormalizedJob, right: NormalizedJob) -> float:
    """Score nearby titles only when company, location and title seniority agree."""
    left_key = dedup_keys(left).company_title_location
    right_key = dedup_keys(right).company_title_location
    if not left_key or not right_key:
        return 0.0
    left_company, left_title, left_location = left_key
    right_company, right_title, right_location = right_key
    if (left_company, left_location) != (right_company, right_location):
        return 0.0
    if left.workplace != right.workplace and "unknown" not in {
        left.workplace,
        right.workplace,
    }:
        return 0.0
    left_level = left.seniority_hint.level if left.seniority_hint else None
    right_level = right.seniority_hint.level if right.seniority_hint else None
    if left_level != right_level:
        return 0.0
    first, second = sorted((left_title, right_title))
    return SequenceMatcher(None, first, second, autojunk=False).ratio()


def is_similar(
    left: NormalizedJob,
    right: NormalizedJob,
    *,
    threshold: float = SIMILARITY_THRESHOLD,
) -> bool:
    if not 0 < threshold <= 1:
        raise ValueError("Similarity threshold must be in (0, 1].")
    return similarity_score(left, right) >= threshold
