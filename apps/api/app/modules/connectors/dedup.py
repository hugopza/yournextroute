"""Pure deduplication signals. The caller decides which candidates to merge."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from difflib import SequenceMatcher
from typing import Literal
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from .base import NormalizedJob, SourceType

SIMILARITY_THRESHOLD = 0.92
DESCRIPTION_SIMILARITY_THRESHOLD = 0.90
POSTING_DATE_WINDOW = timedelta(days=7)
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
type DedupDecision = Literal["no_match", "possible_duplicate", "merge"]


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
    query: list[tuple[str, str]] = []
    for parameter in parts.query.split("&"):
        key = unquote_plus(parameter.partition("=")[0])
        tracking_key = key.casefold()
        if (
            key
            and not tracking_key.startswith("utm_")
            and tracking_key not in _TRACKING_PARAMETERS
        ):
            query.append((key, parameter))
    # Keep the relative order of repeated keys because a board may use the first value.
    query.sort(key=lambda entry: entry[0])
    path = parts.path or "/"
    if path != "/" and not path.endswith("//"):
        path = path.removesuffix("/")
    return urlunsplit(
        (parts.scheme, authority, path, "&".join(value for _, value in query), "")
    )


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


def _listing_key(job: NormalizedJob) -> ListingKey | None:
    company = _normalized(job.company_name)
    title = _normalized(job.title)
    location = _normalized(job.location_raw)
    if job.city and job.country:
        location = _normalized(f"{job.city} {job.country}")
    return (company, title, location) if company and title and location else None


def dedup_keys(job: NormalizedJob) -> DedupKeys:
    return DedupKeys(
        external_id=(job.source_type, job.board_token, job.external_id),
        canonical_url=canonicalize_url(job.canonical_url),
        company_title_location=_listing_key(job),
    )


def similarity_score(left: NormalizedJob, right: NormalizedJob) -> float:
    """Score titles for duplicate review, with a veto for distinct same-board IDs."""
    if (left.source_type, left.board_token) == (
        right.source_type,
        right.board_token,
    ) and left.external_id != right.external_id:
        return 0.0
    left_key, right_key = _listing_key(left), _listing_key(right)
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
    """Return whether the title score is high enough to consider duplicate review."""
    if not 0 < threshold <= 1:
        raise ValueError("Similarity threshold must be in (0, 1].")
    return similarity_score(left, right) >= threshold


def _description_similarity(left: str | None, right: str | None) -> float:
    def phrases(description: str | None) -> set[tuple[str, str, str]]:
        words = _normalized(description).split()
        return set(zip(words, words[1:], words[2:], strict=False))

    left_phrases, right_phrases = phrases(left), phrases(right)
    if not left_phrases or not right_phrases:
        return 0.0
    return len(left_phrases & right_phrases) / len(left_phrases | right_phrases)


def fingerprint_decision(left: NormalizedJob, right: NormalizedJob) -> DedupDecision:
    """Decide the fingerprint and title layers after source identity and URL checks."""
    if not is_similar(left, right):
        return "no_match"
    left_date, right_date = left.posted_at, right.posted_at
    if (
        _listing_key(left) == _listing_key(right)
        and left_date is not None
        and right_date is not None
        and left_date.utcoffset() is not None
        and right_date.utcoffset() is not None
        and abs(left_date - right_date) <= POSTING_DATE_WINDOW
        and _description_similarity(left.description_text, right.description_text)
        > DESCRIPTION_SIMILARITY_THRESHOLD
    ):
        return "merge"
    return "possible_duplicate"
