import uuid
from collections.abc import Callable
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile

from app.core.errors import problem_responses
from app.modules.files.router import Storage
from app.modules.identity.deps import AppSettings, CurrentAuth
from app.modules.resumes import service
from app.modules.resumes.diff import ContentDiff
from app.modules.resumes.schemas import (
    ExportOut,
    ExportRequest,
    ImportConfirm,
    ImportConfirmed,
    ImportDraft,
    PatchDecision,
    ResumeCreate,
    ResumeDetail,
    ResumeOut,
    ResumeUpdate,
    ResumeVersionOut,
    TailoringCreate,
    TailoringOut,
    UserPatchCreate,
    VersionEdit,
)
from app.modules.resumes.service import ResumeRepo

router = APIRouter(prefix="/api/v1", tags=["resumes"], responses=problem_responses(401))

T = TypeVar("T")


def get_resume_repo(auth: CurrentAuth) -> ResumeRepo:
    """The only way to obtain a ResumeRepo: bound to the authenticated user."""
    return ResumeRepo(auth.db, auth.user.id)


Repo = Annotated[ResumeRepo, Depends(get_resume_repo)]


def _call(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except service.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except service.InvalidRequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ------------------------------------------------------------------ import


@router.post(
    "/resumes/import",
    operation_id="import_resume_file",
    status_code=201,
    responses=problem_responses(413, 422),
)
def import_resume(
    repo: Repo,
    storage: Storage,
    settings: AppSettings,
    file: Annotated[UploadFile, File(description="PDF or DOCX, at most 5 MB.")],
) -> ImportDraft:
    """Upload a CV (PDF/DOCX). The original is stored untouched; the parsed
    draft is returned for review. Nothing else is saved until confirmed."""
    data = file.file.read(settings.cv_upload_max_bytes + 1)
    if len(data) > settings.cv_upload_max_bytes:
        raise HTTPException(status_code=413, detail="The file is too large.")
    return _call(
        lambda: service.import_file(
            repo,
            storage,
            data=data,
            filename=file.filename or "cv",
            max_bytes=settings.cv_upload_max_bytes,
            max_pages=settings.cv_upload_max_pages,
        )
    )


@router.post(
    "/resumes/import/confirm",
    operation_id="confirm_resume_import",
    status_code=201,
    responses=problem_responses(404, 422),
)
def confirm_import(body: ImportConfirm, repo: Repo) -> ImportConfirmed:
    """Save the reviewed draft as an ``original_import`` version and, only if
    ``apply_to_profile`` is true, replace the profile facts (new profile
    version)."""
    return _call(lambda: service.confirm_import(repo, body))


# ----------------------------------------------------------------- resumes


@router.get("/resumes", operation_id="list_resumes")
def list_resumes(repo: Repo) -> list[ResumeOut]:
    return service.list_resumes(repo)


@router.post(
    "/resumes",
    operation_id="create_resume",
    status_code=201,
    responses=problem_responses(422),
)
def create_resume(body: ResumeCreate, repo: Repo) -> ResumeDetail:
    return _call(lambda: service.create_resume(repo, body))


@router.get(
    "/resumes/{resume_id}", operation_id="get_resume", responses=problem_responses(404)
)
def get_resume(resume_id: uuid.UUID, repo: Repo) -> ResumeDetail:
    return _call(lambda: service.get_resume(repo, resume_id))


@router.patch(
    "/resumes/{resume_id}",
    operation_id="update_resume",
    responses=problem_responses(404, 422),
)
def update_resume(resume_id: uuid.UUID, body: ResumeUpdate, repo: Repo) -> ResumeDetail:
    return _call(lambda: service.update_resume(repo, resume_id, body))


# ---------------------------------------------------------------- versions


@router.get(
    "/resume-versions/{version_id}",
    operation_id="get_resume_version",
    responses=problem_responses(404),
)
def get_version(version_id: uuid.UUID, repo: Repo) -> ResumeVersionOut:
    return _call(lambda: service.get_version(repo, version_id))


@router.post(
    "/resume-versions/{version_id}/edit",
    operation_id="edit_resume_version",
    status_code=201,
    responses=problem_responses(404, 422),
)
def edit_version(
    version_id: uuid.UUID, body: VersionEdit, repo: Repo
) -> ResumeVersionOut:
    """Manual edit: creates a new version; the source (even if sent) never
    changes. Identical content returns the source version."""
    return _call(lambda: service.edit_version(repo, version_id, body))


@router.post(
    "/resume-versions/{version_id}/restore",
    operation_id="restore_resume_version",
    status_code=201,
    responses=problem_responses(404),
)
def restore_version(version_id: uuid.UUID, repo: Repo) -> ResumeVersionOut:
    """Copy an older version into a new head version."""
    return _call(lambda: service.restore_version(repo, version_id))


@router.get(
    "/resume-versions/{version_id}/diff",
    operation_id="diff_resume_version",
    responses=problem_responses(404),
)
def diff_version(
    version_id: uuid.UUID, repo: Repo, against: uuid.UUID | None = None
) -> ContentDiff:
    """Item-level diff of ``version_id`` against ``against`` (default: its
    parent), keyed by stable fact ids."""
    return _call(lambda: service.diff_versions(repo, version_id, against))


@router.post(
    "/resume-versions/{version_id}/exports",
    operation_id="export_resume_version",
    status_code=201,
    responses=problem_responses(404, 422),
)
def export_version(
    version_id: uuid.UUID, body: ExportRequest, repo: Repo, storage: Storage
) -> ExportOut:
    """Render the version (PDF via Typst, or basic DOCX) and store the file;
    download it through ``file.download_url``."""
    return _call(lambda: service.export_version(repo, storage, version_id, body.format))


@router.get(
    "/resume-versions/{version_id}/exports",
    operation_id="list_resume_version_exports",
    responses=problem_responses(404),
)
def list_exports(version_id: uuid.UUID, repo: Repo) -> list[ExportOut]:
    return _call(lambda: service.list_exports(repo, version_id))


# --------------------------------------------------------------- tailoring


@router.post(
    "/tailorings",
    operation_id="create_tailoring",
    status_code=201,
    responses=problem_responses(404, 422),
)
def create_tailoring(body: TailoringCreate, repo: Repo) -> TailoringOut:
    """Deterministic suggestion for a job or company: reorder skills,
    projects and bullets by relevance and hide unrelated projects. No text is
    rewritten (AI is disabled)."""
    return _call(lambda: service.create_tailoring(repo, body))


@router.get("/tailorings", operation_id="list_tailorings")
def list_tailorings(
    repo: Repo, base_version_id: Annotated[uuid.UUID | None, Query()] = None
) -> list[TailoringOut]:
    return service.list_tailorings(repo, base_version_id)


@router.get(
    "/tailorings/{tailoring_id}",
    operation_id="get_tailoring",
    responses=problem_responses(404),
)
def get_tailoring(tailoring_id: uuid.UUID, repo: Repo) -> TailoringOut:
    return _call(lambda: service.get_tailoring(repo, tailoring_id))


@router.post(
    "/tailorings/{tailoring_id}/patches",
    operation_id="add_tailoring_patch",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def add_patch(
    tailoring_id: uuid.UUID, body: UserPatchCreate, repo: Repo
) -> TailoringOut:
    """Add your own change (incl. text rewrites). It is validated against
    your confirmed facts; an invalid change is kept with its issues."""
    return _call(lambda: service.add_user_patch(repo, tailoring_id, body))


@router.post(
    "/tailorings/{tailoring_id}/patches/{patch_id}/decision",
    operation_id="decide_tailoring_patch",
    responses=problem_responses(404, 409, 422),
)
def decide_patch(
    tailoring_id: uuid.UUID,
    patch_id: Annotated[str, Path(max_length=40)],
    body: PatchDecision,
    repo: Repo,
) -> TailoringOut:
    return _call(lambda: service.decide_patch(repo, tailoring_id, patch_id, body))


@router.post(
    "/tailorings/{tailoring_id}/materialise",
    operation_id="materialise_tailoring",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def materialise(tailoring_id: uuid.UUID, repo: Repo) -> ResumeVersionOut:
    """Create the tailored version from the accepted changes."""
    return _call(lambda: service.materialise(repo, tailoring_id))


@router.post(
    "/tailorings/{tailoring_id}/discard",
    operation_id="discard_tailoring",
    responses=problem_responses(404, 409),
)
def discard(tailoring_id: uuid.UUID, repo: Repo) -> TailoringOut:
    return _call(lambda: service.discard_tailoring(repo, tailoring_id))
