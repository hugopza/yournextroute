"""File storage (ARCHITECTURE §3.3).

Keys are server-generated (``u/{user_id}/{kind}/{uuid}``), never derived from
user file names. ``LocalFileStorage`` keeps blobs under ``DATA_DIR/files``;
an S3-compatible implementation can replace it without touching callers.
Metadata (owner, original name, MIME, size, SHA-256) lives in ``stored_file``.
"""

import os
import re
import uuid
from pathlib import Path
from typing import Protocol

_KEY_RE = re.compile(r"^u/[0-9a-f\-]{36}/[a-z_]{1,32}/[0-9a-f\-]{36}$")


class FileStorage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...


def make_key(user_id: uuid.UUID, kind: str, file_id: uuid.UUID) -> str:
    key = f"u/{user_id}/{kind}/{file_id}"
    if not _KEY_RE.match(key):
        raise ValueError("invalid storage key")
    return key


class LocalFileStorage:
    """Blobs on a local volume. Writes are atomic (temp file + rename)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root) / "files"

    def _path(self, key: str) -> Path:
        if not _KEY_RE.match(key):
            raise ValueError("invalid storage key")
        return self.root.joinpath(*key.split("/"))

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()
