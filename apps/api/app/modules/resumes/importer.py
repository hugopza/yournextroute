"""CV file intake: content sniffing, safety checks and text extraction.

The uploaded file is untrusted data. The type is detected from the bytes
(never from the file name or the declared content type); macro-enabled,
encrypted, legacy-binary or oversized documents are rejected; DOCX is a zip,
so entry counts and the decompressed size are capped (zip bombs). Nothing in
the file is executed or followed: links are only collected as text.

PDF: pdfplumber (MIT, on pdfminer.six). DOCX: python-docx (MIT). PyMuPDF is
deliberately not used (AGPL).
"""

import io
import re
import zipfile
from dataclasses import dataclass, field

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

MAX_ZIP_ENTRIES = 1000
MAX_ZIP_UNCOMPRESSED = 40 * 1024 * 1024
MAX_ZIP_RATIO = 200
MAX_TEXT_CHARS = 200_000

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_PDF_ACTIVE = re.compile(
    rb"/(JavaScript|JS|Launch|EmbeddedFiles?|RichMedia|XFA|OpenAction\s*<<[^>]*/JS)(?![A-Za-z])"
)
_PDF_ENCRYPT = re.compile(rb"/Encrypt\s*(?:\d+\s+\d+\s+R|<<)")
_BULLET_CHARS = "•◦▪▫●○■□►▶➢➤✓✔-–—*·"


class RejectedFileError(ValueError):
    """The file is not an acceptable CV (type, size, macros, encryption...)."""


@dataclass
class Line:
    text: str
    bullet: bool = False
    heading_style: bool = False


@dataclass
class ExtractedDocument:
    mime: str
    lines: list[Line]
    links: list[str] = field(default_factory=list)
    pages: int = 1


def sniff(data: bytes) -> str:
    """MIME type from the content, or raise RejectedFileError."""
    if data.startswith(b"%PDF-"):
        return PDF_MIME
    if data.startswith(_OLE_MAGIC):
        raise RejectedFileError(
            "Encrypted or legacy Word (.doc) files are not supported; save the CV "
            "as an unprotected .docx or PDF."
        )
    if data.startswith(b"PK\x03\x04"):
        return DOCX_MIME  # confirmed by _check_docx_zip
    raise RejectedFileError("Only PDF and DOCX files are accepted.")


def _check_docx_zip(data: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise RejectedFileError("The DOCX file is damaged.") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise RejectedFileError("The DOCX file has too many parts.")
        total = 0
        names = set()
        for info in infos:
            if info.flag_bits & 0x1:
                raise RejectedFileError("Encrypted DOCX files are not supported.")
            total += info.file_size
            if (
                info.compress_size
                and info.file_size > 1024 * 1024
                and info.file_size / info.compress_size > MAX_ZIP_RATIO
            ):
                raise RejectedFileError("The DOCX file looks like a zip bomb.")
            names.add(info.filename)
        if total > MAX_ZIP_UNCOMPRESSED:
            raise RejectedFileError("The DOCX file is too large once decompressed.")
        if "[Content_Types].xml" not in names or "word/document.xml" not in names:
            raise RejectedFileError("Only PDF and DOCX files are accepted.")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise RejectedFileError("Documents with macros are not accepted.")
        types = archive.read("[Content_Types].xml")
        if b"macroEnabled" in types or b"vbaProject" in types:
            raise RejectedFileError("Documents with macros are not accepted.")


def _clean(text: str) -> str:
    # Drop control and zero-width/bidi characters (hidden-text tricks).
    text = re.sub(r"[​-‏‪-‮⁠-⁤﻿]", "", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    return re.sub(r"[ \t ]+", " ", text).strip()


def _bulletize(text: str) -> tuple[str, bool]:
    stripped = text.lstrip()
    if (
        stripped
        and stripped[0] in _BULLET_CHARS
        and (len(stripped) == 1 or stripped[1] in " \t")
    ):
        return stripped[1:].strip(), True
    if stripped and stripped[0] in "•◦▪●■►➢➤✓✔":
        return stripped[1:].strip(), True
    return text, False


def _extract_pdf(data: bytes, max_pages: int) -> ExtractedDocument:
    import pdfplumber
    from pdfminer.pdfdocument import PDFEncryptionError, PDFPasswordIncorrect
    from pdfplumber.utils.exceptions import PdfminerException

    if _PDF_ACTIVE.search(data):
        raise RejectedFileError(
            "PDFs with scripts, launch actions, forms or embedded files are not "
            "accepted."
        )
    # The trailer / xref-stream dictionary is never compressed.
    if _PDF_ENCRYPT.search(data):
        raise RejectedFileError("Encrypted PDFs are not supported.")
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except PdfminerException as exc:
        cause = exc.args[0] if exc.args else None
        if isinstance(cause, (PDFPasswordIncorrect, PDFEncryptionError)):
            raise RejectedFileError("Encrypted PDFs are not supported.") from exc
        raise RejectedFileError("The PDF file is damaged.") from exc
    except Exception as exc:  # pdfminer raises assorted errors on bad input
        raise RejectedFileError("The PDF file is damaged.") from exc
    with pdf:
        if getattr(pdf.doc, "encryption", None):
            raise RejectedFileError("Encrypted PDFs are not supported.")
        if len(pdf.pages) > max_pages:
            raise RejectedFileError(f"The CV has more than {max_pages} pages.")
        lines: list[Line] = []
        links: list[str] = []
        try:
            for page in pdf.pages:
                text = page.extract_text() or ""
                for raw in text.splitlines():
                    cleaned = _clean(raw)
                    if not cleaned:
                        continue
                    body, bullet = _bulletize(cleaned)
                    if body:
                        lines.append(Line(body, bullet=bullet))
                for link in page.hyperlinks:
                    uri = link.get("uri")
                    if isinstance(uri, str) and uri.startswith(("http", "mailto:")):
                        links.append(uri[:2000])
        except Exception as exc:  # malformed content streams
            raise RejectedFileError("The PDF file could not be read.") from exc
        pages = len(pdf.pages)
    if not lines:
        raise RejectedFileError(
            "No text found in the PDF (scanned image?). Paste or type the CV instead."
        )
    return ExtractedDocument(PDF_MIME, lines, links, pages)


def _paragraph_lines(paragraph: object, out: list[Line]) -> None:
    from docx.text.paragraph import Paragraph

    assert isinstance(paragraph, Paragraph)
    p = paragraph._p
    # Text boxes (skip the VML fallback copy of the same text box).
    for box_p in p.xpath(".//w:txbxContent//w:p"):
        if any(
            anc.tag.endswith("}Fallback") for anc in box_p.iterancestors()
        ):  # pragma: no cover - depends on the authoring tool
            continue
        text = _clean("".join(t.text or "" for t in box_p.xpath(".//w:t")))
        if text:
            body, bullet = _bulletize(text)
            out.append(
                Line(
                    body,
                    bullet=bullet
                    or box_p.pPr is not None
                    and box_p.pPr.numPr is not None,
                )
            )
    text = _clean(paragraph.text)
    if not text:
        return
    style = (paragraph.style.name if paragraph.style is not None else "") or ""
    numbered = p.pPr is not None and p.pPr.numPr is not None
    body, glyph = _bulletize(text)
    out.append(
        Line(
            body,
            bullet=glyph or numbered or "List" in style,
            heading_style=style.startswith(("Heading", "Title")),
        )
    )


def _extract_docx(data: bytes) -> ExtractedDocument:
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    _check_docx_zip(data)
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises assorted errors on bad input
        raise RejectedFileError("The DOCX file is damaged.") from exc
    lines: list[Line] = []
    for section in document.sections[:1]:
        for paragraph in section.header.paragraphs:
            _paragraph_lines(paragraph, lines)
    body = document.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            _paragraph_lines(Paragraph(child, document), lines)
        elif tag == "tbl":
            table = Table(child, document)
            for row in table.rows:
                seen: set[int] = set()
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    for paragraph in cell.paragraphs:
                        _paragraph_lines(paragraph, lines)
    links = [
        rel.target_ref[:2000]
        for rel in document.part.rels.values()
        if rel.reltype == RT.HYPERLINK
        and rel.is_external
        and rel.target_ref.startswith(("http", "mailto:"))
    ]
    deduped: list[Line] = []
    for line in lines:
        if deduped and deduped[-1].text == line.text:
            continue
        deduped.append(line)
    if not deduped:
        raise RejectedFileError("No text found in the DOCX file.")
    return ExtractedDocument(DOCX_MIME, deduped, links, 1)


def extract(data: bytes, *, max_bytes: int, max_pages: int) -> ExtractedDocument:
    if not data:
        raise RejectedFileError("The file is empty.")
    if len(data) > max_bytes:
        raise RejectedFileError(f"The file is larger than {max_bytes // 1024} KB.")
    mime = sniff(data)
    doc = _extract_pdf(data, max_pages) if mime == PDF_MIME else _extract_docx(data)
    total = 0
    kept: list[Line] = []
    for line in doc.lines:
        total += len(line.text)
        if total > MAX_TEXT_CHARS:
            break
        kept.append(line)
    doc.lines = kept
    return doc
