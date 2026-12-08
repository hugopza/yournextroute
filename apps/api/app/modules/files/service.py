"""Private file store: metadata row + blob, always bound to one user."""

import hashlib
import re
import unicodedata
import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ids import uuid7
from app.core.storage import FileStorage, make_key
from app.modules.files.models import StoredFile


class FileNotFoundInStoreError(LookupError):
    pass


class StoredFileOut(BaseModel):
    id: uuid.UUID
    kind: str
    original_name: str
    mime: str
    size_bytes: int
    sha256: str
    created_at: datetime
    download_url: str


def to_out(row: StoredFile) -> StoredFileOut:
    return StoredFileOut(
        id=row.id,
        kind=row.kind,
        original_name=row.original_name,
        mime=row.mime,
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        created_at=row.created_at,
        download_url=f"/api/v1/files/{row.id}",
    )


def safe_filename(name: str, *, default: str = "file") -> str:
    """ASCII-only display name (no path parts, quotes or control chars)."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    ascii_name = (
        unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    )
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", ascii_name).strip(" ._")
    return (cleaned or default)[:200]


def store(
    db: Session,
    storage: FileStorage,
    *,
    user_id: uuid.UUID,
    kind: str,
    data: bytes,
    original_name: str,
    mime: str,
) -> StoredFile:
    file_id = uuid7()
    key = make_key(user_id, kind, file_id)
    storage.put(key, data)
    row = StoredFile(
        id=file_id,
        user_id=user_id,
        kind=kind,
        storage_key=key,
        original_name=safe_filename(original_name),
        mime=mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )
    try:
        db.add(row)
        db.flush()
        db.refresh(row)
    except BaseException:
        storage.delete(key)
        raise
    return row


def get(db: Session, user_id: uuid.UUID, file_id: uuid.UUID) -> StoredFile:
    row = db.scalar(
        select(StoredFile).where(
            StoredFile.user_id == user_id, StoredFile.id == file_id
        )
    )
    if row is None:
        raise FileNotFoundInStoreError(str(file_id))
    return row


def read(storage: FileStorage, row: StoredFile) -> bytes:
    return storage.read(row.storage_key)
