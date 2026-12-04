"""File storage abstraction.

Original uploads are stored unchanged under an organisation-scoped key and kept
for the configured retention period. `local` writes to a directory (a Docker
volume in self-hosted deployments). An S3-compatible backend is planned for
cloud deployments and will implement the same three methods.
"""

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class Storage(Protocol):
    def save(self, organisation_id: uuid.UUID, extension: str, data: bytes) -> str: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("Invalid storage key")
        return p

    def save(self, organisation_id: uuid.UUID, extension: str, data: bytes) -> str:
        now = datetime.now(UTC)
        key = f"{organisation_id}/{now:%Y}/{now:%m}/{uuid.uuid4().hex}.{extension}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        return key

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        s = get_settings()
        _storage = LocalStorage(s.storage_path)
    return _storage


def reset_storage() -> None:
    """For tests: re-read settings on next use."""
    global _storage
    _storage = None
