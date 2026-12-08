"""Pure text extraction from job postings: seniority, required years, skills.

Every extracted value carries the quoted text it came from; nothing is inferred
without a textual signal.
"""

import re
from dataclasses import dataclass

from app.modules.matching.aliases import find_skills, fold

# --- seniority ---------------------------------------------------------------

# rank: intern 0, junior 1, mid 2, senior 3, lead/staff/manager 4, principal+ 5
LEVEL_RANK = {
    "intern": 0,
    "junior": 1,
    "mid": 2,
    "senior": 3,
    "lead": 4,
    "staff": 4,
    "manager": 4,
    "architect": 4,
    "principal": 5,
    "director": 5,
    "executive": 6,
}

_TITLE_SIGNALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("executive", re.compile(r"\b(vp|vice president|chief|cto|ceo|c-level)\b")),
    ("director", re.compile(r"\b(director|head of)\b")),
    ("principal", re.compile(r"\b(principal|distinguished|fellow)\b")),
    ("staff", re.compile(r"\bstaff\b")),
    ("architect", re.compile(r"\barchitect\b")),
    ("manager", re.compile(r"\b(manager|management)\b")),
    ("lead", re.compile(r"\b(tech lead|team lead|lead)\b")),
    ("senior", re.compile(r"\b(senior|sr|snr)\b\.?")),
    ("mid", re.compile(r"\b(mid[- ]?level|mid|intermediate)\b")),
    (
        "intern",
        re.compile(r"\b(intern|internship|trainee|apprentice|working student)\b"),
    ),
    (
        "junior",
        re.compile(
            r"\b(junior|jr|graduate|grad|entry[- ]level|entry|associate|new grad)\b\.?"
        ),
    ),
)
_ROMAN = re.compile(r"[a-z)]\s+(iv|v|iii|ii|i)\s*(?:\(.*\))?$")
_ROMAN_LEVEL = {
    "i": "junior",
    "ii": "mid",
    "iii": "senior",
    "iv": "staff",
    "v": "staff",
}
_DESC_JUNIOR = re.compile(
    r"\b(entry[- ]level|new grad(uate)?s?|recent graduates?|graduate (programme|"
    r"program|scheme)|no (prior )?experience (is )?(required|needed)|"
    r"0-1 years?)\b"
)


@dataclass(frozen=True)
class SenioritySignal:
    level: str
    rank: int
    quote: str
    source: str  # "title" | "description"


def detect_seniority(title: str, description: str = "") -> SenioritySignal | None:
    """Seniority from the title first (decisive); description only for explicit
    entry-level phrases when the title says nothing."""
    folded = fold(title)
    best: SenioritySignal | None = None
    for level, pattern in _TITLE_SIGNALS:
        match = pattern.search(folded)
        if match is None:
            continue
        signal = SenioritySignal(level, LEVEL_RANK[level], title.strip(), "title")
        # "Associate Director" etc.: the highest rank in the title wins.
        if best is None or signal.rank > best.rank:
            best = signal
    if best is None:
        roman = _ROMAN.search(folded)
        if roman is not None:
            level = _ROMAN_LEVEL[roman.group(1)]
            best = SenioritySignal(level, LEVEL_RANK[level], title.strip(), "title")
    if best is None and description:
        folded_desc = fold(description[:6000])
        found = _DESC_JUNIOR.search(folded_desc)
        if found is not None:
            best = SenioritySignal(
                "junior",
                1,
                _snippet(description, found.start(), found.end()),
                "description",
            )
    return best


# --- required years ----------------------------------------------------------

_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15,
}  # fmt: skip
_NUM = r"(\d{1,2}|" + "|".join(_WORDS) + r")"
_YEARS = r"(?:years?|yrs?)"
_RANGE = re.compile(
    rf"\b{_NUM}\s*(?:\+|plus)?\s*(?:-|–|—|to)\s*{_NUM}\s*\+?\s*{_YEARS}\b"
)
_SINGLE = re.compile(
    rf"\b(?:at least|minimum(?: of)?|min\.?|over|more than)?\s*{_NUM}\s*(\+|plus)?\s*{_YEARS}\b"
)
_EXPERIENCE_CTX = re.compile(
    r"experience|exp\b|background|hands-on|professional|working|developing|"
    r"engineering|commercial|in a similar|track record|as a "
)
_OPTIONAL_CTX = re.compile(r"nice to have|preferred|bonus|ideally|a plus|desirable")
_NON_EXPERIENCE = re.compile(
    r"ago|in business|founded|since|history|old\b|anniversary|warranty|contract of"
)


@dataclass(frozen=True)
class YearsRequirement:
    years: int
    quote: str
    is_range: bool


def _to_int(token: str) -> int:
    return _WORDS[token] if token in _WORDS else int(token)


def _snippet(text: str, start: int, end: int, pad: int = 50) -> str:
    left = max(0, start - pad)
    right = min(len(text), end + pad)
    snippet = " ".join(text[left:right].split())
    return ("…" if left > 0 else "") + snippet + ("…" if right < len(text) else "")


def extract_required_years(text: str) -> YearsRequirement | None:
    """Largest explicit "N years of experience" requirement in the text.

    Handles "5+ years", "3-5 years", "at least four years". The lower bound of
    a range is the requirement. Mentions outside an experience context
    ("founded 10 years ago") and optional ones ("nice to have") are ignored.
    """
    folded = fold(text[:30000])
    best: YearsRequirement | None = None
    consumed: list[tuple[int, int]] = []
    candidates: list[tuple[int, int, int, bool]] = []
    for m in _RANGE.finditer(folded):
        lo, hi = _to_int(m.group(1)), _to_int(m.group(2))
        candidates.append((m.start(), m.end(), min(lo, hi), True))
        consumed.append((m.start(), m.end()))
    for m in _SINGLE.finditer(folded):
        if any(s <= m.start() < e or s < m.end() <= e for s, e in consumed):
            continue
        candidates.append((m.start(), m.end(), _to_int(m.group(1)), False))
    for start, end, years, is_range in candidates:
        if not 1 <= years <= 25:
            continue
        window = folded[max(0, start - 60) : end + 60]
        after = folded[end : end + 60]
        before = folded[max(0, start - 60) : start]
        if not _EXPERIENCE_CTX.search(window):
            continue
        if _NON_EXPERIENCE.search(after[:15]) or _OPTIONAL_CTX.search(before):
            continue
        if best is None or years > best.years:
            best = YearsRequirement(years, _snippet(text, start, end), is_range)
    return best


# --- skills ------------------------------------------------------------------

_NICE_MARK = re.compile(
    r"nice to have|nice-to-have|bonus|preferred|a plus|desirable|good to have|"
    r"would be great|extra points"
)
_REQ_MARK = re.compile(
    r"requirements?|qualifications?|must have|you have|what you.?ll need|"
    r"what we.?re looking for|who you are|about you|responsibilities|skills"
)


_SPLIT = re.compile(r"[\n\r•·▪]+|(?<=[.!?])\s+")


@dataclass(frozen=True)
class JobSkills:
    required: tuple[str, ...]
    nice: tuple[str, ...]
    quotes: dict[str, str]

    @property
    def total(self) -> int:
        return len(self.required) + len(self.nice)


def extract_job_skills(title: str, description: str) -> JobSkills:
    """Skills mentioned in the posting, split into required vs nice-to-have by
    the section/line they appear in (default: required)."""
    required: dict[str, None] = {}
    nice: dict[str, None] = {}
    quotes: dict[str, str] = {}
    for found, _s, _e in find_skills(fold(title)):
        required.setdefault(found)
        quotes.setdefault(found, title.strip())
    nice_mode = False
    for line in _SPLIT.split(description[:30000]):
        folded = fold(line)
        stripped = folded.strip()
        if not stripped:
            continue
        is_heading = len(stripped) < 80
        if is_heading and _NICE_MARK.search(stripped):
            nice_mode = True
        elif is_heading and _REQ_MARK.search(stripped):
            nice_mode = False
        line_nice = nice_mode or bool(_NICE_MARK.search(stripped))
        for skill, start, end in find_skills(folded):
            bucket = nice if line_nice else required
            if skill in required or skill in nice:
                if not line_nice and skill in nice:
                    del nice[skill]
                    required.setdefault(skill)
                continue
            bucket.setdefault(skill)
            quotes.setdefault(skill, _snippet(line, start, end, 40))
    return JobSkills(tuple(required), tuple(nice), quotes)
