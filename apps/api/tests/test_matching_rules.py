"""Pure matching-rule tests. All people and companies are fictional."""

from datetime import date

import pytest

from app.modules.matching.aliases import canonical_skill, find_skills
from app.modules.matching.extract import (
    detect_seniority,
    extract_job_skills,
    extract_required_years,
)
from app.modules.matching.rules import (
    RULES_VERSION,
    ExperienceInput,
    JobInput,
    ProfileInput,
    candidate_years,
    compute_match,
)
from app.modules.matching.schemas import Match

TODAY = date(2026, 12, 8)


def lambda_role(m: Match) -> int | None:
    return next(d.score for d in m.dimensions if d.key == "role")


def lambda_company(m: Match) -> int | None:
    return next(d.score for d in m.dimensions if d.key == "company_type")


def profile(**kw: object) -> ProfileInput:
    base: dict[str, object] = {
        "skills": ("Python", "Postgres", "React.js"),
        "experience": (
            ExperienceInput(
                title="Software Engineer",
                start_date="2025-12",
                current=True,
                skills=("Docker",),
            ),
        ),
        "target_roles": ("Backend Developer",),
        "seniority": ("junior", "mid"),
        "locations": ("Dublin",),
        "open_to_relocation": False,
        "work_modes": ("remote", "hybrid"),
        "company_types": ("startup",),
    }
    base.update(kw)
    return ProfileInput(**base)  # type: ignore[arg-type]


def job(title: str = "Backend Engineer", **kw: object) -> JobInput:
    return JobInput(title=title, **kw)  # type: ignore[arg-type]


# --- seniority ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Senior Backend Engineer", "senior"),
        ("Sr. Software Engineer", "senior"),
        ("Staff Platform Engineer", "staff"),
        ("Principal Engineer", "principal"),
        ("Engineering Manager", "manager"),
        ("Head of Data", "director"),
        ("Solutions Architect", "architect"),
        ("Junior Python Developer", "junior"),
        ("Graduate Software Engineer", "junior"),
        ("Software Engineer Intern", "intern"),
        ("Software Engineer I", "junior"),
        ("Software Engineer II", "mid"),
        ("Software Engineer III", "senior"),
        ("Associate Director, Engineering", "director"),
    ],
)
def test_seniority_from_title(title: str, level: str) -> None:
    signal = detect_seniority(title)
    assert signal is not None
    assert signal.level == level
    assert signal.quote == title


def test_no_seniority_signal_and_description_fallback() -> None:
    assert detect_seniority("Backend Engineer") is None
    signal = detect_seniority("Backend Engineer", "This is an entry-level position.")
    assert signal is not None and signal.level == "junior"
    assert signal.source == "description"
    # The title is decisive: description never overrides it.
    senior = detect_seniority("Senior Engineer", "entry-level friendly team")
    assert senior is not None and senior.level == "senior"


# --- years -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("5+ years of experience with Python", 5),
        ("You have 3-5 years experience building APIs", 3),
        ("at least four years of professional experience", 4),
        ("Minimum of 7 years' experience in software engineering", 7),
        ("two to three years of experience", 2),
        ("8 yrs experience", 8),
    ],
)
def test_required_years(text: str, years: int) -> None:
    req = extract_required_years(text)
    assert req is not None
    assert req.years == years
    assert req.quote  # evidence is quoted


def test_years_ignores_non_requirements() -> None:
    assert extract_required_years("We were founded 12 years ago.") is None
    assert extract_required_years("Nice to have: 10 years of experience") is None
    assert extract_required_years("No requirement here") is None
    assert extract_required_years("30 years of experience") is None


def test_years_takes_the_largest_requirement() -> None:
    req = extract_required_years(
        "3 years of experience with Django. 6+ years of professional experience."
    )
    assert req is not None and req.years == 6


# --- candidate years ---------------------------------------------------------


def test_candidate_years_only_relevant_roles_and_no_double_counting() -> None:
    exp = (
        ExperienceInput(
            title="Software Developer", start_date="2022-01", end_date="2023-12"
        ),
        ExperienceInput(
            title="Backend Engineer", start_date="2023-06", end_date="2024-05"
        ),
        ExperienceInput(title="Barista", start_date="2015", end_date="2021"),
        ExperienceInput(title="Cashier", start_date="2020", skills=("Python",)),
    )
    # 2022-01..2024-05 = 29 months, plus Python-tagged role 2020-01..today ignored? No:
    # skills make it relevant, so the Cashier role (2020-01..) counts and absorbs overlap.
    years = candidate_years(exp, TODAY)
    assert years == round((2026 * 12 + 11 - (2020 * 12) + 1) / 12, 1)
    only_relevant = candidate_years(exp[:3], TODAY)
    assert only_relevant == round(29 / 12, 1)


def test_candidate_years_missing_dates_is_unknown_not_zero() -> None:
    assert candidate_years((), TODAY) is None
    assert candidate_years((ExperienceInput(title="Developer"),), TODAY) is None
    non_tech = (ExperienceInput(title="Waiter", start_date="2020", end_date="2021"),)
    assert candidate_years(non_tech, TODAY) == 0.0


# --- aliases -----------------------------------------------------------------


def test_aliases() -> None:
    assert canonical_skill("JS") == "JavaScript"
    assert canonical_skill("react.js") == "React"
    assert canonical_skill("Postgres") == "PostgreSQL"
    assert canonical_skill("k8s") == "Kubernetes"
    assert canonical_skill("Node") == "Node.js"
    assert canonical_skill("csharp") == "C#"
    found = [s for s, _, _ in find_skills("we use k8s, postgres and c++.")]
    assert found == ["Kubernetes", "PostgreSQL", "C++"]
    # Whole tokens only: no "java" inside "javascript", no bare "go"/"c"/"r".
    assert [s for s, _, _ in find_skills("javascript go to market c r")] == [
        "JavaScript"
    ]


def test_required_vs_nice_skills() -> None:
    skills = extract_job_skills(
        "Backend Engineer",
        "Requirements\nPython and PostgreSQL\n\nNice to have\nKubernetes, Terraform\n",
    )
    assert set(skills.required) == {"Python", "PostgreSQL"}
    assert set(skills.nice) == {"Kubernetes", "Terraform"}


# --- scoring -----------------------------------------------------------------


def test_aligned_job_is_strong() -> None:
    match = compute_match(
        job(
            "Junior Backend Developer",
            description="Join our small team building APIs. " * 6
            + "Requirements\nPython, PostgreSQL, Docker. 1+ years of experience.",
            location_raw="Dublin, Ireland",
            workplace="hybrid",
            company_is_startup=True,
        ),
        profile(),
        TODAY,
    )
    assert match.score is not None and match.score >= 75
    assert match.label == "strong"
    assert match.confidence == "high"
    assert not match.hard_flags
    assert match.rules_version == RULES_VERSION
    assert any("Python" in s for s in match.strengths)


def test_staff_title_is_heavily_penalised_and_flagged() -> None:
    match = compute_match(
        job(
            "Staff Backend Engineer",
            description="Python, PostgreSQL. 8+ years of experience.",
            location_raw="Dublin, Ireland",
            workplace="hybrid",
        ),
        profile(),
        TODAY,
    )
    assert match.blocks_recommended
    assert match.score is not None and match.score <= 40
    assert match.label in ("stretch", "low")
    messages = [f.message for f in match.hard_flags]
    assert "Staff-level title" in messages
    assert any(m.startswith("Requires 8+ years (you have ~1") for m in messages)
    assert all(f.quote for f in match.hard_flags)


def test_years_gap_with_headroom_is_not_a_hard_flag() -> None:
    p = profile(
        experience=(
            ExperienceInput(
                title="Software Engineer", start_date="2023-12", current=True
            ),
        )
    )
    match = compute_match(
        job("Backend Engineer", description="Python. 4+ years of experience."), p, TODAY
    )
    assert not match.hard_flags  # ~3 of 4 years: within reach
    assert any("within reach" in g for g in match.gaps)
    assert match.score is not None and match.score >= 55


def test_missing_data_is_not_penalised_and_confidence_falls() -> None:
    sparse = profile(
        skills=(),
        experience=(),
        locations=(),
        work_modes=(),
        company_types=(),
        seniority=("junior",),
    )
    match = compute_match(job("Junior Backend Developer"), sparse, TODAY)
    known = [d for d in match.dimensions if d.score is not None]
    assert {d.key for d in known} == {"experience", "role"}
    assert match.score == 100  # renormalised over the known dimensions only
    assert match.coverage == 0.5
    assert match.confidence == "medium"
    thin = profile(
        skills=(), experience=(), locations=(), work_modes=(), company_types=(),
        target_roles=(), seniority=("junior",),
    )  # fmt: skip
    only_exp = compute_match(job("Junior Backend Developer"), thin, TODAY)
    assert only_exp.coverage == 0.3
    assert only_exp.confidence == "low"


def test_empty_profile_has_no_score() -> None:
    match = compute_match(job("Staff Engineer"), ProfileInput(), TODAY)
    assert match.score is None
    assert match.label == "unknown"
    assert match.profile_empty
    assert not match.blocks_recommended


def test_renormalisation_matches_formula() -> None:
    # Only experience (30) and role (20) known: score = (30*s_e + 20*s_r) / 50.
    p = ProfileInput(target_roles=("Backend Developer",), seniority=("mid",))
    match = compute_match(job("Senior Backend Engineer"), p, TODAY)
    # experience 0.3 (one step above mid, flagged), role 1.0 -> 100*(9+20)/50 = 58 -> cap 40
    assert match.score == 40
    dims = {d.key: d.score for d in match.dimensions}
    assert dims["experience"] == 30 and dims["role"] == 100


def test_role_relevance() -> None:
    p = profile(skills=(), experience=(), locations=(), work_modes=(), company_types=())
    exact = compute_match(job("Backend Engineer"), p, TODAY)
    unrelated = compute_match(job("Account Executive"), p, TODAY)
    other_eng = compute_match(job("Mobile Software Engineer"), p, TODAY)
    role = lambda_role
    assert role(exact) == 100
    assert role(other_eng) == 35  # software-ish, other specialism
    assert role(unrelated) == 0
    assert any("Not an engineering role" in g for g in unrelated.gaps)


def test_location_rules() -> None:
    p = profile(
        skills=(), experience=(), target_roles=(), company_types=(), seniority=()
    )

    def loc(**kw: object) -> int | None:
        m = compute_match(job("Engineer", **kw), p, TODAY)
        return next(d.score for d in m.dimensions if d.key == "location")

    assert loc(location_raw="Dublin, Ireland", workplace="hybrid") == 100
    assert (
        loc(location_raw="Dublin, Ireland", workplace="onsite") == 50
    )  # prefers remote/hybrid
    assert loc(location_raw="Remote - Europe", workplace="remote") == 100
    assert loc(location_raw="Remote, EMEA", workplace="remote") == 100
    assert loc(location_raw="Remote - United States", workplace="remote") == 20
    assert (
        loc(location_raw="Berlin, Germany", workplace="hybrid") == 10
    )  # no relocation
    assert loc() is None  # nothing known about the job: unknown, not penalised
    relocating = profile(open_to_relocation=True, seniority=())
    m = compute_match(
        job("Engineer", location_raw="Berlin, Germany", workplace="hybrid"),
        relocating,
        TODAY,
    )
    assert next(d.score for d in m.dimensions if d.key == "location") == 60


def test_unknown_work_modes_do_not_penalise_remote() -> None:
    p = profile(work_modes=())
    m = compute_match(
        job("Engineer", location_raw="Remote", workplace="remote"), p, TODAY
    )
    assert next(d.score for d in m.dimensions if d.key == "location") == 100


def test_company_type_startup() -> None:
    p = profile()
    flagged = compute_match(job("Engineer", company_is_startup=True), p, TODAY)
    textual = compute_match(
        job("Engineer", description="We are an early-stage startup building tools."),
        p,
        TODAY,
    )
    unknown = compute_match(job("Engineer"), p, TODAY)
    ct = lambda_company
    assert ct(flagged) == 100
    assert ct(textual) == 100
    assert any(e.dimension == "company_type" for e in textual.evidence)
    assert ct(unknown) is None


def test_skills_alias_and_related_credit() -> None:
    p = ProfileInput(skills=("Postgres", "Flask"))
    m = compute_match(
        job("Engineer", description="Requirements\nPostgreSQL and FastAPI\nKubernetes"),
        p,
        TODAY,
    )
    skills = next(d for d in m.dimensions if d.key == "skills")
    # PostgreSQL 1.0, FastAPI related 0.5, Kubernetes 0.0 (all required): 3 of 6 weight
    assert skills.score == 50
    assert any("Kubernetes" in g for g in m.gaps)


def test_non_engineering_title_is_capped_below_recommended() -> None:
    match = compute_match(
        job(
            "Business Development Representative",
            description="3 years of experience in sales.",
            location_raw="Dublin, Ireland",
            workplace="hybrid",
            company_is_startup=True,
        ),
        profile(),
        TODAY,
    )
    assert match.score is not None and match.score <= 45
    assert match.label in ("stretch", "low")


def test_clear_years_shortfall_is_flagged_and_capped_but_not_a_seniority_block() -> (
    None
):
    match = compute_match(
        job(
            "Backend Software Engineer",
            description="Python. 5+ years of experience.",
            location_raw="Dublin, Ireland",
            workplace="hybrid",
            company_is_startup=True,
        ),
        profile(),
        TODAY,
    )
    assert [f.code for f in match.hard_flags] == ["years"]
    assert not match.blocks_recommended
    assert match.score is not None and match.score <= 50


@pytest.mark.parametrize(
    "title",
    [
        "Junior Mechanical CAD Engineer / Designer",
        "Spin Qubit Calibration Engineer",
        "Electrical Engineer",
        "RF Hardware Engineer",
        "Field Applications Engineer",
        "Process Engineer",
        "Sales Engineer",
        "GRC Analyst",
        "Security Compliance Engineer",
    ],
)
def test_off_domain_titles_are_capped_for_a_software_profile(title: str) -> None:
    match = compute_match(
        job(
            title,
            location_raw="Dublin, Ireland",
            workplace="hybrid",
            company_is_startup=True,
        ),
        profile(seniority=("junior", "mid")),
        TODAY,
    )
    assert match.score is not None and match.score <= 45
    assert any("outside your software profile" in g for g in match.gaps)
    assert match.rules_version == RULES_VERSION


def test_off_domain_is_allowed_when_the_profile_targets_it() -> None:
    hardware = profile(target_roles=("Hardware Engineer",), skills=("Python",))
    match = compute_match(job("Hardware Engineer"), hardware, TODAY)
    assert not any("outside your software profile" in g for g in match.gaps)
    assert match.score is not None and match.score > 45


def test_software_titles_mentioning_hardware_are_not_off_domain() -> None:
    match = compute_match(
        job("Software Engineer, Hardware Integration"), profile(), TODAY
    )
    assert not any("outside your software profile" in g for g in match.gaps)
