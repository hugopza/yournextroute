"""Conservative title, location and text extraction from public board fields."""

import re
from collections.abc import Mapping
from datetime import datetime
from html.parser import HTMLParser

from .base import SeniorityHint, SeniorityLevel, Workplace

_HINT_PATTERNS: tuple[tuple[SeniorityLevel, str], ...] = (
    ("intern", r"\bintern(?:ship)?\b"),
    (
        "graduate",
        r"\b(?:new\s+grad(?:uate)?|graduate|grad)\b"
        r"(?![-\s]+(?:admissions|hiring|outreach|relations|students?)\b)",
    ),
    ("junior", r"\b(?:junior|jr\.?)\b"),
    ("entry", r"\bentry[-\s]+level\b"),
    ("senior", r"\b(?:senior|sr\.?)\b"),
    ("staff", r"^\s*(?:senior\s+)?staff\b(?![-\s]+(?:nurse|accountant)\b)"),
    ("principal", r"\bprincipal\b"),
    ("lead", r"\blead\b(?![-\s]+generation\b)"),
)
_GRADUATE_RECRUITING_ROLE = re.compile(
    r"\b(?:recruit(?:er|ers|ing|ment)|talent[-\s]+(?:acquisition|partner))\b",
    re.IGNORECASE,
)
_WORK_MODES: dict[str, Workplace] = {
    "remote": "remote",
    "hybrid": "hybrid",
    "onsite": "onsite",
    "on-site": "onsite",
    "on site": "onsite",
}
_MODE_SUFFIX = re.compile(r"\s*\((remote|hybrid|on[- ]?site)\)\s*$", re.IGNORECASE)
_COUNTRIES = {
    "ireland": "Ireland",
    "ie": "Ireland",
    "united kingdom": "United Kingdom",
    "uk": "United Kingdom",
    "gb": "United Kingdom",
    "united states": "United States",
    "usa": "United States",
    "us": "United States",
    "canada": "Canada",
    "germany": "Germany",
    "france": "France",
    "spain": "Spain",
    "netherlands": "Netherlands",
    "australia": "Australia",
    "portugal": "Portugal",
    "pakistan": "Pakistan",
}
_KNOWN_CITIES = {
    "dublin": "Dublin",
    "cork": "Cork",
    "galway": "Galway",
    "limerick": "Limerick",
}
_HIDDEN_TAGS = {"script", "style", "template", "noscript", "iframe", "svg"}
_BLOCK_TAGS = {
    "article",
    "blockquote",
    "br",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "li",
    "ol",
    "p",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}


def seniority_hint(title: str) -> SeniorityHint | None:
    matches = [
        SeniorityHint(level=level, evidence=match.group(0).strip())
        for level, pattern in _HINT_PATTERNS
        if (level != "graduate" or not _GRADUATE_RECRUITING_ROLE.search(title))
        and (match := re.search(pattern, title, re.IGNORECASE))
    ]
    if len(matches) == 1:
        return matches[0]
    # "Senior Staff Engineer" signals staff. Other ambiguous combinations stay unset.
    if {hint.level for hint in matches} == {"senior", "staff"}:
        return next(hint for hint in matches if hint.level == "staff")
    return None


def text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def as_mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        return None
    return date if date.tzinfo is not None else None


def explicit_workplace(value: object) -> Workplace:
    return _WORK_MODES.get((text(value) or "").casefold(), "unknown")


def location_workplace(location: str | None) -> Workplace:
    match = _MODE_SUFFIX.search(location or "")
    return explicit_workplace(match.group(1) if match else location)


def normalize_country(value: object) -> str | None:
    country = text(value)
    if country is None or re.search(
        r"\b(?:remote|europe|emea|apac|latam|americas|worldwide|anywhere)\b|[/;|]",
        country,
        flags=re.IGNORECASE,
    ):
        return None
    return _COUNTRIES.get(country.casefold(), country)


def parse_location(raw: str | None) -> tuple[str | None, str | None]:
    """Recognize common Irish cities and explicitly named country qualifiers."""
    if raw is None:
        return None, None
    place = _MODE_SUFFIX.sub("", raw).strip().rstrip("-, ").strip()
    place = re.sub(r"\s*\((?:HQ|Headquarters)\)$", "", place, flags=re.IGNORECASE)
    if not place or re.search(r";|[/|]|\bor\b", place, flags=re.IGNORECASE):
        return None, None
    country = _COUNTRIES.get(place.casefold())
    if country:
        return None, country
    parts = re.split(r"\s+-\s+|,\s*", place)
    if len(parts) == 1:
        return _KNOWN_CITIES.get(place.casefold()), None
    country = _COUNTRIES.get(parts[-1].casefold())
    city = parts[0]
    if country is None:
        country = _COUNTRIES.get(parts[0].casefold())
        city = parts[1] if len(parts) == 2 else ""
    if not country:
        return None, None
    city = re.sub(r"\s+Hub$", "", city, flags=re.IGNORECASE).strip()
    if not re.fullmatch(r"[^\W\d_]+(?:[ .’'-][^\W\d_]+)*", city):
        return None, country
    if explicit_workplace(city) != "unknown" or city.casefold() in _COUNTRIES:
        return None, country
    return city, country


class _DescriptionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden: list[tuple[str, int]] = []
        self._recovering = False

    def set_cdata_mode(self, elem: str, **kwargs: bool) -> None:
        if not self._recovering:
            super().set_cdata_mode(elem, **kwargs)

    def close(self) -> None:
        if self.cdata_elem in _HIDDEN_TAGS and self.rawdata:
            # Resume parsing markup in an unterminated raw-text element.
            self._recovering = True
            self.clear_cdata_mode()
        super().close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden.append((tag, len(self.parts)))
        elif tag in _BLOCK_TAGS:
            self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN_TAGS:
            for index in range(len(self._hidden) - 1, -1, -1):
                opened, checkpoint = self._hidden[index]
                if opened == tag:
                    del self.parts[checkpoint:]
                    del self._hidden[index:]
                    break
            else:
                if self._hidden:
                    self.parts.append(" ")
        elif tag in _BLOCK_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        # Buffer text after a block boundary in case the hidden element never closes.
        if not self._hidden or len(self.parts) > self._hidden[-1][1]:
            self.parts.append(data)


def plain_description_text(value: object) -> str | None:
    return " ".join(value.split()) or None if isinstance(value, str) else None


def description_text(html: str | None) -> str | None:
    if html is None:
        return None
    parser = _DescriptionParser()
    parser.feed(html)
    parser.close()
    return plain_description_text("".join(parser.parts))
