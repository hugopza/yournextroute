"""Message drafts: deterministic generation, CRUD and "mark used".

Sending is always manual. Marking a draft as used freezes it (DB trigger)
and locks the attached CV version, recording exactly which CV went out.
"""

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.ids import uuid7
from app.core.query import decode_offset_cursor, encode_offset_cursor
from app.modules.applications.models import Application
from app.modules.companies.models import Company, Contact
from app.modules.identity.models import User, UserSettings
from app.modules.jobs.models import Job
from app.modules.messages import templates
from app.modules.messages.models import DraftMessage
from app.modules.messages.schemas import (
    MessageCheck,
    MessageCreate,
    MessageGenerate,
    MessageOut,
    MessagePage,
    MessageUpdate,
)
from app.modules.profile.repo import ProfileRepo
from app.modules.resumes import service as resumes
from app.modules.resumes.skills import canonicalize, find_skills


class NotFoundError(LookupError):
    def __init__(self, what: str) -> None:
        super().__init__(f"{what} not found.")


class ConflictError(ValueError):
    pass


class InvalidRequestError(ValueError):
    pass


class MessageRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    def get(self, message_id: uuid.UUID, *, lock: bool = False) -> DraftMessage | None:
        stmt = select(DraftMessage).where(
            DraftMessage.user_id == self.user_id, DraftMessage.id == message_id
        )
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def application(self, application_id: uuid.UUID) -> Application | None:
        return self.db.scalar(
            select(Application).where(
                Application.user_id == self.user_id, Application.id == application_id
            )
        )

    def contact(self, contact_id: uuid.UUID) -> Contact | None:
        return self.db.scalar(
            select(Contact).where(
                Contact.user_id == self.user_id, Contact.id == contact_id
            )
        )

    def company(self, company_id: uuid.UUID) -> Company | None:
        return self.db.scalar(
            select(Company).where(
                Company.id == company_id,
                or_(
                    Company.owner_user_id.is_(None),
                    Company.owner_user_id == self.user_id,
                ),
            )
        )

    def job(self, job_id: uuid.UUID) -> Job | None:
        return self.db.scalar(
            select(Job).where(
                Job.id == job_id,
                or_(Job.owner_user_id.is_(None), Job.owner_user_id == self.user_id),
            )
        )

    def display_name(self) -> str | None:
        # Column-level grant: never select the whole user row.
        return self.db.scalar(select(User.display_name).where(User.id == self.user_id))

    def tone_prefs(self) -> dict[str, Any]:
        prefs = self.db.scalar(
            select(UserSettings.tone_prefs).where(UserSettings.user_id == self.user_id)
        )
        return dict(prefs or {})


# ------------------------------------------------------------------ outputs


def _out(m: DraftMessage) -> MessageOut:
    meta = m.meta or {}
    return MessageOut(
        id=m.id,
        channel=m.channel,  # type: ignore[arg-type]
        status=m.status,  # type: ignore[arg-type]
        subject=m.subject,
        body=m.body,
        application_id=m.application_id,
        company_id=m.company_id,
        job_id=m.job_id,
        contact_id=m.contact_id,
        attached_cv_version_id=m.attached_cv_version_id,
        origin=m.origin,  # type: ignore[arg-type]
        template_version=m.template_version,
        prompt_version=m.prompt_version,
        language=m.language,
        max_chars=meta.get("max_chars"),
        placeholders=list(meta.get("placeholders", [])),
        missing_info=list(meta.get("missing_info", [])),
        checks=[MessageCheck.model_validate(c) for c in meta.get("checks", [])],
        warnings=list(meta.get("warnings", [])),
        used_at=m.used_at,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


# ------------------------------------------------------------------ context


def _resolve(
    repo: MessageRepo,
    *,
    application_id: uuid.UUID | None,
    company_id: uuid.UUID | None,
    job_id: uuid.UUID | None,
    contact_id: uuid.UUID | None,
    attached_cv_version_id: uuid.UUID | None,
) -> tuple[Application | None, Company | None, Job | None, Contact | None]:
    application = None
    if application_id is not None:
        application = repo.application(application_id)
        if application is None:
            raise NotFoundError("Application")
        company_id = company_id or application.company_id
        job_id = job_id or application.job_id
    job = None
    if job_id is not None:
        job = repo.job(job_id)
        if job is None:
            raise NotFoundError("Job")
        company_id = company_id or job.company_id
    company = None
    if company_id is not None:
        company = repo.company(company_id)
        if company is None:
            raise NotFoundError("Company")
    contact = None
    if contact_id is not None:
        contact = repo.contact(contact_id)
        if contact is None:
            raise NotFoundError("Contact")
    if attached_cv_version_id is not None:
        try:
            resumes.get_version(
                resumes.ResumeRepo(repo.db, repo.user_id), attached_cv_version_id
            )
        except resumes.NotFoundError as exc:
            raise NotFoundError("Resume version") from exc
    return application, company, job, contact


def _confirmed(items: Any) -> list[dict[str, Any]]:
    return [i for i in items or [] if isinstance(i, dict) and i.get("confirmed", True)]


def _context(
    repo: MessageRepo,
    *,
    application: Application | None,
    company: Company | None,
    job: Job | None,
    contact: Contact | None,
    attached: bool,
    verified_detail: str | None,
    max_chars: int,
) -> templates.MessageContext:
    profile = ProfileRepo(repo.db, repo.user_id).get()
    facts: dict[str, Any] = dict(profile.facts) if profile is not None else {}
    experience = _confirmed(facts.get("experience"))
    current = next((e for e in experience if e.get("current")), None) or (
        experience[0] if experience else None
    )
    skills = [s["name"] for s in _confirmed(facts.get("skills")) if s.get("name")]
    job_skills = (
        find_skills(f"{job.title} {job.description_text or ''}") if job else set()
    )
    matched = [s for s in skills if canonicalize(s) in job_skills]
    ordered_skills = matched + [s for s in skills if s not in matched]
    education = _confirmed(facts.get("education"))
    edu = education[0] if education else None
    return templates.MessageContext(
        sender_name=repo.display_name(),
        headline=facts.get("headline"),
        current_title=current.get("title") if current else None,
        current_company=current.get("company")
        if current and current.get("current")
        else None,
        skills=ordered_skills,
        matched_skills=matched,
        degree=edu.get("degree") if edu else None,
        field_of_study=edu.get("field_of_study") if edu else None,
        institution=edu.get("institution") if edu else None,
        project_names=[
            p["name"] for p in _confirmed(facts.get("projects")) if p.get("name")
        ],
        experience=[
            (e["title"], e["company"], list(e.get("highlights") or []))
            for e in experience
            if e.get("title") and e.get("company")
        ],
        company_name=company.name if company else None,
        verified_detail=verified_detail,
        job_title=(job.title if job else None)
        or (application.title if application else None),
        recipient_name=contact.name if contact and contact.kind == "person" else None,
        attached_cv=attached,
        sent_on=application.applied_at.date()
        if application and application.applied_at
        else None,
        invite_max_chars=max_chars,
    )


def _invite_limit(repo: MessageRepo, requested: int | None) -> int:
    if requested is not None:
        return requested
    pref = repo.tone_prefs().get("linkedin_invite_max_chars")
    if isinstance(pref, int) and 50 <= pref <= templates.INVITE_HARD_MAX:
        return pref
    return templates.INVITE_DEFAULT_MAX


def _check_channel_rules(channel: str, subject: str | None, attached: bool) -> None:
    if subject is not None and channel not in ("email", "follow_up"):
        raise InvalidRequestError("Only emails and follow-ups have a subject.")
    if attached and channel == "linkedin_invite":
        raise InvalidRequestError("A LinkedIn invitation cannot carry an attachment.")


# --------------------------------------------------------------- use cases


def generate(repo: MessageRepo, body: MessageGenerate) -> MessageOut:
    attached = body.attached_cv_version_id is not None
    _check_channel_rules(body.channel, None, attached)
    application, company, job, contact = _resolve(
        repo,
        application_id=body.application_id,
        company_id=body.company_id,
        job_id=body.job_id,
        contact_id=body.contact_id,
        attached_cv_version_id=body.attached_cv_version_id,
    )
    max_chars = _invite_limit(repo, body.max_chars)
    ctx = _context(
        repo,
        application=application,
        company=company,
        job=job,
        contact=contact,
        attached=attached,
        verified_detail=body.verified_detail,
        max_chars=max_chars,
    )
    draft = templates.GENERATORS[body.channel](ctx)
    warnings = list(draft.warnings)
    language = body.language or repo.tone_prefs().get("language") or "en"
    if language != "en":
        warnings.append(
            f"Templates exist only in English for now (requested: {language})."
        )
    message = DraftMessage(
        id=uuid7(),
        user_id=repo.user_id,
        application_id=application.id if application else None,
        company_id=company.id if company else None,
        job_id=job.id if job else None,
        contact_id=contact.id if contact else None,
        channel=body.channel,
        subject=draft.subject[:300] if draft.subject else None,
        body=draft.body,
        attached_cv_version_id=body.attached_cv_version_id,
        origin="template",
        template_version=templates.TEMPLATE_VERSION,
        prompt_version=None,
        language="en",
        status="draft",
        meta={
            "max_chars": max_chars if body.channel == "linkedin_invite" else None,
            "placeholders": draft.placeholders,
            "missing_info": draft.missing_info,
            "checks": [c.__dict__ for c in draft.checks],
            "warnings": warnings,
            "verified_detail_provided": body.verified_detail is not None,
        },
    )
    repo.db.add(message)
    repo.db.flush()
    repo.db.refresh(message)
    return _out(message)


def _apply_checks(message: DraftMessage, max_chars: int) -> None:
    checks = templates.recheck(
        message.channel,
        message.subject,
        message.body,
        message.attached_cv_version_id is not None,
        max_chars,
    )
    hard = {c.rule: c for c in checks}
    if not hard["attached_cv"].ok:
        raise InvalidRequestError(
            "The text mentions an attached CV but no CV version is attached. "
            "Attach one or remove the sentence."
        )
    if "invite_chars" in hard and not hard["invite_chars"].ok:
        raise InvalidRequestError(
            f"The invitation is too long: {hard['invite_chars'].detail}"
        )
    meta = dict(message.meta or {})
    meta["checks"] = [c.__dict__ for c in checks]
    meta["placeholders"] = sorted(
        set(
            templates.PLACEHOLDER_RE.findall(
                message.body + "\n" + (message.subject or "")
            )
        )
    )
    meta["max_chars"] = max_chars if message.channel == "linkedin_invite" else None
    message.meta = meta


def create(repo: MessageRepo, body: MessageCreate) -> MessageOut:
    attached = body.attached_cv_version_id is not None
    _check_channel_rules(body.channel, body.subject, attached)
    application, company, job, contact = _resolve(
        repo,
        application_id=body.application_id,
        company_id=body.company_id,
        job_id=body.job_id,
        contact_id=body.contact_id,
        attached_cv_version_id=body.attached_cv_version_id,
    )
    message = DraftMessage(
        id=uuid7(),
        user_id=repo.user_id,
        application_id=application.id if application else None,
        company_id=company.id if company else None,
        job_id=job.id if job else None,
        contact_id=contact.id if contact else None,
        channel=body.channel,
        subject=body.subject,
        body=body.body,
        attached_cv_version_id=body.attached_cv_version_id,
        origin="manual",
        language="en",
        status="draft",
        meta={"missing_info": [], "warnings": []},
    )
    _apply_checks(message, _invite_limit(repo, body.max_chars))
    repo.db.add(message)
    repo.db.flush()
    repo.db.refresh(message)
    return _out(message)


def get(repo: MessageRepo, message_id: uuid.UUID) -> MessageOut:
    message = repo.get(message_id)
    if message is None:
        raise NotFoundError("Message")
    return _out(message)


def list_messages(
    repo: MessageRepo,
    *,
    application_id: uuid.UUID | None,
    company_id: uuid.UUID | None,
    status: str | None,
    channel: str | None,
    cursor: str | None,
    limit: int,
) -> MessagePage:
    offset = decode_offset_cursor(cursor)
    stmt = select(DraftMessage).where(DraftMessage.user_id == repo.user_id)
    if application_id is not None:
        stmt = stmt.where(DraftMessage.application_id == application_id)
    if company_id is not None:
        stmt = stmt.where(DraftMessage.company_id == company_id)
    if status is not None:
        stmt = stmt.where(DraftMessage.status == status)
    if channel is not None:
        stmt = stmt.where(DraftMessage.channel == channel)
    rows = repo.db.scalars(
        stmt.order_by(DraftMessage.created_at.desc(), DraftMessage.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return MessagePage(
        items=[_out(m) for m in rows[:limit]],
        next_cursor=encode_offset_cursor(offset + limit) if len(rows) > limit else None,
    )


def _editable(repo: MessageRepo, message_id: uuid.UUID) -> DraftMessage:
    message = repo.get(message_id, lock=True)
    if message is None:
        raise NotFoundError("Message")
    if message.status == "used":
        raise ConflictError(
            "This message was already used; create a new draft instead."
        )
    return message


def update(repo: MessageRepo, message_id: uuid.UUID, body: MessageUpdate) -> MessageOut:
    message = _editable(repo, message_id)
    fields = body.model_fields_set
    if "subject" in fields:
        _check_channel_rules(message.channel, body.subject, False)
        message.subject = body.subject
    if "body" in fields:
        if body.body is None:
            raise InvalidRequestError("The body cannot be empty.")
        message.body = body.body
    if "contact_id" in fields:
        if body.contact_id is not None and repo.contact(body.contact_id) is None:
            raise NotFoundError("Contact")
        message.contact_id = body.contact_id
    if "attached_cv_version_id" in fields:
        if body.attached_cv_version_id is not None:
            _check_channel_rules(message.channel, None, True)
            _resolve(
                repo,
                application_id=None,
                company_id=None,
                job_id=None,
                contact_id=None,
                attached_cv_version_id=body.attached_cv_version_id,
            )
        message.attached_cv_version_id = body.attached_cv_version_id
    max_chars = (message.meta or {}).get("max_chars") or _invite_limit(repo, None)
    _apply_checks(message, int(max_chars))
    message.updated_at = utcnow()
    repo.db.flush()
    return _out(message)


def delete(repo: MessageRepo, message_id: uuid.UUID) -> None:
    message = _editable(repo, message_id)
    repo.db.delete(message)
    repo.db.flush()


def mark_used(repo: MessageRepo, message_id: uuid.UUID) -> MessageOut:
    """Record that the user sent this message (manually). Freezes the draft
    and locks the attached CV version."""
    message = _editable(repo, message_id)
    if message.attached_cv_version_id is not None:
        resumes.lock_version(repo.db, repo.user_id, message.attached_cv_version_id)
    message.status = "used"
    message.used_at = utcnow()
    message.updated_at = message.used_at
    repo.db.flush()
    return _out(message)
