import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.errors import problem_responses
from app.core.storage import FileStorage
from app.modules.files import service
from app.modules.identity.deps import CurrentAuth

router = APIRouter(
    prefix="/api/v1/files", tags=["files"], responses=problem_responses(401)
)


def get_storage(request: Request) -> FileStorage:
    storage: FileStorage = request.app.state.file_storage
    return storage


Storage = Annotated[FileStorage, Depends(get_storage)]


@router.get(
    "/{file_id}",
    operation_id="download_file",
    response_class=Response,
    responses={
        **problem_responses(404),
        200: {
            "content": {"application/octet-stream": {}},
            "description": "The file, always as an attachment.",
        },
    },
)
def download(file_id: uuid.UUID, auth: CurrentAuth, storage: Storage) -> Response:
    """Download one of the caller's files (another user's file is 404). Always
    ``Content-Disposition: attachment`` with ``nosniff``; never rendered inline."""
    try:
        row = service.get(auth.db, auth.user.id, file_id)
        data = service.read(storage, row)
    except (service.FileNotFoundInStoreError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="File not found.") from exc
    return Response(
        content=data,
        media_type=row.mime,
        headers={
            "Content-Disposition": f'attachment; filename="{row.original_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
