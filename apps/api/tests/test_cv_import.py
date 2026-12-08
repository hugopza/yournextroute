"""CV import: parsing the fictional DOCX/PDF, review/confirm, file safety
and download authorisation."""

import io
import zipfile

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.resumes import importer, parser
from tests.cv_fixtures import EMAIL, NAME, make_docx, make_pdf
from tests.cv_helpers import DOCX_MIME, import_and_confirm, upload, user_client
from tests.helpers import browser

LIMITS = {"max_bytes": 5 * 1024 * 1024, "max_pages": 10}


@pytest.mark.parametrize("make", [make_docx, make_pdf], ids=["docx", "pdf"])
def test_parser_extracts_sections_and_items(make: object) -> None:
    assert callable(make)
    doc = importer.extract(make(), **LIMITS)
    result = parser.parse(doc.lines, doc.links)
    c = result.content
    assert result.sections_detected == [
        "summary",
        "work",
        "education",
        "projects",
        "skills",
        "languages",
    ]
    assert c.basics.name == NAME
    assert c.basics.label == "Software Developer"
    assert c.basics.email == EMAIL
    assert c.basics.location == "Exampletown, Spain"
    assert {p.network for p in c.basics.profiles} == {"LinkedIn", "GitHub"}
    assert [(w.position, w.name) for w in c.work] == [
        ("Software Developer", "Fictional Labs"),
        ("Junior Developer", "Example Corp"),
    ]
    assert c.work[0].start_date == "2022-01" and c.work[0].current is True
    assert (c.work[1].start_date, c.work[1].end_date) == ("2020-06", "2021-12")
    assert c.work[1].location == "Sampleville"
    assert len(c.work[0].highlights) == 3
    assert "PostgreSQL" in c.work[0].keywords and "FastAPI" in c.work[0].keywords
    edu = c.education[0]
    assert (edu.study_type, edu.area, edu.institution) == (
        "Bachelor's Degree",
        "Computer Engineering",
        "University of Exampleton",
    )
    assert (edu.start_date, edu.end_date) == ("2016", "2020")
    assert [p.name for p in c.projects] == ["Route Planner", "Recipe Box"]
    assert len(c.projects[0].highlights) == 2
    names = [s.name for s in c.skills]
    assert names[:4] == ["Python", "JavaScript", "TypeScript", "SQL"]
    assert len(names) == 12
    assert c.skills[0].category == "Languages"  # programming, not spoken
    assert [(lang.language, lang.fluency) for lang in c.languages] == [
        ("English", "C1"),
        ("Spanish", "Native"),
        ("Catalan", "Native"),
    ]
    assert result.warnings == []
    # Stable, unique fact ids on every item and bullet.
    ids = [w.id for w in c.work] + [h.id for w in c.work for h in w.highlights]
    assert len(ids) == len(set(ids))


def test_parser_never_fills_missing_values() -> None:
    lines = [
        importer.Line("Sam Sample"),
        importer.Line("EXPERIENCE"),
        importer.Line("Mar 2021 - Present"),
        importer.Line("Did several things.", bullet=True),
    ]
    result = parser.parse(lines)
    work = result.content.work[0]
    assert work.name is None and work.position is None
    assert "Work item 1: no employer detected." in result.warnings


def _encrypted_pdf() -> bytes:
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n",
        b"3 0 obj << /Filter /Standard /V 1 /R 2 /O <"
        + b"00" * 32
        + b"> /U <"
        + b"11" * 32
        + b"> /P -4 >> endobj\n",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)
    xref = out.tell()
    out.write(b"xref\n0 4\n0000000000 65535 f \n")
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(
        b"trailer << /Size 4 /Root 1 0 R /Encrypt 3 0 R /ID [<"
        + b"ab" * 16
        + b"> <"
        + b"ab" * 16
        + b">] >>\nstartxref\n"
        + str(xref).encode()
        + b"\n%%EOF\n"
    )
    return out.getvalue()


def _zip_bomb_docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", b"\0" * (5 * 1024 * 1024))
    return buf.getvalue()


@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        (b"", "empty"),
        (b"MZ\x90\x00 not a cv", "Only PDF and DOCX"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100, "legacy Word"),
        (make_docx(macro=True), "macros"),
        (_encrypted_pdf(), "Encrypted"),
        (
            make_pdf()
            + b"\n9999 0 obj << /S /JavaScript /JS (app.alert(1)) >> endobj\n",
            "scripts",
        ),
        (_zip_bomb_docx(), "zip bomb"),
        (b"%PDF-1.4 garbage that is not a pdf", "damaged"),
        (make_pdf(["Page"] * 600), "more than 10 pages"),
    ],
    ids=[
        "empty",
        "exe",
        "ole",
        "macro",
        "encrypted",
        "javascript",
        "zip-bomb",
        "broken",
        "too-many-pages",
    ],
)
def test_malicious_or_unsupported_files_are_rejected(
    data: bytes, fragment: str
) -> None:
    with pytest.raises(importer.RejectedFileError) as excinfo:
        importer.extract(data, **LIMITS)
    assert fragment.lower() in str(excinfo.value).lower()


def test_upload_rejections_store_nothing(app: FastAPI, owner_engine: Engine) -> None:
    client = user_client(app)
    r = upload(client, make_docx(macro=True))
    assert r.status_code == 422
    assert "macros" in r.json()["detail"]
    big = b"%PDF-1.4\n" + b"0" * (5 * 1024 * 1024 + 10)
    assert upload(client, big, "big.pdf", "application/pdf").status_code == 413
    # The declared type and name are ignored: content decides.
    r = upload(client, b"plain text", "cv.pdf", "application/pdf")
    assert r.status_code == 422
    with owner_engine.connect() as conn:
        assert conn.execute(text("select count(*) from stored_file")).scalar_one() == 0


def test_import_returns_draft_for_review_without_saving(
    app: FastAPI, owner_engine: Engine
) -> None:
    client = user_client(app)
    original = make_pdf()
    r = upload(client, original, "../../etc/My CV.pdf", "application/octet-stream")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["source_file"]["mime"] == "application/pdf"
    assert body["source_file"]["original_name"] == "My CV.pdf"
    assert body["stats"]["work"] == 2 and body["stats"]["skills"] == 12
    assert body["draft"]["basics"]["name"] == NAME
    suggested = body["suggested_profile"]
    assert [e["company"] for e in suggested["experience"]] == [
        "Fictional Labs",
        "Example Corp",
    ]
    assert all(not e["confirmed"] for e in suggested["experience"])
    assert "cannot be edited faithfully" in body["notice"]
    # Nothing but the original file was stored; the profile is untouched.
    with owner_engine.connect() as conn:
        assert conn.execute(text("select count(*) from resume")).scalar_one() == 0
        assert (
            conn.execute(text("select count(*) from profile_version")).scalar_one() == 0
        )
    profile = client.get("/api/v1/profile").json()
    assert profile["facts"]["experience"] == []
    # The original is stored byte for byte.
    download = client.get(body["source_file"]["download_url"])
    assert download.content == original
    assert body["source_file"]["size_bytes"] == len(original)


def test_confirm_without_profile_keeps_profile_untouched(app: FastAPI) -> None:
    client = user_client(app)
    result = import_and_confirm(client)
    version = result["version"]
    assert version["kind"] == "original_import"
    assert version["version_no"] == 1
    assert version["source_file_id"] is not None
    assert result["profile_version_id"] is None
    assert client.get("/api/v1/profile").json()["current_version"] is None
    resumes = client.get("/api/v1/resumes").json()
    assert [r["name"] for r in resumes] == ["Base CV"]


def test_confirm_with_profile_creates_confirmed_profile_version(app: FastAPI) -> None:
    client = user_client(app)
    result = import_and_confirm(client, apply_to_profile=True)
    assert result["profile_version_id"] is not None
    profile = client.get("/api/v1/profile").json()
    assert profile["current_version"]["origin"] == "import"
    exp = profile["facts"]["experience"]
    assert [(e["title"], e["company"]) for e in exp] == [
        ("Software Developer", "Fictional Labs"),
        ("Junior Developer", "Example Corp"),
    ]
    assert all(e["confirmed"] for e in exp)
    assert profile["facts"]["headline"] == "Software Developer"


def test_confirm_rejects_foreign_or_unknown_file(app: FastAPI) -> None:
    a, b = user_client(app), user_client(app)
    draft = upload(a, make_docx()).json()
    r = b.post(
        "/api/v1/resumes/import/confirm",
        json={
            "source_file_id": draft["source_file"]["id"],
            "name": "Stolen",
            "content": draft["draft"],
        },
    )
    assert r.status_code == 404


def test_file_download_is_authorised_and_never_inline(app: FastAPI) -> None:
    a, b = user_client(app), user_client(app)
    draft = upload(a, make_docx(), "cv.docx", DOCX_MIME).json()
    url = draft["source_file"]["download_url"]
    r = a.get(url)
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith("attachment;")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-type"].startswith(DOCX_MIME)
    assert b.get(url).status_code == 404
    assert browser(app).get(url).status_code == 401
    assert (
        a.get("/api/v1/files/00000000-0000-7000-8000-000000000000").status_code == 404
    )
