"""Deterministic CV section parser (no AI).

Input: the lines extracted from a PDF/DOCX. Output: a *draft*
:class:`ResumeContent` for the user to review, plus statistics and warnings.
Every value comes from the document text; the parser never fills in a value
it did not read (a missing employer stays ``None`` and is reported).

Heuristics, in order:

1. Section headings from a small multilingual dictionary (EN/ES/CA).
2. Header block (before the first heading): name, label, email, phone,
   links, location.
3. Work/education: entries are anchored on date ranges ("Jan 2020 – Present",
   "2019 - 2021", "09/2018 – 06/2022"). The layout (title lines before or
   after the date) is learnt from the first entry. Without dates, a new entry
   starts at each non-bullet line that follows bullets.
4. Skills: delimiter-separated tokens, optional "Category: a, b" prefixes.
5. Languages: "English (C1)", "Spanish – native", ...
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.modules.resumes.cv_schema import (
    Basics,
    EducationItem,
    Highlight,
    LanguageItem,
    Profile,
    ProjectItem,
    ResumeContent,
    SkillItem,
    WorkItem,
    new_id,
)
from app.modules.resumes.importer import Line
from app.modules.resumes.skills import find_skills

# --------------------------------------------------------------- dictionaries

HEADINGS: dict[str, tuple[str, ...]] = {
    "summary": (
        "summary", "profile", "professional profile", "professional summary",
        "about", "about me", "objective", "career objective", "personal statement",
        "perfil", "perfil profesional", "resumen", "sobre mi", "acerca de mi",
        "perfil professional", "resum", "objetivo", "objectiu",
    ),
    "work": (
        "experience", "work experience", "professional experience", "employment",
        "employment history", "work history", "career history", "relevant experience",
        "experiencia", "experiencia laboral", "experiencia profesional",
        "experiencia professional", "trayectoria profesional", "historial laboral",
    ),
    "education": (
        "education", "academic background", "academic history", "qualifications",
        "education and training", "educacion", "formacion", "formacion academica",
        "estudios", "educacio", "formacio", "formacio academica", "estudis",
    ),
    "projects": (
        "projects", "personal projects", "side projects", "selected projects",
        "academic projects", "key projects", "portfolio", "proyectos",
        "proyectos personales", "projectes", "projectes personals",
    ),
    "skills": (
        "skills", "technical skills", "key skills", "core skills", "tech stack",
        "technologies", "technical stack", "competencies", "core competencies",
        "tools", "skills and tools", "tools and technologies", "habilidades",
        "habilidades tecnicas", "competencias", "conocimientos", "tecnologias",
        "competencies tecniques", "habilitats", "coneixements", "tecnologies",
        "aptitudes", "hard skills", "skills & tools",
    ),
    "languages": (
        "languages", "language skills", "idiomas", "idiomes", "llengues", "lenguas",
    ),
    "other": (
        "certifications", "certificates", "certificaciones", "certificacions",
        "courses", "cursos", "training", "awards", "honors", "achievements",
        "interests", "hobbies", "intereses", "aficiones", "interessos",
        "volunteering", "volunteer experience", "voluntariado", "voluntariat",
        "references", "referencias", "publications", "publicaciones",
        "activities", "extracurricular activities", "soft skills",
        "additional information", "informacion adicional", "others", "otros",
        "altres", "licenses", "licencias",
    ),
}  # fmt: skip

_HEADING_LOOKUP = {
    phrase: section for section, phrases in HEADINGS.items() for phrase in phrases
}

MONTHS: dict[str, int] = {}
for _num, _names in enumerate(
    (
        ("jan", "january", "ene", "enero", "gen", "gener"),
        ("feb", "february", "febrero", "febrer"),
        ("mar", "march", "marzo", "marc"),
        ("apr", "april", "abr", "abril"),
        ("may", "mayo", "maig"),
        ("jun", "june", "junio", "juny"),
        ("jul", "july", "julio", "juliol"),
        ("aug", "august", "ago", "agosto", "agost"),
        ("sep", "sept", "september", "septiembre", "set", "setembre"),
        ("oct", "october", "octubre"),
        ("nov", "november", "noviembre", "novembre"),
        ("dec", "december", "dic", "diciembre", "des", "desembre"),
    ),
    start=1,
):
    for _name in _names:
        MONTHS[_name] = _num

PRESENT_WORDS = (
    "present", "current", "currently", "now", "today", "ongoing", "actualidad",
    "actual", "presente", "hoy", "actualitat", "avui", "en curso", "en curs",
)  # fmt: skip

ROLE_WORDS = (
    "engineer", "developer", "intern", "manager", "analyst", "designer",
    "consultant", "lead", "architect", "scientist", "programmer", "technician",
    "assistant", "specialist", "administrator", "director", "officer", "head",
    "founder", "freelance", "freelancer", "contractor", "researcher", "teacher",
    "tutor", "student", "trainee", "apprentice", "cto", "ceo", "coordinator",
    "desarrollador", "desarrolladora", "programador", "programadora", "ingeniero",
    "ingeniera", "becario", "becaria", "practicas", "tecnico", "tecnica",
    "analista", "enginyer", "enginyera", "desenvolupador", "desenvolupadora",
    "becari", "practiques", "dissenyador", "disenador", "responsable", "jefe",
    "fundador", "investigador", "profesor", "professor", "full stack", "frontend",
    "backend", "devops", "qa", "tester", "support",
)  # fmt: skip

DEGREE_WORDS = (
    "bachelor", "bachelor's", "bsc", "b.sc", "ba", "b.a", "beng", "master",
    "master's", "msc", "m.sc", "mba", "meng", "phd", "ph.d", "doctorate",
    "degree", "diploma", "associate", "certificate", "grado", "grau", "licenciatura",
    "llicenciatura", "ingenieria", "enginyeria", "doctorado", "doctorat", "cfgs",
    "cfgm", "fp", "dam", "daw", "asix", "bachillerato", "batxillerat",
    "tecnico superior", "tecnic superior", "postgrado", "postgrau", "maestria",
    "high school", "a-levels", "a levels", "gcse", "hnd", "bootcamp",
)  # fmt: skip

INSTITUTION_WORDS = (
    "university", "universitat", "universidad", "universite", "universita",
    "college", "school", "institute", "institut", "instituto", "escuela", "escola",
    "academy", "academia", "campus", "polytechnic", "politecnica", "politecnico",
    "ies", "upc", "uab", "ub", "upf", "uoc", "mit", "ucl",
)  # fmt: skip

LEVEL_WORDS = (
    "native", "nativo", "nativa", "natiu", "nativa", "mother tongue", "bilingual",
    "bilingue", "fluent", "fluido", "fluid", "proficient", "advanced", "avanzado",
    "avancat", "intermediate", "intermedio", "intermedi", "upper intermediate",
    "basic", "basico", "basica", "basic", "elementary", "beginner", "professional",
    "professional working", "full professional", "limited working", "alto", "medio",
    "bajo", "alt", "mitja", "baix", "a1", "a2", "b1", "b2", "c1", "c2",
)  # fmt: skip

_COMPANY_SUFFIXES = {"inc", "ltd", "llc", "sl", "s.l", "sa", "s.a", "gmbh", "plc", "bv"}

# ------------------------------------------------------------------- regexes

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w/])\+?\d[\d\s().\-]{6,}\d(?![\w/])")
URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s|,;<>()]+|"
    r"(?:linkedin\.com|github\.com|gitlab\.com|behance\.net|medium\.com)/[^\s|,;<>()]+",
    re.I,
)
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
_PRESENT_ALT = "|".join(sorted(PRESENT_WORDS, key=len, reverse=True))
_DATE = (
    rf"(?:(?:{_MONTH_ALT})\.?\s*(?:de\s+|')?\s*\d{{4}}"
    r"|\d{1,2}\s*[/.\-]\s*\d{4}"
    r"|\d{4}\s*[/.\-]\s*\d{1,2}(?!\d)"
    r"|\d{4})"
)
_SEP = r"\s*(?:-|–|—|−|to|a|al|hasta|fins|fins a|until|till|→|>|·)\s*"
DATE_RANGE_RE = re.compile(
    rf"(?<![\w])(?P<start>{_DATE}){_SEP}(?P<end>{_DATE}|{_PRESENT_ALT})(?![\w])",
    re.I,
)
SINGLE_DATE_RE = re.compile(
    rf"(?<![\w])(?P<start>(?:(?:{_MONTH_ALT})\.?\s*(?:de\s+)?\d{{4}})|(?:19|20)\d{{2}})"
    rf"(?:\s*(?:-|–|—)\s*(?P<present>{_PRESENT_ALT}))?(?![\w])",
    re.I,
)
_PIECE_SPLIT = re.compile(r"\s+[|•·]\s+|\s+[-–—]\s+|\s+@\s+|\s+at\s+|\t+| {3,}")

# ------------------------------------------------------------------- helpers


def fold_same_length(text: str) -> str:
    """Lower-case accent-free text of the same length as ``text``."""
    out = []
    for ch in text:
        decomposed = unicodedata.normalize("NFKD", ch)
        base = "".join(c for c in decomposed if not unicodedata.combining(c))
        folded = base.casefold() if base else ch
        out.append(folded[0] if folded else ch)
    return "".join(out)


def _heading_key(text: str) -> str:
    folded = fold_same_length(text)
    folded = folded.replace("&", " and ")
    return " ".join(re.sub(r"[^a-z' ]+", " ", folded).split())


def heading_section(line: Line) -> str | None:
    text = line.text.strip()
    if len(text) > 45 or line.bullet:
        return None
    key = _heading_key(text.rstrip(":"))
    if not key or len(key.split()) > 5:
        return None
    return _HEADING_LOOKUP.get(key)


def _parse_date(token: str) -> tuple[str | None, bool]:
    """('YYYY' or 'YYYY-MM' or None, is_present)."""
    folded = fold_same_length(token.strip()).strip(" .")
    if folded in PRESENT_WORDS or any(folded.startswith(p) for p in PRESENT_WORDS):
        return None, True
    m = re.match(r"([a-z]+)\.?\s*(?:de\s+|')?\s*(\d{4})", folded)
    if m and m.group(1) in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1)]:02d}", False
    m = re.match(r"(\d{1,2})\s*[/.\-]\s*(\d{4})", folded)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{m.group(2)}-{int(m.group(1)):02d}", False
    m = re.match(r"(\d{4})\s*[/.\-]\s*(\d{1,2})$", folded)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{m.group(1)}-{int(m.group(2)):02d}", False
    m = re.match(r"(\d{4})", folded)
    if m and 1950 <= int(m.group(1)) <= 2100:
        return m.group(1), False
    return None, False


@dataclass
class DateInfo:
    start: str | None = None
    end: str | None = None
    current: bool = False


def find_date_range(text: str) -> tuple[DateInfo, str] | None:
    """Date range in ``text`` -> (dates, text without the range)."""
    folded = fold_same_length(text)
    m = DATE_RANGE_RE.search(folded)
    if m:
        start, _ = _parse_date(m.group("start"))
        end, present = _parse_date(m.group("end"))
        if start is None:
            return None
        rest = (text[: m.start()] + " " + text[m.end() :]).strip()
        return DateInfo(start, end, present), _strip_seps(rest)
    return None


def find_single_date(text: str) -> tuple[DateInfo, str] | None:
    folded = fold_same_length(text)
    m = SINGLE_DATE_RE.search(folded)
    if not m:
        return None
    value, _ = _parse_date(m.group("start"))
    if value is None:
        return None
    rest = _strip_seps((text[: m.start()] + " " + text[m.end() :]).strip())
    if m.group("present"):
        return DateInfo(value, None, True), rest
    return DateInfo(None, value, False), rest


def _strip_seps(text: str) -> str:
    text = re.sub(r"[()\[\]]\s*[()\[\]]", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" |•·,-–—:;()\t")


def _pieces(text: str) -> list[str]:
    return [p.strip(" ,;|•·") for p in _PIECE_SPLIT.split(text) if p.strip(" ,;|•·")]


def _has_word(text: str, words: tuple[str, ...]) -> bool:
    folded = " " + _heading_key(text) + " "
    folded_dots = " " + " ".join(fold_same_length(text).split()) + " "
    for w in words:
        if f" {w} " in folded or f" {w} " in folded_dots or f" {w}," in folded_dots:
            return True
    return False


def _looks_like_location(text: str) -> bool:
    if not text or len(text) > 60 or re.search(r"\d|@|https?:", text):
        return False
    words = text.replace(",", " ").split()
    if not 1 <= len(words) <= 5:
        return False
    if _has_word(text, ROLE_WORDS) or _has_word(text, DEGREE_WORDS):
        return False
    folded = _heading_key(text)
    if folded in ("remote", "remoto", "hybrid", "hibrido", "on site", "onsite"):
        return True
    return "," in text and all(w[0].isupper() for w in words if w[0].isalpha())


def _short(value: str | None, limit: int = 300) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value[:limit] if value else None


# ------------------------------------------------------------------- results


@dataclass
class ParseResult:
    content: ResumeContent
    sections_detected: list[str]
    unparsed_sections: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------------- parsing


def _split_sections(
    lines: list[Line],
) -> tuple[list[Line], list[tuple[str, str, list[Line]]]]:
    header: list[Line] = []
    sections: list[tuple[str, str, list[Line]]] = []
    for line in lines:
        section = heading_section(line)
        if section is not None:
            sections.append((section, line.text.strip().rstrip(":"), []))
        elif sections:
            sections[-1][2].append(line)
        else:
            header.append(line)
    return header, sections


def _normalize_url(raw: str) -> str | None:
    url = raw.rstrip(".,;:)")
    if url.lower().startswith("www.") or not url.lower().startswith("http"):
        url = "https://" + url
    if not re.match(r"^https?://\S+$", url) or len(url) > 2000:
        return None
    return url


def _network(url: str) -> str | None:
    for host, name in (
        ("linkedin.com", "LinkedIn"),
        ("github.com", "GitHub"),
        ("gitlab.com", "GitLab"),
        ("behance.net", "Behance"),
        ("medium.com", "Medium"),
    ):
        if host in url.lower():
            return name
    return None


def _parse_header(
    header: list[Line], links: list[str], result_warnings: list[str]
) -> Basics:
    email = phone = None
    urls: list[str] = []
    leftovers: list[str] = []
    for line in header:
        text = line.text
        for m in EMAIL_RE.finditer(text):
            email = email or m.group(0)
        text = EMAIL_RE.sub(" ", text)
        for m in URL_RE.finditer(text):
            url = _normalize_url(m.group(0))
            if url and url not in urls:
                urls.append(url)
        text = URL_RE.sub(" ", text)
        for m in PHONE_RE.finditer(text):
            digits = re.sub(r"\D", "", m.group(0))
            if 8 <= len(digits) <= 15 and not re.fullmatch(r"(19|20)\d{2}", digits):
                phone = phone or m.group(0).strip()
                text = text.replace(m.group(0), " ")
        for piece in re.split(r"\s+[|•·]\s+|\s{3,}|\t", text):
            piece = piece.strip(" |•·,;:-–—")
            # Drop leftover contact labels ("Email:", "Tel.", "LinkedIn")
            if piece and _heading_key(piece) not in (
                "email", "e mail", "phone", "tel", "telefono", "telefon", "mobile",
                "movil", "linkedin", "github", "web", "website", "portfolio",
                "correo", "correu", "mail",
            ):  # fmt: skip
                leftovers.append(piece)
    for link in links:
        if link.lower().startswith("mailto:"):
            email = email or link[7:].split("?")[0][:320]
            continue
        url = _normalize_url(link)
        if url and url not in urls and _network(url):
            urls.append(url)

    name = label = location = None
    summary_parts: list[str] = []
    for piece in leftovers:
        words = piece.split()
        if name is None:
            if (
                1 <= len(words) <= 6
                and not re.search(r"\d", piece)
                and len(piece) <= 80
            ):
                name = piece
                continue
        if location is None and _looks_like_location(piece):
            location = piece
            continue
        if label is None and len(piece) <= 150 and not piece.endswith("."):
            label = piece
            continue
        if len(piece) > 40:
            summary_parts.append(piece)
    if name is None:
        result_warnings.append("No name detected in the header.")
    profiles = [
        Profile(network=_network(u), url=u) for u in urls if _network(u) is not None
    ]
    website = next((u for u in urls if _network(u) is None), None)
    return Basics(
        name=_short(name),
        label=_short(label),
        email=email[:320] if email else None,
        phone=phone[:50] if phone else None,
        url=website,
        location=_short(location),
        summary=" ".join(summary_parts)[:5000] or None,
        profiles=profiles[:20],
    )


@dataclass
class RawEntry:
    header: list[str] = field(default_factory=list)
    dates: DateInfo | None = None
    bullets: list[str] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)


def _add_body(entry: RawEntry, line: Line) -> None:
    text = line.text
    if line.bullet:
        entry.bullets.append(text)
        return
    previous = entry.bullets[-1] if entry.bullets else None
    if previous is not None and (
        text[:1].islower()
        or text[:1].isdigit()
        or not previous.endswith((".", "!", "?", ":"))
    ):
        entry.bullets[-1] = f"{previous} {text}"
    elif entry.paragraphs and not entry.paragraphs[-1].endswith((".", "!", "?", ":")):
        entry.paragraphs[-1] = f"{entry.paragraphs[-1]} {text}"
    else:
        entry.paragraphs.append(text)


def _anchor(line: Line, allow_single: bool) -> tuple[DateInfo, str] | None:
    if line.bullet:
        return None
    found = find_date_range(line.text)
    if found is None and allow_single and len(line.text) <= 80:
        found = find_single_date(line.text)
    return found


def _segment(lines: list[Line], *, allow_single: bool) -> list[RawEntry]:
    anchors = [i for i, ln in enumerate(lines) if _anchor(ln, allow_single)]
    if not anchors:
        return _segment_without_dates(lines)

    def header_run(end: int, floor: int) -> int:
        """Number of contiguous short non-bullet lines right before ``end``."""
        n, j = 0, end - 1
        while j >= floor and not lines[j].bullet and len(lines[j].text) <= 120:
            n += 1
            j -= 1
        return n

    first = anchors[0]
    before_first = header_run(first, 0)
    first_anchor = _anchor(lines[first], allow_single)
    assert first_anchor is not None
    entries: list[RawEntry] = []
    if before_first > 0:
        # Layout A: title/company lines, then the date line.
        template = min(before_first, 3 if not first_anchor[1] else 2)
        starts: list[int] = []
        for k, a in enumerate(anchors):
            floor = anchors[k - 1] + 1 if k else 0
            n = min(header_run(a, floor), template if k else before_first)
            starts.append(a - n)
        # Lines before the first entry's header (rare): ignored as noise.
        for k, start in enumerate(starts):
            end = starts[k + 1] if k + 1 < len(starts) else len(lines)
            a = anchors[k]
            found = _anchor(lines[a], allow_single)
            assert found is not None
            entry = RawEntry(header=[ln.text for ln in lines[start:a]], dates=found[0])
            if found[1]:
                entry.header.append(found[1])
            for ln in lines[a + 1 : end]:
                _add_body(entry, ln)
            entries.append(entry)
        return entries

    # Layout B: the date line first, then title/company lines.
    for k, a in enumerate(anchors):
        end = anchors[k + 1] if k + 1 < len(anchors) else len(lines)
        found = _anchor(lines[a], allow_single)
        assert found is not None
        entry = RawEntry(dates=found[0])
        if found[1]:
            entry.header.append(found[1])
        body = lines[a + 1 : end]
        i = 0
        while (
            i < len(body)
            and len(entry.header) < 3
            and not body[i].bullet
            and len(body[i].text) <= 120
            and not body[i].text.endswith(".")
        ):
            entry.header.append(body[i].text)
            i += 1
        for ln in body[i:]:
            _add_body(entry, ln)
        entries.append(entry)
    return entries


def _segment_without_dates(lines: list[Line]) -> list[RawEntry]:
    entries: list[RawEntry] = []
    has_bullets = any(ln.bullet for ln in lines)
    current: RawEntry | None = None
    for ln in lines:
        if ln.bullet:
            if current is None:
                current = RawEntry()
                entries.append(current)
            _add_body(current, ln)
            continue
        continuation = current is not None and (
            ln.text[:1].islower()
            # A wrapped PDF bullet: the previous line ran to the margin.
            or (
                bool(current.bullets)
                and len(current.bullets[-1]) >= 90
                and not current.bullets[-1].endswith((".", "!", "?", ";"))
            )
            or (current.bullets and len(ln.text) > 80 and ln.text.endswith("."))
        )
        if current is not None and continuation:
            _add_body(current, ln)
            continue
        starts_new = (
            current is None
            or bool(current.bullets)
            or (not has_bullets and not ln.text[:1].islower())
            or len(current.header) >= 2
        )
        if starts_new:
            current = RawEntry(header=[ln.text])
            entries.append(current)
        else:
            assert current is not None
            if len(ln.text) > 120 or ln.text[:1].islower():
                _add_body(current, ln)
            else:
                current.header.append(ln.text)
    return entries


def _highlights(texts: list[str]) -> list[Highlight]:
    return [Highlight(id=new_id("h"), text=t[:1000]) for t in texts if t.strip()][:50]


def _split_company_location(piece: str) -> tuple[str, str | None]:
    if "," in piece:
        left, right = piece.rsplit(",", 1)
        right = right.strip()
        if (
            right
            and fold_same_length(right).strip(". ") not in _COMPANY_SUFFIXES
            and _looks_like_location(right + ",")
        ):
            return left.strip(), right
    return piece, None


def _work_item(entry: RawEntry, warnings: list[str], index: int) -> WorkItem:
    pieces: list[str] = []
    for line in entry.header:
        pieces.extend(_pieces(line))
    location = None
    if pieces and _looks_like_location(pieces[-1]) and len(pieces) > 2:
        location = pieces.pop()
    position = company = None
    if pieces:
        position = pieces[0]
        rest = pieces[1:]
        if rest:
            company = rest[0]
            if _has_word(company, ROLE_WORDS) and not _has_word(position, ROLE_WORDS):
                position, company = company, position
            if len(rest) > 1 and location is None and _looks_like_location(rest[1]):
                location = rest[1]
    if company:
        company, loc = _split_company_location(company)
        location = location or loc
    if company is None:
        warnings.append(f"Work item {index}: no employer detected.")
    if position is None:
        warnings.append(f"Work item {index}: no job title detected.")
    dates = entry.dates or DateInfo()
    text = " ".join(entry.header + entry.bullets + entry.paragraphs)
    return WorkItem(
        id=new_id("w"),
        name=_short(company),
        position=_short(position),
        location=_short(location),
        start_date=dates.start,
        end_date=dates.end,
        current=dates.current,
        summary=" ".join(entry.paragraphs)[:5000] or None,
        highlights=_highlights(entry.bullets),
        keywords=sorted(find_skills(text))[:100],
    )


def _education_item(entry: RawEntry, warnings: list[str], index: int) -> EducationItem:
    pieces: list[str] = []
    for line in entry.header:
        pieces.extend(_pieces(line))
    degree = institution = location = None
    others: list[str] = []
    for piece in pieces:
        if degree is None and _has_word(piece, DEGREE_WORDS):
            degree = piece
        elif institution is None and _has_word(piece, INSTITUTION_WORDS):
            institution = piece
        elif location is None and _looks_like_location(piece):
            location = piece
        else:
            others.append(piece)
    if degree is None and others:
        degree = others.pop(0)
    if institution is None and others:
        institution = others.pop(0)
    if institution:
        institution, loc = _split_company_location(institution)
        location = location or loc
    study_type, area = degree, None
    if degree:
        m = re.match(r"(.+?)\s+(?:in|of|en|de|d'|in:)\s+(.+)", degree, re.I)
        if m and _has_word(m.group(1), DEGREE_WORDS):
            study_type, area = m.group(1).strip(), m.group(2).strip()
    if institution is None:
        warnings.append(f"Education item {index}: no institution detected.")
    dates = entry.dates or DateInfo()
    return EducationItem(
        id=new_id("e"),
        institution=_short(institution),
        study_type=_short(study_type),
        area=_short(area),
        location=_short(location),
        start_date=dates.start,
        end_date=dates.end,
        highlights=_highlights(entry.bullets + entry.paragraphs + others),
    )


def _project_item(entry: RawEntry, links: list[str]) -> ProjectItem | None:
    header = " ".join(entry.header).strip()
    if not header and entry.bullets:
        header, entry.bullets = entry.bullets[0], entry.bullets[1:]
    if not header:
        return None
    url = None
    m = URL_RE.search(header)
    if m:
        url = _normalize_url(m.group(0))
        header = _strip_seps(URL_RE.sub(" ", header))
    name, description = header, None
    for sep in (" – ", " — ", " - ", ": ", " | "):
        if sep in header:
            left, right = header.split(sep, 1)
            if 0 < len(left) <= 80:
                name, description = left.strip(), right.strip()
                break
    if len(name) > 120:
        name, description = name[:80].rsplit(" ", 1)[0], header
    body_text = " ".join(entry.bullets + entry.paragraphs)
    if url is None:
        m = URL_RE.search(body_text)
        if m:
            url = _normalize_url(m.group(0))
    paragraphs = " ".join(entry.paragraphs)
    if paragraphs:
        description = (
            f"{description} {paragraphs}".strip() if description else paragraphs
        )
    dates = entry.dates or DateInfo()
    return ProjectItem(
        id=new_id("p"),
        name=name[:300] or "Project",
        description=(description or None) and description[:5000],
        url=url,
        start_date=dates.start,
        end_date=dates.end,
        highlights=_highlights(entry.bullets),
        keywords=sorted(find_skills(header + " " + body_text))[:100],
    )


_SKILL_SPLIT = re.compile(r"\s*[,;|•·]\s*|\s+/\s+|\s{3,}|\t")
_LANGUAGE_CATEGORY = {"languages", "idiomas", "idiomes", "llengues", "lenguas"}
_NON_TECH_LANGUAGE_HINT = (
    "english", "spanish", "catalan", "french", "german", "italian", "portuguese",
    "ingles", "castellano", "espanol", "catalan", "frances", "aleman", "angles",
    "castella", "catala", "frances", "alemany", "italia", "chinese", "arabic",
    "dutch", "russian", "japanese",
)  # fmt: skip


def _split_level(token: str) -> tuple[str, str | None]:
    m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", token)
    if m:
        return m.group(1).strip(), m.group(2).strip() or None
    for sep in (":", " – ", " — ", " - "):
        if sep in token:
            left, right = token.split(sep, 1)
            return left.strip(), right.strip() or None
    words = token.split()
    if len(words) >= 2 and _has_word(" ".join(words[1:]), LEVEL_WORDS):
        return words[0], " ".join(words[1:])
    return token, None


def _parse_skills(lines: list[Line], languages: list[LanguageItem]) -> list[SkillItem]:
    skills: list[SkillItem] = []
    seen: set[str] = set()
    for line in lines:
        text = line.text
        category = None
        m = re.match(r"^([^:,;|]{2,40}):\s*(.+)$", text)
        if m:
            category, text = m.group(1).strip(), m.group(2)
        if category and _heading_key(category) in _LANGUAGE_CATEGORY:
            tokens = _split_outside_parens(text)
            human = [
                t
                for t in tokens
                if _heading_key(t).split()[:1]
                and _heading_key(t).split()[0] in _NON_TECH_LANGUAGE_HINT
            ]
            if human and len(human) * 2 >= len(tokens):  # spoken, not programming
                languages.extend(_parse_language_tokens(tokens))
                continue
        # Expand "Python (Django, Flask)" into three skills.
        expanded: list[str] = []
        for token in _split_outside_parens(text):
            m2 = re.match(r"^(.*?)\s*\(([^)]*,[^)]*)\)\s*$", token)
            if m2:
                expanded.append(m2.group(1))
                expanded.extend(t for t in re.split(r"\s*,\s*", m2.group(2)))
            else:
                expanded.append(token)
        for token in expanded:
            token = token.strip(" .-–—:")
            if not token or len(token) > 60 or len(token.split()) > 6:
                continue
            name, level = _split_level(token)
            if level and not _has_word(level, LEVEL_WORDS):
                name, level = token, None
            key = name.casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            skills.append(
                SkillItem(
                    id=new_id("s"),
                    name=name[:300],
                    category=_short(category),
                    level=level[:50] if level else None,
                )
            )
    return skills[:300]


def _split_outside_parens(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if depth == 0:
            m = _SKILL_SPLIT.match(text, i)
            if m and m.end() > i:
                parts.append("".join(buf))
                buf = []
                i = m.end()
                continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return [p for p in (s.strip() for s in parts) if p]


def _parse_language_tokens(tokens: list[str]) -> list[LanguageItem]:
    out: list[LanguageItem] = []
    for token in tokens:
        token = token.strip(" .-–—")
        if not token or len(token) > 80:
            continue
        name, level = _split_level(token)
        if not name or len(name.split()) > 3 or re.search(r"\d", name):
            continue
        out.append(
            LanguageItem(
                id=new_id("l"),
                language=name[:300],
                fluency=level[:100] if level else None,
            )
        )
    return out


def _parse_languages(lines: list[Line]) -> list[LanguageItem]:
    tokens: list[str] = []
    for line in lines:
        tokens.extend(_split_outside_parens(line.text))
    return _parse_language_tokens(tokens)


def parse(lines: list[Line], links: list[str] | None = None) -> ParseResult:
    links = links or []
    warnings: list[str] = []
    header, sections = _split_sections(lines)
    basics = _parse_header(header, links, warnings)
    work: list[WorkItem] = []
    education: list[EducationItem] = []
    projects: list[ProjectItem] = []
    skills: list[SkillItem] = []
    languages: list[LanguageItem] = []
    summary_parts: list[str] = [basics.summary] if basics.summary else []
    unparsed: list[dict[str, Any]] = []
    detected: list[str] = []

    for section, title, body in sections:
        if section not in detected:
            detected.append(section)
        if section == "summary":
            summary_parts.append(" ".join(ln.text for ln in body))
        elif section == "work":
            for entry in _segment(body, allow_single=False):
                work.append(_work_item(entry, warnings, len(work) + 1))
        elif section == "education":
            for entry in _segment(body, allow_single=True):
                education.append(_education_item(entry, warnings, len(education) + 1))
        elif section == "projects":
            for entry in _segment(body, allow_single=False):
                item = _project_item(entry, links)
                if item is not None:
                    projects.append(item)
        elif section == "skills":
            skills.extend(_parse_skills(body, languages))
        elif section == "languages":
            languages.extend(_parse_languages(body))
        else:
            unparsed.append(
                {"heading": title[:100], "lines": [ln.text[:500] for ln in body][:100]}
            )

    if not sections:
        warnings.append("No section headings recognised; review the draft manually.")
    if "work" in detected and not work:
        warnings.append("An experience section was found but no entries parsed.")
    basics = basics.model_copy(
        update={"summary": " ".join(p for p in summary_parts if p)[:5000] or None}
    )
    content = ResumeContent(
        basics=basics,
        work=work[:100],
        education=education[:50],
        projects=projects[:100],
        skills=skills[:300],
        languages=_dedupe_languages(languages)[:30],
    )
    return ParseResult(
        content=content,
        sections_detected=detected,
        unparsed_sections=unparsed,
        warnings=warnings,
    )


def _dedupe_languages(items: list[LanguageItem]) -> list[LanguageItem]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = item.language.casefold()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out
