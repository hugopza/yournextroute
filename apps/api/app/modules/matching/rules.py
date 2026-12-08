"""Rules layer: pure functions scoring one job against one profile.

No I/O, no AI, no clock (``today`` is passed in). Bump ``RULES_VERSION`` on any
change that can alter a score; it is part of the cache key.

Score = 100 * sum(w_d * s_d over known dimensions) / sum(w_d over known),
so missing data is never penalised; confidence falls with coverage.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.modules.matching.aliases import (
    are_related,
    canonicalize,
    find_skills,
    fold,
)
from app.modules.matching.extract import (
    LEVEL_RANK,
    SenioritySignal,
    YearsRequirement,
    detect_seniority,
    extract_job_skills,
    extract_required_years,
)
from app.modules.matching.schemas import (
    DimensionKey,
    Match,
    MatchDimension,
    MatchEvidence,
    MatchFlag,
    MatchLabel,
)

RULES_VERSION = "2026-12-09.1"
DEFAULT_MIN_SCORE = 55
SENIORITY_CAP = 40
YEARS_CAP = 50  # clear years shortfall (< half of the requirement)

WEIGHTS: dict[DimensionKey, int] = {
    "experience": 30,
    "skills": 25,
    "role": 20,
    "company_type": 15,
    "location": 10,
}

PREF_RANK = {
    "intern": 0,
    "junior": 1,
    "mid": 2,
    "senior": 3,
    "lead": 4,
    "staff": 4,
    "manager": 4,
    "principal": 5,
    "director": 5,
    "executive": 6,
}


# --- inputs ------------------------------------------------------------------


@dataclass(frozen=True)
class JobInput:
    title: str
    description: str = ""
    location_raw: str | None = None
    city: str | None = None
    country: str | None = None
    workplace: str = "unknown"
    department: str | None = None
    company_is_startup: bool = False


@dataclass(frozen=True)
class ExperienceInput:
    title: str
    start_date: str | None = None
    end_date: str | None = None
    current: bool = False
    skills: tuple[str, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class ProfileInput:
    skills: tuple[str, ...] = ()
    experience: tuple[ExperienceInput, ...] = ()
    project_skills: tuple[str, ...] = ()
    target_roles: tuple[str, ...] = ()
    seniority: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    open_to_relocation: bool | None = None
    work_modes: tuple[str, ...] = ()
    company_types: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (
            self.skills
            or self.experience
            or self.project_skills
            or self.target_roles
            or self.seniority
            or self.locations
            or self.work_modes
            or self.company_types
        )

    @classmethod
    def from_dicts(
        cls, facts: dict[str, Any], preferences: dict[str, Any]
    ) -> "ProfileInput":
        """Build from the stored profile JSON; tolerant of missing keys."""
        experience = tuple(
            ExperienceInput(
                title=str(e.get("title") or ""),
                start_date=e.get("start_date"),
                end_date=e.get("end_date"),
                current=bool(e.get("current")),
                skills=tuple(str(s) for s in e.get("skills") or ()),
                description=" ".join(
                    [str(e.get("description") or "")]
                    + [str(h) for h in e.get("highlights") or ()]
                ),
            )
            for e in facts.get("experience") or ()
        )
        return cls(
            skills=tuple(
                str(s.get("name")) for s in facts.get("skills") or () if s.get("name")
            ),
            experience=experience,
            project_skills=tuple(
                str(s)
                for p in facts.get("projects") or ()
                for s in p.get("skills") or ()
            ),
            target_roles=tuple(str(r) for r in preferences.get("target_roles") or ()),
            seniority=tuple(str(r) for r in preferences.get("seniority") or ()),
            locations=tuple(str(r) for r in preferences.get("locations") or ()),
            open_to_relocation=preferences.get("open_to_relocation"),
            work_modes=tuple(str(r) for r in preferences.get("work_modes") or ()),
            company_types=tuple(str(r) for r in preferences.get("company_types") or ()),
        )


# --- candidate years ---------------------------------------------------------

_TECH_TITLE = re.compile(
    r"\b(engineer|engineering|developer|programmer|software|devops|sre|sysadmin|"
    r"data (scientist|engineer|analyst)|backend|back-end|frontend|front-end|"
    r"full[- ]?stack|qa|tester|architect|web|mobile|cloud|platform|machine learning|"
    r"analyst programmer|it support|technician|security)\b"
)
_DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$")


def _parse_month(value: str, *, end: bool) -> int | None:
    """Partial date -> absolute month index (year*12 + month0)."""
    m = _DATE.match(value)
    if m is None:
        return None
    year = int(m.group(1))
    month = int(m.group(2)) if m.group(2) else (12 if end else 1)
    return year * 12 + month - 1


def is_tech_experience(exp: ExperienceInput) -> bool:
    if _TECH_TITLE.search(fold(exp.title)):
        return True
    return any(find_skills(fold(" ".join(exp.skills))))


def candidate_years(
    experience: tuple[ExperienceInput, ...], today: date
) -> float | None:
    """Years of relevant tech experience from dated roles (overlaps counted
    once). ``None`` when no role has a usable start date; never invented."""
    now = today.year * 12 + today.month - 1
    spans: list[tuple[int, int]] = []
    dated = False
    for exp in experience:
        if not exp.start_date:
            continue
        start = _parse_month(exp.start_date, end=False)
        if start is None:
            continue
        dated = True
        if not is_tech_experience(exp):
            continue
        if exp.current or not exp.end_date:
            end = now
        else:
            end = _parse_month(exp.end_date, end=True) or now
        end = min(end, now)
        if end >= start:
            spans.append((start, end + 1))  # inclusive months
    if not dated:
        return None
    spans.sort()
    total = 0
    cur_start, cur_end = None, None
    for s, e in spans:
        if cur_end is None or s > cur_end:
            if cur_start is not None and cur_end is not None:
                total += cur_end - cur_start
            cur_start, cur_end = s, e
        else:
            cur_end = max(cur_end, e)
    if cur_start is not None and cur_end is not None:
        total += cur_end - cur_start
    return round(total / 12, 1)


# --- dimensions --------------------------------------------------------------


@dataclass
class _Dim:
    score: float | None = None  # 0..1
    note: str | None = None
    strengths: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    evidence: list[MatchEvidence] = field(default_factory=list)
    flags: list[MatchFlag] = field(default_factory=list)


def _fmt_years(value: float) -> str:
    return f"~{value:g}"


def _ceiling_rank(profile: ProfileInput, years: float | None) -> tuple[int | None, str]:
    explicit = [PREF_RANK[s] for s in profile.seniority if s in PREF_RANK]
    if explicit:
        return max(explicit), "your target seniority"
    if years is None:
        return None, ""
    if years < 3:
        return 2, f"your ~{years:g} years of experience"
    if years < 7:
        return 3, f"your ~{years:g} years of experience"
    return 5, f"your ~{years:g} years of experience"


def _years_score(required: int, have: float) -> float:
    s = min(have / required, 1.0)
    if have >= 0.6 * required:  # headroom rule: close enough is not a miss
        s = max(s, 0.5)
    return max(s, 0.25)


def _experience(job: JobInput, profile: ProfileInput, years: float | None) -> _Dim:
    dim = _Dim()
    signal: SenioritySignal | None = detect_seniority(job.title, job.description)
    req: YearsRequirement | None = extract_required_years(
        f"{job.title}\n{job.description}"
    )
    parts: list[tuple[float, float]] = []  # (score, weight)

    ceiling, basis = _ceiling_rank(profile, years)
    floor = None
    explicit = [PREF_RANK[s] for s in profile.seniority if s in PREF_RANK]
    if explicit:
        floor = min(explicit)

    if signal is not None and ceiling is not None:
        rank = signal.rank
        label = signal.level.title()
        if rank > ceiling:
            gap = rank - ceiling
            if rank >= 3:
                s = 0.1 if gap >= 2 else 0.3
                msg = f"{label}-level title"
                dim.flags.append(
                    MatchFlag(code="seniority", message=msg, quote=signal.quote)
                )
                dim.gaps.append(f"{msg} is above {basis}.")
            else:
                s = 0.6
                dim.gaps.append(f"{label}-level role is a step above {basis}.")
        elif floor is not None and rank < floor:
            s = 0.75
            dim.gaps.append(f"{label}-level role is below your target seniority.")
        else:
            s = 1.0
            dim.strengths.append(f"{label}-level role fits {basis}.")
        parts.append((s, 0.6))
        dim.evidence.append(
            MatchEvidence(
                dimension="experience",
                quote=signal.quote,
                note=f"Seniority signal in {signal.source}: {signal.level}",
            )
        )

    if req is not None:
        dim.evidence.append(
            MatchEvidence(
                dimension="experience",
                quote=req.quote,
                note=f"Requires {req.years}{'' if req.is_range else '+'} years",
            )
        )
        if years is None:
            dim.gaps.append(
                f"Asks for {req.years}+ years; add dated roles to your profile to compare."
            )
        else:
            s = _years_score(req.years, years)
            parts.append((s, 0.4))
            if years < 0.5 * req.years:
                dim.flags.append(
                    MatchFlag(
                        code="years",
                        message=f"Requires {req.years}+ years (you have {_fmt_years(years)})",
                        quote=req.quote,
                    )
                )
                dim.gaps.append(
                    f"Requires {req.years}+ years; you have {_fmt_years(years)}."
                )
            elif years < req.years:
                dim.gaps.append(
                    f"Asks for {req.years}+ years; you have {_fmt_years(years)} (within reach)."
                )
            else:
                dim.strengths.append(
                    f"Your {_fmt_years(years)} years cover the {req.years}+ requested."
                )

    if parts:
        total_w = sum(w for _, w in parts)
        dim.score = sum(s * w for s, w in parts) / total_w
        dim.note = "Seniority and years of experience"
    return dim


def _skills(job: JobInput, profile: ProfileInput) -> _Dim:
    dim = _Dim()
    mine = {canonicalize(s) for s in (*profile.skills, *profile.project_skills)}
    for exp in profile.experience:
        mine.update(canonicalize(s) for s in exp.skills)
        mine.update(c for c, _, _ in find_skills(fold(exp.description)))
    if not mine:
        dim.note = "No skills in your profile"
        return dim
    wanted = extract_job_skills(job.title, job.description)
    if wanted.total == 0:
        dim.note = "Posting lists no recognised technologies"
        return dim

    def credit(skill: str) -> float:
        if skill in mine:
            return 1.0
        return 0.5 if any(are_related(skill, m) for m in mine) else 0.0

    num = 2 * sum(credit(s) for s in wanted.required) + sum(
        credit(s) for s in wanted.nice
    )
    den = 2 * len(wanted.required) + len(wanted.nice)
    dim.score = num / den
    matched = [s for s in (*wanted.required, *wanted.nice) if s in mine]
    missing_req = [s for s in wanted.required if credit(s) == 0.0]
    if matched:
        dim.strengths.append("Skills you have: " + ", ".join(matched[:6]) + ".")
        for s in matched[:3]:
            dim.evidence.append(
                MatchEvidence(dimension="skills", quote=wanted.quotes.get(s, s), note=s)
            )
    if missing_req:
        dim.gaps.append(
            "Required skills not in your profile: " + ", ".join(missing_req[:5]) + "."
        )
    dim.note = f"{len(matched)} of {wanted.total} mentioned technologies"
    return dim


_ROLE_SYNONYMS = {
    "developer": "engineer",
    "programmer": "engineer",
    "swe": "engineer",
    "dev": "engineer",
    "frontend": "front-end",
    "front": "front-end",
    "backend": "back-end",
    "back": "back-end",
    "fullstack": "full-stack",
}
_ROLE_GENERIC = {"engineer", "software", "senior", "junior", "lead", "staff"}
_ROLE_STOP = {"a", "an", "the", "of", "and", "for", "in", "at", "to", "-", "/", "&"}


def _role_tokens(text: str) -> set[str]:
    cleaned = fold(text).replace("front end", "frontend").replace("back end", "backend")
    cleaned = cleaned.replace("full stack", "fullstack")
    tokens = re.findall(r"[a-z0-9+#.]+(?:-[a-z0-9]+)*", cleaned)
    out = set()
    for t in tokens:
        t = t.replace("-", "")
        t = _ROLE_SYNONYMS.get(t, t)
        if t not in _ROLE_STOP:
            out.add(_ROLE_SYNONYMS.get(t.replace("-", ""), t))
    return out


_SOFTWARE_STRICT = re.compile(
    r"\b(software|developer|programmer|swe|back-?end|front-?end|full-?stack|devops|sre|"
    r"mobile|web|platform|cloud|infrastructure|qa|site reliability)\b"
)
_SOFTWARE_LOOSE = re.compile(
    r"\b(data|machine learning|ml|ai|security|automation|test|systems?)\b"
)
ROLE_CAP = 45  # clearly non-engineering title: never "recommended"

_OFF_DOMAIN = re.compile(
    r"\b(mechanical|electrical|electronics?|hardware|rf|cad|mechatronics?|civil|chemical|structural|aerospace|photonics?|qubit|quantum|manufacturing|process engineer(ing)?|field applications?|sales engineer(ing)?|pre-?sales|solutions? consultant|grc|compliance|governance|risk and compliance|audit)\b"
)


def off_domain_match(job_title: str, profile: ProfileInput) -> str | None:
    """Non-software engineering / GRC / sales-engineering title that the
    profile does not explicitly cover; returns the matched word."""
    title = fold(job_title)
    found = _OFF_DOMAIN.search(title)
    if found is None or _SOFTWARE_STRICT.search(title):
        return None
    mine = fold(
        " ".join((*profile.target_roles, *profile.skills, *profile.project_skills))
    )
    if _OFF_DOMAIN.search(mine):
        return None
    return found.group(1)


def _role(job: JobInput, profile: ProfileInput) -> _Dim:
    dim = _Dim()
    title = fold(job.title)
    engineering = bool(_TECH_TITLE.search(title))
    if profile.target_roles:
        job_tokens = _role_tokens(job.title)
        strict = bool(_SOFTWARE_STRICT.search(title))
        best, best_role = 0.0, ""
        for role in profile.target_roles:
            full = _role_tokens(role)
            specific = full - _ROLE_GENERIC
            if specific:
                ratio = len(specific & job_tokens) / len(specific)
            elif full:
                # Generic-only role ("Software Engineer"): any software-engineering title fits.
                ratio = (
                    1.0
                    if full <= job_tokens
                    else 0.6
                    if strict and "engineer" in job_tokens
                    else 0.0
                )
            else:
                continue
            if ratio > best:
                best, best_role = ratio, role
        if best >= 0.99:
            dim.score = 1.0
            dim.strengths.append(f"Title matches your target role “{best_role}”.")
        elif best >= 0.5:
            dim.score = 0.75
            dim.strengths.append(f"Title is close to your target role “{best_role}”.")
        elif strict or _SOFTWARE_LOOSE.search(title):
            dim.score = 0.35
            dim.gaps.append("Technical role, but not one of your target roles.")
        elif engineering:
            dim.score = 0.2
            dim.gaps.append(
                "Engineering title outside software; not one of your target roles."
            )
        else:
            dim.score = 0.0
            dim.gaps.append("Not an engineering role and not one of your target roles.")
        dim.evidence.append(
            MatchEvidence(dimension="role", quote=job.title.strip(), note="Job title")
        )
        dim.note = "Title vs target roles"
    elif profile.skills or profile.experience:
        dim.score = 0.6 if engineering else 0.1
        dim.note = "No target roles set; judged on engineering keywords"
        if not engineering:
            dim.gaps.append("Title does not look like an engineering role.")
    return dim


_STARTUP_TEXT = re.compile(
    r"\b(start-?up|seed[- ]stage|series [a-c]\b|early[- ]stage|scale-?up)\b"
)


def _company_type(job: JobInput, profile: ProfileInput) -> _Dim:
    dim = _Dim()
    wants = [fold(c) for c in profile.company_types]
    if not wants:
        return dim
    wants_startup = any(re.search(r"start-?up|scale-?up|early", w) for w in wants)
    quote = None
    is_startup = job.company_is_startup
    if not is_startup:
        m = _STARTUP_TEXT.search(fold(job.description[:3000]))
        if m:
            is_startup = True
            quote = " ".join(
                job.description[max(0, m.start() - 40) : m.end() + 40].split()
            )
    if wants_startup:
        if is_startup:
            dim.score = 1.0
            dim.strengths.append("Startup, as you prefer.")
            if quote:
                dim.evidence.append(
                    MatchEvidence(dimension="company_type", quote=quote, note="Startup")
                )
            dim.note = "Startup preference"
        else:
            dim.note = "Company stage unknown"
    return dim


_REGION_REMOTE_OK = re.compile(
    r"\b(europe|emea|eu|worldwide|anywhere|global|international)\b"
)
_REGION_REMOTE_FOREIGN = re.compile(
    r"\b(us|usa|united states|canada|latam|latin america|apac|asia|india|brazil|"
    r"australia|mexico|north america)\b"
)


def _location(job: JobInput, profile: ProfileInput) -> _Dim:
    dim = _Dim()
    text = fold(" ".join(p for p in (job.location_raw, job.city, job.country) if p))
    remote = job.workplace == "remote" or bool(re.search(r"\bremote\b", text))
    modes = set(profile.work_modes)
    wants = [fold(loc) for loc in profile.locations if loc.strip()]
    quote = (
        job.location_raw or ", ".join(p for p in (job.city, job.country) if p)
    ).strip()

    def note_evidence(note: str) -> None:
        if quote:
            dim.evidence.append(
                MatchEvidence(dimension="location", quote=quote, note=note)
            )

    if remote:
        if modes and "remote" not in modes:
            dim.score = 0.4
            dim.gaps.append("Remote role; you prefer " + "/".join(sorted(modes)) + ".")
        elif _REGION_REMOTE_FOREIGN.search(text) and not _REGION_REMOTE_OK.search(text):
            near = any(w and w in text for w in wants)
            dim.score = 1.0 if near else 0.2
            if not near:
                dim.gaps.append("Remote, but restricted to another region.")
        else:
            dim.score = 1.0
            dim.strengths.append("Remote role open to your region.")
        note_evidence("Remote")
        dim.note = "Remote"
        return dim

    if not wants and not modes:
        return dim
    if not text and job.workplace == "unknown":
        return dim
    mode_ok = not modes or job.workplace in ("unknown", *modes)
    if wants and text:
        hit = next((w for w in wants if w in text), None)
        if hit is not None:
            dim.score = 1.0 if mode_ok else 0.5
            dim.strengths.append(f"Located in your preferred area ({hit.title()}).")
            if not mode_ok:
                dim.gaps.append(
                    f"{job.workplace.title()} work; you prefer {'/'.join(sorted(modes))}."
                )
        elif profile.open_to_relocation:
            dim.score = 0.6
            dim.gaps.append("Outside your preferred locations (open to relocation).")
        elif profile.open_to_relocation is False:
            dim.score = 0.1
            dim.gaps.append("Outside your preferred locations and no relocation.")
        else:
            dim.score = 0.35
            dim.gaps.append("Outside your preferred locations.")
        note_evidence("Location")
    elif modes and job.workplace != "unknown":
        dim.score = 1.0 if mode_ok else 0.4
        if not mode_ok:
            dim.gaps.append(
                f"{job.workplace.title()} work; you prefer {'/'.join(sorted(modes))}."
            )
    dim.note = "Location and work mode"
    return dim


# --- composition -------------------------------------------------------------


def _label(score: int | None) -> MatchLabel:
    if score is None:
        return "unknown"
    if score >= 75:
        return "strong"
    if score >= 55:
        return "good"
    if score >= 35:
        return "stretch"
    return "low"


def compute_match(job: JobInput, profile: ProfileInput, today: date) -> Match:
    """Score one job against one profile. Pure and deterministic."""
    years = candidate_years(profile.experience, today)
    dims: dict[DimensionKey, _Dim] = {
        "experience": _experience(job, profile, years),
        "skills": _skills(job, profile),
        "role": _role(job, profile),
        "company_type": _company_type(job, profile),
        "location": _location(job, profile),
    }
    off_domain = off_domain_match(job.title, profile)
    if off_domain is not None and (
        profile.skills or profile.experience or profile.target_roles
    ):
        dims["role"] = _Dim(
            score=0.0,
            note="Outside your software profile",
            gaps=[
                "Hardware/mechanical/GRC-type role "
                f"(“{off_domain}”) — outside your software profile."
            ],
            evidence=[
                MatchEvidence(
                    dimension="role", quote=job.title.strip(), note="Job title"
                )
            ],
        )
    else:
        off_domain = None
    known = {k: d for k, d in dims.items() if d.score is not None}
    known_weight = sum(WEIGHTS[k] for k in known)
    coverage = known_weight / sum(WEIGHTS.values())
    flags = [f for d in dims.values() for f in d.flags]
    blocks = any(f.code == "seniority" for f in flags)

    score: int | None = None
    if known_weight:
        raw = sum(WEIGHTS[k] * (d.score or 0.0) for k, d in known.items())
        score = round(100 * raw / known_weight)
        if blocks:
            score = min(score, SENIORITY_CAP)
        if any(f.code == "years" for f in flags):
            score = min(score, YEARS_CAP)
        if (profile.target_roles or off_domain) and dims["role"].score == 0.0:
            score = min(score, ROLE_CAP)

    confidence = "low" if coverage < 0.5 else "medium" if coverage < 0.8 else "high"
    if len(job.description.strip()) < 200 and confidence == "high":
        confidence = "medium"
    if any(f.code == "years" for f in flags) is False and years is None:
        if extract_required_years(job.description) is not None and confidence == "high":
            confidence = "medium"

    return Match(
        score=score,
        label=_label(score),
        strengths=[s for d in dims.values() for s in d.strengths],
        gaps=[g for d in dims.values() for g in d.gaps],
        hard_flags=flags,
        evidence=[e for d in dims.values() for e in d.evidence],
        dimensions=[
            MatchDimension(
                key=k,
                weight=WEIGHTS[k],
                score=None if d.score is None else round(d.score * 100),
                note=d.note,
            )
            for k, d in dims.items()
        ],
        confidence=confidence,  # type: ignore[arg-type]
        coverage=round(coverage, 2),
        blocks_recommended=blocks,
        profile_empty=profile.is_empty,
        rules_version=RULES_VERSION,
    )


__all__ = [
    "DEFAULT_MIN_SCORE",
    "LEVEL_RANK",
    "RULES_VERSION",
    "WEIGHTS",
    "ExperienceInput",
    "JobInput",
    "ProfileInput",
    "candidate_years",
    "compute_match",
]
