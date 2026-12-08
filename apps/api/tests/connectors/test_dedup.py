from datetime import UTC, datetime, timedelta

import pytest

from app.modules.connectors.base import NormalizedJob, Provenance
from app.modules.connectors.dedup import (
    canonicalize_url,
    dedup_keys,
    fingerprint_decision,
    is_similar,
    similarity_score,
)
from app.modules.connectors.normalize import seniority_hint


def fictional_job(title: str = "Software Engineer") -> NormalizedJob:
    return NormalizedJob(
        external_id="123",
        source_type="greenhouse",
        board_token="fictional",
        title=title,
        company_name="Fictional   Works",
        canonical_url="HTTPS://Example.invalid:443/careers?gh_jid=123&utm_source=feed#ref",
        location_raw="Dublin, Ireland (Hybrid)",
        city="Dublin",
        country="Ireland",
        workplace="hybrid",
        description_text="Build fictional software with the platform engineering team.",
        posted_at=datetime(2026, 1, 1, tzinfo=UTC),
        seniority_hint=seniority_hint(title),
        provenance=Provenance(
            endpoint="https://fictional.example/jobs",
            fetched_at=datetime.now(UTC),
            http_status=200,
            payload_hash="fictional",
            raw={},
        ),
    )


def test_canonicalize_preserves_job_specific_and_opaque_queries() -> None:
    assert (
        canonicalize_url(
            "https://EXAMPLE.invalid:443/open?gh_jid=44&gh_src=tracking&UtM_medium=test"
            "&id=10&id=20&token=a%2Bb%20c&gclid=tracking#description"
        )
        == "https://example.invalid/open?gh_jid=44&id=10&id=20&token=a%2Bb%20c"
    )


def test_keys_are_layered() -> None:
    job = fictional_job()
    keys = dedup_keys(job)
    assert keys.external_id == ("greenhouse", "fictional", "123")
    assert keys.canonical_url == "https://example.invalid/careers?gh_jid=123"
    assert keys.company_title_location == (
        "fictional works",
        "software engineer",
        "dublin ireland",
    )
    other = job.model_copy(update={"source_type": "ashby", "external_id": "different"})
    assert dedup_keys(other).external_id != keys.external_id
    assert dedup_keys(other).canonical_url == keys.canonical_url
    assert dedup_keys(other).company_title_location == keys.company_title_location


def test_canonicalize_sorts_keys_and_normalizes_host_and_trailing_slash() -> None:
    assert canonicalize_url("HTTPS://EXAMPLE.invalid/Jobs/123/?z=3&id=1&a=2") == (
        canonicalize_url("https://example.invalid/Jobs/123?a=2&id=1&z=3")
    )
    assert canonicalize_url("https://EXAMPLE.invalid?z=3&a=2") == (
        "https://example.invalid/?a=2&z=3"
    )


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("/Jobs/123/", "/Jobs/124/"),
        ("/Jobs/123/", "/jobs/123/"),
        ("/Jobs/123/", "/Jobs/123//"),
        ("/Jobs?id=1&id=2", "/Jobs?id=2&id=1"),
        ("/Jobs%2F123/", "/Jobs/123/"),
    ],
)
def test_canonicalize_keeps_distinct_job_targets(left: str, right: str) -> None:
    assert canonicalize_url(f"https://example.invalid{left}") != canonicalize_url(
        f"https://example.invalid{right}"
    )


def test_missing_location_avoids_weak_key() -> None:
    job = fictional_job().model_copy(
        update={"city": None, "country": None, "location_raw": None}
    )
    assert dedup_keys(job).company_title_location is None
    assert similarity_score(job, job) == 0


def test_similarity_is_conservative_and_threshold_is_configurable() -> None:
    job, typo = fictional_job(), fictional_job("Software Enginer")
    assert similarity_score(job, typo) == similarity_score(typo, job)
    assert is_similar(job, typo)
    assert not is_similar(job, typo, threshold=1)
    assert not is_similar(job, fictional_job("Senior Software Engineer"))
    assert not is_similar(job, job.model_copy(update={"city": "London"}))
    assert not is_similar(job, job.model_copy(update={"workplace": "onsite"}))


def test_distinct_same_board_ids_veto_all_fingerprint_and_title_matches() -> None:
    job = fictional_job()
    other = job.model_copy(update={"external_id": "124"})
    assert similarity_score(job, other) == similarity_score(other, job) == 0.0
    assert not is_similar(job, other)
    assert fingerprint_decision(job, other) == "no_match"


@pytest.mark.parametrize("source", [{"source_type": "ashby"}, {"board_token": "other"}])
def test_fingerprint_merges_with_description_and_nearby_posting_dates(
    source: dict[str, str],
) -> None:
    job = fictional_job()
    assert job.posted_at is not None
    other = job.model_copy(
        update={
            **source,
            "external_id": "124",
            "posted_at": job.posted_at + timedelta(days=7),
        }
    )
    assert (
        fingerprint_decision(job, other) == fingerprint_decision(other, job) == "merge"
    )


@pytest.mark.parametrize(
    "update",
    [
        {"description_text": None},
        {
            "description_text": "Build fictional software with the hardware operations team."
        },
        {"posted_at": None},
        {"posted_at": datetime(2026, 1, 1)},
        {"posted_at": datetime(2026, 1, 8, 0, 0, 1, tzinfo=UTC)},
        {"title": "Software Enginer"},
    ],
)
def test_fingerprint_without_merge_evidence_is_a_possible_duplicate(
    update: dict[str, object],
) -> None:
    job = fictional_job()
    other = job.model_copy(
        update={"source_type": "ashby", "external_id": "124", **update}
    )
    assert is_similar(job, other)
    assert fingerprint_decision(job, other) == "possible_duplicate"


@pytest.mark.parametrize(
    ("title", "level", "evidence"),
    [
        ("Software Engineer Intern", "intern", "Intern"),
        ("Graduate Engineer", "graduate", "Graduate"),
        ("Graduate Software Engineer", "graduate", "Graduate"),
        ("Graduate Programme", "graduate", "Graduate"),
        ("Software Engineer (New Grad)", "graduate", "New Grad"),
        ("Junior Engineer", "junior", "Junior"),
        ("Entry-Level Engineer", "entry", "Entry-Level"),
        ("Senior Engineer", "senior", "Senior"),
        ("Senior Staff Engineer", "staff", "Senior Staff"),
        ("Principal Engineer", "principal", "Principal"),
        ("Engineering Lead", "lead", "Lead"),
    ],
)
def test_title_hint_carries_verbatim_evidence(
    title: str, level: str, evidence: str
) -> None:
    hint = seniority_hint(title)
    assert hint is not None
    assert (hint.level, hint.evidence) == (level, evidence)
    assert evidence in title


@pytest.mark.parametrize(
    "title",
    [
        "International Recruiter",
        "Graduate Recruiter",
        "Graduate Talent Partner",
        "Graduate Technical Recruiter",
        "Recruitment Manager, Graduate Programmes",
        "Director of Graduate Admissions",
        "Staffing Coordinator",
        "Lead Generation Specialist",
        "Senior or Junior Engineer",
    ],
)
def test_ambiguous_titles(title: str) -> None:
    assert seniority_hint(title) is None
