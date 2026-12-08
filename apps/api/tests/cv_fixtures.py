"""Fictional CV fixtures generated at test time (never a real person's CV).

"Alex Example" is invented; e-mail on the reserved ``example.test`` domain.
"""

import io
import json
import zipfile

import typst
from docx import Document

NAME = "Alex Example"
EMAIL = "alex@example.test"

HEADER = [
    NAME,
    "Software Developer",
    f"{EMAIL} | +34 600 000 000 | Exampletown, Spain",
    "linkedin.com/in/alex-example-fictional | github.com/alex-example-fictional",
]
SUMMARY = [
    "Developer building web applications with Python and React. "
    "Fictional profile used only in tests."
]
# (title line, dates line, bullets)
WORK: list[tuple[str, str, list[str]]] = [
    (
        "Software Developer — Fictional Labs",
        "Jan 2022 – Present",
        [
            "Built REST APIs with FastAPI and PostgreSQL for 3 internal teams.",
            "Maintained React front-end components with TypeScript.",
            "Set up Docker images and GitHub Actions pipelines.",
        ],
    ),
    (
        "Junior Developer — Example Corp, Sampleville",
        "Jun 2020 – Dec 2021",
        ["Wrote Django views and Celery tasks.", "Improved test coverage with pytest."],
    ),
]
EDUCATION = [
    (
        "Bachelor's Degree in Computer Engineering — University of Exampleton",
        "2016 – 2020",
    ),
]
# (header line, bullets)
PROJECTS: list[tuple[str, list[str]]] = [
    (
        "Route Planner – side project in Python and Flask",
        ["Planned routes with a graph algorithm.", "Deployed with Docker."],
    ),
    ("Recipe Box – React app with Firebase", ["Shared recipes between friends."]),
]
SKILLS = [
    "Languages: Python, JavaScript, TypeScript, SQL",
    "Frameworks: FastAPI, Django, React, Flask",
    "Tools: Docker, Git, PostgreSQL, Redis",
]
LANGUAGES = ["English (C1), Spanish (Native), Catalan (Native)"]


def _work_blocks() -> list[tuple[str, str, list[str]]]:
    return WORK


def make_docx(*, macro: bool = False) -> bytes:
    doc = Document()
    doc.add_heading(NAME, level=0)
    for line in HEADER[1:]:
        doc.add_paragraph(line)
    doc.add_heading("Summary", level=1)
    for line in SUMMARY:
        doc.add_paragraph(line)
    doc.add_heading("Work Experience", level=1)
    for title, dates, bullets in _work_blocks():
        doc.add_paragraph(title)
        doc.add_paragraph(dates)
        for b in bullets:
            doc.add_paragraph(b, style="List Bullet")
    doc.add_heading("Education", level=1)
    for title, dates in EDUCATION:
        doc.add_paragraph(title)
        doc.add_paragraph(dates)
    doc.add_heading("Projects", level=1)
    for header, bullets in PROJECTS:
        doc.add_paragraph(header)
        for b in bullets:
            doc.add_paragraph(b, style="List Bullet")
    doc.add_heading("Skills", level=1)
    for line in SKILLS:
        doc.add_paragraph(line)
    doc.add_heading("Languages", level=1)
    for line in LANGUAGES:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    data = buf.getvalue()
    if macro:
        data = _add_zip_entry(data, "word/vbaProject.bin", b"\x00fictional")
    return data


def _add_zip_entry(data: bytes, name: str, payload: bytes) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info.filename))
        dst.writestr(name, payload)
    return out.getvalue()


def cv_lines() -> list[str]:
    """The fictional CV as plain lines (bullets prefixed with '• ')."""
    lines = list(HEADER) + ["SUMMARY", *SUMMARY, "WORK EXPERIENCE"]
    for title, dates, bullets in _work_blocks():
        lines += [title, dates, *[f"• {b}" for b in bullets]]
    lines.append("EDUCATION")
    for title, dates in EDUCATION:
        lines += [title, dates]
    lines.append("PROJECTS")
    for header, bullets in PROJECTS:
        lines.append(header)
        lines += [f"• {b}" for b in bullets]
    lines += ["SKILLS", *SKILLS, "LANGUAGES", *LANGUAGES]
    return lines


_PDF_SOURCE = b"""
#set page(paper: "a4", margin: 2cm)
#set text(size: 10pt)
#let lines = json(bytes(sys.inputs.at("lines")))
#for l in lines [
  #l \\
]
"""


def make_pdf(lines: list[str] | None = None) -> bytes:
    data: bytes = typst.compile(
        _PDF_SOURCE,
        format="pdf",
        sys_inputs={"lines": json.dumps(lines or cv_lines())},
        ignore_system_fonts=True,
    )
    return data
