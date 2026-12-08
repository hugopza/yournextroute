"""Résumé use cases: import (review then confirm), versions, tailoring,
diff, restore and export. All queries are bound to one user (RLS underneath).

Versions are immutable: every change -- manual edit, accepted tailoring,
restore -- appends a new ``resume_version``. ``lock_version`` marks a version
as sent (``locked_at``); the database refuses any later change to it.
"""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.ids import uuid7
from app.core.storage import FileStorage
from app.modules.companies.models import Company
from app.modules.files import service as files
from app.modules.files.models import StoredFile
from app.modules.jobs.models import Job
from app.modules.profile import service as profile_service
from app.modules.profile.repo import ProfileRepo
from app.modules.profile.schemas import ProfileFacts, ProfilePreferences, ProfileUpdate
from app.modules.resumes import diff as diffing
from app.modules.resumes import importer, parser, render, tailoring
from app.modules.resumes.cv_schema import ResumeContent, content_hash, new_id
from app.modules.resumes.models import (
    Resume,
    ResumeExport,
    ResumeTailoring,
    ResumeVersion,
)
from app.modules.resumes.schemas import (
    ExportOut,
    ImportConfirm,
    ImportConfirmed,
    ImportDraft,
    ImportStats,
    PatchDecision,
    ResumeCreate,
    ResumeDetail,
    ResumeOut,
    ResumeUpdate,
    ResumeVersionOut,
    ResumeVersionSummary,
    TailoringCreate,
    TailoringOut,
    UnparsedSection,
    UserPatchCreate,
    VersionEdit,
)
from app.modules.resumes.tailoring import Keyword, Patch, PatchValidation

IMPORT_NOTICE = (
    "The original file is stored unchanged. Its layout cannot be edited "
    "faithfully, so the CV is rebuilt in an ATS-friendly template from the "
    "structured content below. Review every field: nothing is saved to your "
    "profile until you confirm."
)


class NotFoundError(LookupError):
    def __init__(self, what: str) -> None:
        super().__init__(f"{what} not found.")


class ConflictError(ValueError):
    """409."""


class InvalidRequestError(ValueError):
    """422."""


class ResumeRepo:
    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.db = db
        self.user_id = user_id

    def resume(self, resume_id: uuid.UUID, *, lock: bool = False) -> Resume | None:
        stmt = select(Resume).where(
            Resume.user_id == self.user_id, Resume.id == resume_id
        )
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def resumes(self) -> Sequence[Resume]:
        return self.db.scalars(
            select(Resume)
            .where(Resume.user_id == self.user_id)
            .order_by(Resume.updated_at.desc(), Resume.id)
        ).all()

    def version(
        self, version_id: uuid.UUID, *, lock: bool = False
    ) -> ResumeVersion | None:
        stmt = select(ResumeVersion).where(
            ResumeVersion.user_id == self.user_id, ResumeVersion.id == version_id
        )
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def versions(self, resume_id: uuid.UUID) -> Sequence[ResumeVersion]:
        return self.db.scalars(
            select(ResumeVersion)
            .where(
                ResumeVersion.user_id == self.user_id,
                ResumeVersion.resume_id == resume_id,
            )
            .order_by(ResumeVersion.version_no.desc())
        ).all()

    def latest(self, resume_id: uuid.UUID) -> ResumeVersion | None:
        return self.db.scalar(
            select(ResumeVersion)
            .where(
                ResumeVersion.user_id == self.user_id,
                ResumeVersion.resume_id == resume_id,
            )
            .order_by(ResumeVersion.version_no.desc())
            .limit(1)
        )

    def count_versions(self, resume_id: uuid.UUID) -> int:
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(ResumeVersion)
                .where(
                    ResumeVersion.user_id == self.user_id,
                    ResumeVersion.resume_id == resume_id,
                )
            )
            or 0
        )

    def tailoring(
        self, tailoring_id: uuid.UUID, *, lock: bool = False
    ) -> ResumeTailoring | None:
        stmt = select(ResumeTailoring).where(
            ResumeTailoring.user_id == self.user_id, ResumeTailoring.id == tailoring_id
        )
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def tailorings(
        self, base_version_id: uuid.UUID | None
    ) -> Sequence[ResumeTailoring]:
        stmt = select(ResumeTailoring).where(ResumeTailoring.user_id == self.user_id)
        if base_version_id is not None:
            stmt = stmt.where(ResumeTailoring.base_version_id == base_version_id)
        return self.db.scalars(
            stmt.order_by(ResumeTailoring.created_at.desc()).limit(100)
        ).all()

    def visible_job(self, job_id: uuid.UUID) -> Job | None:
        return self.db.scalar(
            select(Job).where(
                Job.id == job_id,
                or_(Job.owner_user_id.is_(None), Job.owner_user_id == self.user_id),
            )
        )

    def visible_company(self, company_id: uuid.UUID) -> Company | None:
        return self.db.scalar(
            select(Company).where(
                Company.id == company_id,
                or_(
                    Company.owner_user_id.is_(None),
                    Company.owner_user_id == self.user_id,
                ),
            )
        )

    def exports(self, version_id: uuid.UUID) -> list[tuple[ResumeExport, StoredFile]]:
        rows = self.db.execute(
            select(ResumeExport, StoredFile)
            .join(
                StoredFile,
                (StoredFile.id == ResumeExport.file_id)
                & (StoredFile.user_id == ResumeExport.user_id),
            )
            .where(
                ResumeExport.user_id == self.user_id,
                ResumeExport.resume_version_id == version_id,
            )
            .order_by(ResumeExport.created_at.desc())
        ).all()
        return [(r[0], r[1]) for r in rows]


# ------------------------------------------------------------------ outputs


def _summary(v: ResumeVersion) -> ResumeVersionSummary:
    return ResumeVersionSummary.model_validate(v)


def version_out(v: ResumeVersion) -> ResumeVersionOut:
    return ResumeVersionOut(
        **_summary(v).model_dump(), content=ResumeContent.model_validate(v.content)
    )


def _resume_out(repo: ResumeRepo, r: Resume) -> ResumeOut:
    latest = repo.latest(r.id)
    return ResumeOut(
        id=r.id,
        name=r.name,
        is_base=r.is_base,
        created_at=r.created_at,
        updated_at=r.updated_at,
        latest_version=_summary(latest) if latest else None,
        versions_count=repo.count_versions(r.id),
    )


def list_resumes(repo: ResumeRepo) -> list[ResumeOut]:
    return [_resume_out(repo, r) for r in repo.resumes()]


def get_resume(repo: ResumeRepo, resume_id: uuid.UUID) -> ResumeDetail:
    r = repo.resume(resume_id)
    if r is None:
        raise NotFoundError("Resume")
    return ResumeDetail(
        **_resume_out(repo, r).model_dump(),
        versions=[_summary(v) for v in repo.versions(r.id)],
    )


def get_version(repo: ResumeRepo, version_id: uuid.UUID) -> ResumeVersionOut:
    v = repo.version(version_id)
    if v is None:
        raise NotFoundError("Resume version")
    return version_out(v)


# ---------------------------------------------------------------- versions


def _append_version(
    repo: ResumeRepo,
    resume: Resume,
    *,
    kind: str,
    content: ResumeContent,
    parent_id: uuid.UUID | None = None,
    source_file_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    change_notes: dict[str, Any] | None = None,
) -> ResumeVersion:
    locked = repo.resume(resume.id, lock=True)  # serialises version_no
    assert locked is not None
    version_no = (
        repo.db.scalar(
            select(func.max(ResumeVersion.version_no)).where(
                ResumeVersion.user_id == repo.user_id,
                ResumeVersion.resume_id == resume.id,
            )
        )
        or 0
    ) + 1
    version = ResumeVersion(
        id=uuid7(),
        user_id=repo.user_id,
        resume_id=resume.id,
        version_no=version_no,
        parent_version_id=parent_id,
        kind=kind,
        content=content.model_dump(mode="json"),
        content_hash=content_hash(content),
        source_file_id=source_file_id,
        job_id=job_id,
        company_id=company_id,
        change_notes=change_notes or {},
    )
    repo.db.add(version)
    locked.updated_at = utcnow()
    repo.db.flush()
    repo.db.refresh(version)
    return version


def _new_resume(repo: ResumeRepo, name: str, is_base: bool) -> Resume:
    resume = Resume(id=uuid7(), user_id=repo.user_id, name=name, is_base=is_base)
    repo.db.add(resume)
    repo.db.flush()
    repo.db.refresh(resume)
    return resume


def create_resume(repo: ResumeRepo, body: ResumeCreate) -> ResumeDetail:
    resume = _new_resume(repo, body.name, body.is_base)
    _append_version(repo, resume, kind="manual", content=body.content)
    return get_resume(repo, resume.id)


def update_resume(
    repo: ResumeRepo, resume_id: uuid.UUID, body: ResumeUpdate
) -> ResumeDetail:
    resume = repo.resume(resume_id, lock=True)
    if resume is None:
        raise NotFoundError("Resume")
    if body.name is not None:
        resume.name = body.name
    if body.is_base is not None:
        resume.is_base = body.is_base
    resume.updated_at = utcnow()
    repo.db.flush()
    return get_resume(repo, resume_id)


def edit_version(
    repo: ResumeRepo, version_id: uuid.UUID, body: VersionEdit
) -> ResumeVersionOut:
    """New ``manual`` version from ``version_id`` (which stays unchanged,
    locked or not). Identical content returns the source version."""
    source = repo.version(version_id)
    if source is None:
        raise NotFoundError("Resume version")
    if content_hash(body.content) == source.content_hash:
        return version_out(source)
    resume = repo.resume(source.resume_id)
    assert resume is not None
    notes: dict[str, Any] = {"edited_from": str(source.id)}
    if body.note:
        notes["note"] = body.note
    version = _append_version(
        repo,
        resume,
        kind="manual",
        content=body.content,
        parent_id=source.id,
        job_id=source.job_id,
        company_id=source.company_id,
        change_notes=notes,
    )
    return version_out(version)


def restore_version(repo: ResumeRepo, version_id: uuid.UUID) -> ResumeVersionOut:
    """Make an older version current again by copying it into a new version."""
    source = repo.version(version_id)
    if source is None:
        raise NotFoundError("Resume version")
    resume = repo.resume(source.resume_id)
    assert resume is not None
    head = repo.latest(resume.id)
    assert head is not None
    if head.content_hash == source.content_hash:
        return version_out(head)
    version = _append_version(
        repo,
        resume,
        kind="manual",
        content=ResumeContent.model_validate(source.content),
        parent_id=head.id,
        job_id=source.job_id,
        company_id=source.company_id,
        change_notes={
            "restored_from": str(source.id),
            "restored_version_no": source.version_no,
        },
    )
    return version_out(version)


def lock_version(
    db: Session, user_id: uuid.UUID, version_id: uuid.UUID
) -> ResumeVersion:
    """Record that this version was sent: ``locked_at`` is set once and the
    row can never change afterwards (DB trigger). Idempotent."""
    repo = ResumeRepo(db, user_id)
    version = repo.version(version_id, lock=True)
    if version is None:
        raise NotFoundError("Resume version")
    if version.locked_at is None:
        version.locked_at = utcnow()
        db.flush()
    return version


def version_label(db: Session, user_id: uuid.UUID, version_id: uuid.UUID) -> str:
    repo = ResumeRepo(db, user_id)
    version = repo.version(version_id)
    if version is None:
        raise NotFoundError("Resume version")
    resume = repo.resume(version.resume_id)
    name = resume.name if resume is not None else "CV"
    return f"{name} v{version.version_no}"[:300]


def diff_versions(
    repo: ResumeRepo, version_id: uuid.UUID, against: uuid.UUID | None
) -> diffing.ContentDiff:
    """``against`` defaults to the parent version (else the version itself)."""
    after = repo.version(version_id)
    if after is None:
        raise NotFoundError("Resume version")
    before_id = against or after.parent_version_id or after.id
    before = repo.version(before_id)
    if before is None:
        raise NotFoundError("Resume version")
    return diffing.diff(
        ResumeContent.model_validate(before.content),
        ResumeContent.model_validate(after.content),
    )


# ------------------------------------------------------------------ import


def _derive_profile(
    content: ResumeContent, *, confirmed: bool
) -> tuple[ProfileFacts, list[str]]:
    warnings: list[str] = []

    def cut(value: str | None, n: int = 200) -> str | None:
        return value[:n] if value else None

    experience = []
    for i, w in enumerate(content.work, 1):
        if not w.name or not w.position:
            warnings.append(
                f"Work item {i} needs both a job title and an employer to be added to "
                "the profile; it was left out."
            )
            continue
        experience.append(
            {
                "confirmed": confirmed,
                "title": cut(w.position),
                "company": cut(w.name),
                "location": cut(w.location),
                "start_date": w.start_date,
                "end_date": w.end_date,
                "current": w.current,
                "description": w.summary,
                "highlights": [h.text for h in w.highlights if not h.hidden],
                "skills": [cut(k) for k in w.keywords],
            }
        )
    education = []
    for i, e in enumerate(content.education, 1):
        if not e.institution:
            warnings.append(f"Education item {i} has no institution; it was left out.")
            continue
        education.append(
            {
                "confirmed": confirmed,
                "institution": cut(e.institution),
                "degree": cut(e.study_type),
                "field_of_study": cut(e.area),
                "start_date": e.start_date,
                "end_date": e.end_date,
                "description": " ".join(h.text for h in e.highlights)[:10_000] or None,
            }
        )
    projects = [
        {
            "confirmed": confirmed,
            "name": cut(p.name),
            "url": p.url,
            "start_date": p.start_date,
            "end_date": p.end_date,
            "description": " ".join(
                x for x in [p.description, *[h.text for h in p.highlights]] if x
            )[:10_000]
            or None,
            "skills": [cut(k) for k in p.keywords],
        }
        for p in content.projects
    ]
    facts = ProfileFacts.model_validate(
        {
            "headline": content.basics.label[:300] if content.basics.label else None,
            "summary": content.basics.summary,
            "experience": experience,
            "education": education,
            "projects": projects,
            "languages": [
                {
                    "confirmed": confirmed,
                    "language": cut(lang.language),
                    "level": cut(lang.fluency, 50),
                }
                for lang in content.languages
            ],
            "skills": [
                {"confirmed": confirmed, "name": cut(s.name), "level": cut(s.level, 50)}
                for s in content.skills
            ],
        }
    )
    return facts, warnings


def import_file(
    repo: ResumeRepo,
    storage: FileStorage,
    *,
    data: bytes,
    filename: str,
    max_bytes: int,
    max_pages: int,
) -> ImportDraft:
    """Store the original untouched and return a parsed draft for review."""
    try:
        extracted = importer.extract(data, max_bytes=max_bytes, max_pages=max_pages)
    except importer.RejectedFileError as exc:
        raise InvalidRequestError(str(exc)) from exc
    result = parser.parse(extracted.lines, extracted.links)
    extension = "pdf" if extracted.mime == importer.PDF_MIME else "docx"
    name = files.safe_filename(filename, default=f"cv.{extension}")
    if not name.lower().endswith(f".{extension}"):
        name = f"{name.rsplit('.', 1)[0]}.{extension}"
    stored = files.store(
        repo.db,
        storage,
        user_id=repo.user_id,
        kind="cv_upload",
        data=data,
        original_name=name,
        mime=extracted.mime,
    )
    suggested, profile_warnings = _derive_profile(result.content, confirmed=False)
    c = result.content
    return ImportDraft(
        source_file=files.to_out(stored),
        draft=c,
        suggested_profile=suggested,
        sections_detected=result.sections_detected,
        unparsed_sections=[UnparsedSection(**u) for u in result.unparsed_sections],
        warnings=result.warnings + profile_warnings,
        stats=ImportStats(
            lines=len(extracted.lines),
            pages=extracted.pages,
            work=len(c.work),
            education=len(c.education),
            projects=len(c.projects),
            skills=len(c.skills),
            languages=len(c.languages),
        ),
        notice=IMPORT_NOTICE,
    )


def confirm_import(repo: ResumeRepo, body: ImportConfirm) -> ImportConfirmed:
    try:
        stored = files.get(repo.db, repo.user_id, body.source_file_id)
    except files.FileNotFoundInStoreError as exc:
        raise NotFoundError("File") from exc
    if stored.kind != "cv_upload":
        raise InvalidRequestError("The file is not an uploaded CV.")
    profile_version_id: uuid.UUID | None = None
    profile_warnings: list[str] = []
    if body.apply_to_profile:
        if body.profile_facts is not None:
            facts = body.profile_facts.model_copy(deep=True)
        else:
            facts, profile_warnings = _derive_profile(body.content, confirmed=True)
        # The user reviewed and confirmed these facts.
        for section in ("experience", "education", "projects", "languages", "skills"):
            for item in getattr(facts, section):
                item.confirmed = True
        profile_repo = ProfileRepo(repo.db, repo.user_id)
        current = profile_service.get_profile(profile_repo)
        out = profile_service.update_profile(
            profile_repo,
            ProfileUpdate(
                facts=facts,
                preferences=ProfilePreferences.model_validate(
                    current.preferences.model_dump()
                ),
            ),
            origin="import",
        )
        profile_version_id = out.current_version.id if out.current_version else None
    resume = _new_resume(repo, body.name, True)
    version = _append_version(
        repo,
        resume,
        kind="original_import",
        content=body.content,
        source_file_id=stored.id,
        change_notes={"source_file_sha256": stored.sha256},
    )
    return ImportConfirmed(
        resume=_resume_out(repo, resume),
        version=version_out(version),
        profile_version_id=profile_version_id,
        profile_warnings=profile_warnings,
    )


# --------------------------------------------------------------- tailoring


def _target(
    repo: ResumeRepo, job_id: uuid.UUID | None, company_id: uuid.UUID | None
) -> tuple[tailoring.TargetText, uuid.UUID | None, uuid.UUID | None]:
    if job_id is not None:
        job = repo.visible_job(job_id)
        if job is None:
            raise NotFoundError("Job")
        text = " \n".join(
            x
            for x in (
                job.title,
                job.description_text
                or (
                    job.description_html_safe and _strip_html(job.description_html_safe)
                ),
                job.department,
            )
            if x
        )
        return (
            tailoring.TargetText(text=text, label="the job"),
            job.id,
            job.company_id,
        )
    if company_id is not None:
        company = repo.visible_company(company_id)
        if company is None:
            raise NotFoundError("Company")
        text = " \n".join(
            [company.name, company.description or "", company.sector or ""]
            + [str(t) for t in company.tech_tags or []]
        )
        return tailoring.TargetText(text=text, label="the company"), None, company.id
    raise InvalidRequestError("Pass job_id or company_id.")


def _strip_html(value: str) -> str:
    import re

    return re.sub(r"<[^>]+>", " ", value)


def _profile_facts(repo: ResumeRepo) -> dict[str, Any]:
    profile = ProfileRepo(repo.db, repo.user_id).get()
    return dict(profile.facts) if profile is not None else {}


def _tailoring_out(t: ResumeTailoring) -> TailoringOut:
    return TailoringOut(
        id=t.id,
        base_version_id=t.base_version_id,
        job_id=t.job_id,
        company_id=t.company_id,
        status=t.status,  # type: ignore[arg-type]
        engine=t.engine,
        keywords=[Keyword.model_validate(k) for k in t.keywords],
        patches=[Patch.model_validate(p) for p in t.patches],
        result_version_id=t.result_version_id,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def create_tailoring(repo: ResumeRepo, body: TailoringCreate) -> TailoringOut:
    base = repo.version(body.base_version_id)
    if base is None:
        raise NotFoundError("Resume version")
    target, job_id, company_id = _target(repo, body.job_id, body.company_id)
    content = ResumeContent.model_validate(base.content)
    corpus = tailoring.corpus_for(content, _profile_facts(repo))
    keywords, patches = tailoring.propose(content, target, corpus)
    row = ResumeTailoring(
        id=uuid7(),
        user_id=repo.user_id,
        base_version_id=base.id,
        job_id=job_id,
        company_id=company_id,
        status="open",
        engine=tailoring.ENGINE,
        keywords=[k.model_dump() for k in keywords],
        patches=[p.model_dump(mode="json") for p in patches],
    )
    repo.db.add(row)
    repo.db.flush()
    repo.db.refresh(row)
    return _tailoring_out(row)


def get_tailoring(repo: ResumeRepo, tailoring_id: uuid.UUID) -> TailoringOut:
    t = repo.tailoring(tailoring_id)
    if t is None:
        raise NotFoundError("Tailoring")
    return _tailoring_out(t)


def list_tailorings(
    repo: ResumeRepo, base_version_id: uuid.UUID | None
) -> list[TailoringOut]:
    return [_tailoring_out(t) for t in repo.tailorings(base_version_id)]


def _open_tailoring(
    repo: ResumeRepo, tailoring_id: uuid.UUID
) -> tuple[ResumeTailoring, ResumeContent]:
    t = repo.tailoring(tailoring_id, lock=True)
    if t is None:
        raise NotFoundError("Tailoring")
    if t.status != "open":
        raise ConflictError(f"This suggestion is {t.status}; create a new one.")
    base = repo.version(t.base_version_id)
    assert base is not None
    return t, ResumeContent.model_validate(base.content)


def add_user_patch(
    repo: ResumeRepo, tailoring_id: uuid.UUID, body: UserPatchCreate
) -> TailoringOut:
    """A user-written change; validated like any other (a rejected one is
    kept with its issues so the UI can show why)."""
    t, content = _open_tailoring(repo, tailoring_id)
    patch = Patch(
        id=new_id("pt"),
        op=body.op,
        section=body.section,
        parent_id=body.parent_id,
        target_id=body.target_id,
        order=body.order,
        field=body.field,
        new_text=body.new_text,
        reason=body.reason or "Written by you.",
        origin="user",
        validation=PatchValidation(ok=True),
    )
    corpus = tailoring.corpus_for(content, _profile_facts(repo))
    patch.validation = tailoring.validate_patch(content, patch, corpus)
    if patch.op == "rewrite":
        patch.before_text = tailoring.before_text(content, patch)
    t.patches = [*t.patches, patch.model_dump(mode="json")]
    t.updated_at = utcnow()
    repo.db.flush()
    return _tailoring_out(t)


def decide_patch(
    repo: ResumeRepo, tailoring_id: uuid.UUID, patch_id: str, body: PatchDecision
) -> TailoringOut:
    t, _ = _open_tailoring(repo, tailoring_id)
    patches = [Patch.model_validate(p) for p in t.patches]
    for patch in patches:
        if patch.id == patch_id:
            if body.decision == "accepted" and not patch.validation.ok:
                raise InvalidRequestError(
                    "This change failed validation and cannot be accepted: "
                    + " ".join(patch.validation.issues)
                )
            patch.status = body.decision
            break
    else:
        raise NotFoundError("Patch")
    t.patches = [p.model_dump(mode="json") for p in patches]
    t.updated_at = utcnow()
    repo.db.flush()
    return _tailoring_out(t)


def materialise(repo: ResumeRepo, tailoring_id: uuid.UUID) -> ResumeVersionOut:
    """Apply the accepted patches to the base version -> new ``tailored``
    version. Patches are re-validated against the (immutable) base."""
    t, content = _open_tailoring(repo, tailoring_id)
    patches = [Patch.model_validate(p) for p in t.patches]
    corpus = tailoring.corpus_for(content, _profile_facts(repo))
    accepted = [p for p in patches if p.status == "accepted"]
    if not accepted:
        raise InvalidRequestError("Accept at least one change first.")
    for patch in accepted:
        if not tailoring.validate_patch(content, patch, corpus).ok:
            raise InvalidRequestError(f"Change {patch.id} no longer validates.")
    result = tailoring.apply_patches(content, accepted)
    base = repo.version(t.base_version_id)
    assert base is not None
    resume = repo.resume(base.resume_id)
    assert resume is not None
    version = _append_version(
        repo,
        resume,
        kind="tailored",
        content=result,
        parent_id=base.id,
        job_id=t.job_id,
        company_id=t.company_id,
        change_notes={
            "tailoring_id": str(t.id),
            "engine": t.engine,
            "accepted": [
                {
                    "id": p.id,
                    "op": p.op,
                    "section": p.section,
                    "reason": p.reason,
                    "origin": p.origin,
                }
                for p in accepted
            ],
            "rejected": [
                {
                    "id": p.id,
                    "op": p.op,
                    "section": p.section,
                    "reason": p.reason,
                    "origin": p.origin,
                }
                for p in patches
                if p.status == "rejected"
            ],
        },
    )
    t.status = "materialised"
    t.result_version_id = version.id
    t.updated_at = utcnow()
    repo.db.flush()
    return version_out(version)


def discard_tailoring(repo: ResumeRepo, tailoring_id: uuid.UUID) -> TailoringOut:
    t, _ = _open_tailoring(repo, tailoring_id)
    t.status = "discarded"
    t.updated_at = utcnow()
    repo.db.flush()
    return _tailoring_out(t)


# ------------------------------------------------------------------ export


def _export_out(e: ResumeExport, f: StoredFile) -> ExportOut:
    return ExportOut(
        id=e.id,
        resume_version_id=e.resume_version_id,
        format=e.format,  # type: ignore[arg-type]
        template=e.template,
        created_at=e.created_at,
        file=files.to_out(f),
    )


def export_version(
    repo: ResumeRepo, storage: FileStorage, version_id: uuid.UUID, fmt: str
) -> ExportOut:
    version = repo.version(version_id)
    if version is None:
        raise NotFoundError("Resume version")
    content = ResumeContent.model_validate(version.content)
    company_name: str | None = None
    company_id = version.company_id
    if company_id is None and version.job_id is not None:
        job = repo.visible_job(version.job_id)
        company_id = job.company_id if job is not None else None
    if company_id is not None:
        company = repo.visible_company(company_id)
        company_name = company.name if company is not None else None
    try:
        data = (
            render.render_pdf(content) if fmt == "pdf" else render.render_docx(content)
        )
    except render.RenderError as exc:
        raise InvalidRequestError(str(exc)) from exc
    filename = render.export_filename(
        content.basics.name, company_name, utcnow().date(), fmt
    )
    stored = files.store(
        repo.db,
        storage,
        user_id=repo.user_id,
        kind="cv_export",
        data=data,
        original_name=filename,
        mime=importer.PDF_MIME if fmt == "pdf" else importer.DOCX_MIME,
    )
    export = ResumeExport(
        id=uuid7(),
        user_id=repo.user_id,
        resume_version_id=version.id,
        file_id=stored.id,
        format=fmt,
        template=render.TEMPLATE_VERSION if fmt == "pdf" else "docx-basic.v1",
    )
    repo.db.add(export)
    repo.db.flush()
    repo.db.refresh(export)
    return _export_out(export, stored)


def list_exports(repo: ResumeRepo, version_id: uuid.UUID) -> list[ExportOut]:
    if repo.version(version_id) is None:
        raise NotFoundError("Resume version")
    return [_export_out(e, f) for e, f in repo.exports(version_id)]
