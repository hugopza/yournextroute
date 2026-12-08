"""CSV export of applications.

Spreadsheet formula injection: a cell whose first character -- after NFKC
normalisation (a full-width equals sign becomes ``=``) and after skipping
leading spaces -- is ``=``, ``+``, ``-``, ``@``, tab, CR or LF is prefixed
with a single quote so spreadsheet apps treat it as text (OWASP CSV
injection guidance). The original text is kept after the quote. Company
names, notes and job titles come from untrusted sources.
"""

import csv
import io
import unicodedata
from collections import defaultdict
from datetime import datetime

from sqlalchemy import and_, select

from app.modules.applications.models import ApplicationContact
from app.modules.applications.repo import ApplicationFilters, ApplicationRepo
from app.modules.companies.models import Contact

EXPORT_LIMIT = 10_000
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
HEADER = (
    "id",
    "company",
    "title",
    "kind",
    "status",
    "status_origin",
    "channels",
    "contacts",
    "cv_label",
    "applied_at",
    "last_human_reply_at",
    "last_activity_at",
    "follow_up_due_at",
    "job_url",
    "notes",
    "created_at",
)


def safe_cell(value: object) -> str:
    if value is None:
        return ""
    text = value.isoformat() if isinstance(value, datetime) else str(value)
    normalised = unicodedata.normalize("NFKC", text)
    if normalised.lstrip(" ").startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def _contact_names(repo: ApplicationRepo, ids: list[object]) -> dict[object, list[str]]:
    names: dict[object, list[str]] = defaultdict(list)
    if not ids:
        return names
    rows = repo.db.execute(
        select(ApplicationContact.application_id, Contact.name, Contact.email)
        .join(
            Contact,
            and_(
                Contact.id == ApplicationContact.contact_id,
                Contact.user_id == ApplicationContact.user_id,
            ),
        )
        .where(
            ApplicationContact.user_id == repo.user_id,
            ApplicationContact.application_id.in_(ids),
        )
        .order_by(ApplicationContact.created_at)
    ).all()
    for app_id, name, email in rows:
        names[app_id].append(name or email or "")
    return names


def export_csv(repo: ApplicationRepo, filters: ApplicationFilters) -> str:
    rows = repo.list_rows(filters, offset=0, limit=EXPORT_LIMIT)
    contacts = _contact_names(repo, [r.application.id for r in rows])
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(HEADER)
    for r in rows:
        a = r.application
        writer.writerow(
            [
                safe_cell(v)
                for v in (
                    a.id,
                    r.company.name,
                    a.title,
                    a.kind,
                    a.status,
                    a.status_origin,
                    ";".join(a.channels or []),
                    "; ".join(contacts.get(a.id, [])),
                    a.cv_label,
                    a.applied_at,
                    a.last_human_reply_at,
                    a.last_activity_at,
                    r.open_follow_up.due_at if r.open_follow_up else None,
                    r.job.canonical_url if r.job else None,
                    a.notes,
                    a.created_at,
                )
            ]
        )
    return out.getvalue()
