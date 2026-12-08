"""Render a résumé version to PDF (Typst) or DOCX (python-docx).

Typst: the PyPI ``typst`` package (Apache-2.0, prebuilt wheels incl. Windows
``win_amd64`` abi3) embeds the compiler and its default fonts; system fonts
are ignored so output is reproducible. Content is passed as JSON in
``sys.inputs`` (never concatenated into markup). Hidden items are omitted.

After rendering a PDF the text is extracted again with pdfplumber and checked
(name and section titles present, links preserved); a failed check aborts the
export instead of storing a broken file.
"""

import io
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from app.modules.resumes.cv_schema import ResumeContent

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
TEMPLATE = "classic"
TEMPLATE_VERSION = "classic.v1"

_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
LABELS = {
    "summary": "Summary",
    "work": "Experience",
    "projects": "Projects",
    "education": "Education",
    "skills": "Skills",
    "languages": "Languages",
}


class RenderError(RuntimeError):
    pass


def _fmt_date(value: str | None) -> str | None:
    if not value:
        return None
    parts = value.split("-")
    if len(parts) >= 2:
        return f"{_MONTHS[int(parts[1]) - 1]} {parts[0]}"
    return parts[0]


def _dates(start: str | None, end: str | None, current: bool = False) -> str:
    s, e = _fmt_date(start), _fmt_date(end)
    if current:
        e = "Present"
    if s and e:
        return f"{s} – {e}"
    return s or e or ""


def _join(*parts: str | None, sep: str = ", ") -> str | None:
    kept = [p for p in parts if p]
    return sep.join(kept) if kept else None


def render_data(content: ResumeContent, *, paper: str = "a4") -> dict[str, Any]:
    b = content.basics
    contacts: list[dict[str, str | None]] = []
    if b.location:
        contacts.append({"text": b.location, "url": None})
    if b.email:
        contacts.append({"text": b.email, "url": f"mailto:{b.email}"})
    if b.phone:
        contacts.append({"text": b.phone, "url": None})
    if b.url:
        contacts.append({"text": re.sub(r"^https?://", "", b.url), "url": b.url})
    for p in b.profiles:
        contacts.append(
            {"text": re.sub(r"^https?://(www\.)?", "", p.url), "url": p.url}
        )

    def highlights(items: list[Any]) -> list[str]:
        return [h.text for h in items if not h.hidden]

    work = [
        {
            "title": w.position or w.name or "",
            "subtitle": w.name if w.position else None,
            "dates": _dates(w.start_date, w.end_date, w.current),
            "location": w.location,
            "link": None,
            "summary": w.summary,
            "highlights": highlights(w.highlights),
            "keywords": None,
        }
        for w in content.work
        if not w.hidden
    ]
    projects = [
        {
            "title": p.name,
            "subtitle": None,
            "dates": _dates(p.start_date, p.end_date),
            "location": None,
            "link": p.url,
            "summary": p.description,
            "highlights": highlights(p.highlights),
            "keywords": None,
        }
        for p in content.projects
        if not p.hidden
    ]
    education = [
        {
            "title": _join(e.study_type, e.area, sep=" in ") or e.institution or "",
            "subtitle": e.institution if (e.study_type or e.area) else None,
            "dates": _dates(e.start_date, e.end_date),
            "location": e.location,
            "link": None,
            "summary": e.score,
            "highlights": highlights(e.highlights),
            "keywords": None,
        }
        for e in content.education
        if not e.hidden
    ]
    groups: dict[str, list[str]] = {}
    for s in content.skills:
        if s.hidden:
            continue
        label = s.name + (f" ({s.level})" if s.level else "")
        groups.setdefault(s.category or "", []).append(label)
    skill_lines = [
        {"label": cat or None, "text": ", ".join(names)}
        for cat, names in groups.items()
    ]
    languages = [
        _join(lang.language, lang.fluency, sep=" — ")
        for lang in content.languages
        if not lang.hidden
    ]
    language_lines = (
        [{"label": None, "text": ", ".join(x for x in languages if x)}]
        if languages
        else []
    )
    name = b.name or "Curriculum Vitae"
    return {
        "title": f"{name} — CV",
        "author": name,
        "paper": paper,
        "lang": "en",
        "labels": LABELS,
        "basics": {
            "name": name,
            "label": b.label,
            "summary": b.summary,
            "contacts": contacts,
        },
        "sections": [
            {"kind": "entries", "title": LABELS["work"], "entries": work},
            {"kind": "entries", "title": LABELS["projects"], "entries": projects},
            {"kind": "entries", "title": LABELS["education"], "entries": education},
            {"kind": "lines", "title": LABELS["skills"], "lines": skill_lines},
            {"kind": "lines", "title": LABELS["languages"], "lines": language_lines},
        ],
    }


def render_pdf(content: ResumeContent) -> bytes:
    import typst

    data = render_data(content)
    try:
        pdf: bytes = typst.compile(
            str(TEMPLATE_DIR / f"{TEMPLATE}.typ"),
            root=str(TEMPLATE_DIR),
            format="pdf",
            sys_inputs={"data": json.dumps(data, ensure_ascii=False)},
            ignore_system_fonts=True,
        )
    except Exception as exc:  # typst.TypstError and friends
        raise RenderError("The PDF could not be rendered.") from exc
    verify_pdf(pdf, data)
    return pdf


def pdf_text(pdf: bytes) -> tuple[str, list[str]]:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
        links = [
            str(link.get("uri"))
            for page in doc.pages
            for link in page.hyperlinks
            if link.get("uri")
        ]
    return text, links


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def verify_pdf(pdf: bytes, data: dict[str, Any]) -> None:
    """Selectable text, reading order of the headings and links preserved."""
    text, links = pdf_text(pdf)
    squashed = _squash(text)
    expected = [data["basics"]["name"]]
    expected += [
        s["title"] for s in data["sections"] if s.get("entries") or s.get("lines")
    ]
    positions = []
    for item in expected:
        pos = squashed.find(_squash(item))
        if pos < 0:
            raise RenderError(f"Rendered PDF is missing expected text ({item!r}).")
        positions.append(pos)
    if positions[1:] != sorted(positions[1:]):
        raise RenderError("Rendered PDF sections are out of order.")
    wanted = {c["url"] for c in data["basics"]["contacts"] if c["url"]}
    missing = wanted - set(links)
    if missing:
        raise RenderError("Rendered PDF lost some links.")


def render_docx(content: ResumeContent) -> bytes:
    """Basic editable DOCX from the same data (plain styles, ATS-friendly)."""
    from docx import Document
    from docx.shared import Pt

    data = render_data(content)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.size = Pt(10.5)
    doc.add_heading(data["basics"]["name"], level=0)
    if data["basics"]["label"]:
        doc.add_paragraph(data["basics"]["label"])
    contacts = " | ".join(c["text"] for c in data["basics"]["contacts"])
    if contacts:
        doc.add_paragraph(contacts)
    if data["basics"]["summary"]:
        doc.add_heading(LABELS["summary"], level=1)
        doc.add_paragraph(data["basics"]["summary"])
    for section in data["sections"]:
        rows = section.get("entries") or section.get("lines")
        if not rows:
            continue
        doc.add_heading(section["title"], level=1)
        if section["kind"] == "entries":
            for e in rows:
                head = e["title"] + (f" — {e['subtitle']}" if e["subtitle"] else "")
                p = doc.add_paragraph()
                p.add_run(head).bold = True
                if e["dates"]:
                    p.add_run(f"    {e['dates']}")
                meta = _join(e["location"], e["link"], sep=" · ")
                if meta:
                    doc.add_paragraph(meta)
                if e["summary"]:
                    doc.add_paragraph(e["summary"])
                for h in e["highlights"]:
                    doc.add_paragraph(h, style="List Bullet")
        else:
            for line in rows:
                p = doc.add_paragraph()
                if line["label"]:
                    p.add_run(f"{line['label']}: ").bold = True
                p.add_run(line["text"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _ascii_token(value: str) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    )
    words = re.findall(r"[A-Za-z0-9]+", ascii_value)
    return "_".join(w[:1].upper() + w[1:] for w in words)[:60]


def export_filename(
    name: str | None, company: str | None, on: date, extension: str
) -> str:
    """``<Name>_CV_<Company>_<YYYY-MM-DD>.<ext>`` (ASCII only)."""
    parts = [_ascii_token(name or "") or "CV"]
    if parts[0] != "CV":
        parts.append("CV")
    company_token = _ascii_token(company or "")
    if company_token:
        parts.append(company_token)
    parts.append(on.isoformat())
    return "_".join(parts) + f".{extension}"
