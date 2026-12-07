"""File storage abstraction.

Original uploads, evidence files and generated reports are stored unchanged under an
organisation-scoped key. Two backends implement the same interface:

- `local`: a directory (a Docker volume in self-hosted deployments). Files are written atomically
  with mode 0600.
- `s3`: AWS S3 or any S3-compatible service (MinIO, Wasabi, Cloudflare R2, Ceph). Objects are
  written with server-side encryption (AES256 by default, or a KMS key) and are never public.

Keys look like `<organisation id>/<yyyy>/<mm>/<random>.<ext>`; a key containing `..` or starting
with `/` is refused by both backends.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,499}$")


class Storage(Protocol):
    name: str

    def save(self, organisation_id: uuid.UUID, extension: str, data: bytes) -> str: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def check(self) -> None: ...


def _new_key(organisation_id: uuid.UUID, extension: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9]{1,10}", extension or ""):
        raise ValueError("Invalid file extension")
    now = datetime.now(UTC)
    return f"{organisation_id}/{now:%Y}/{now:%m}/{uuid.uuid4().hex}.{extension}"


def _check_key(key: str) -> str:
    if not _KEY_RE.match(key or "") or ".." in key.split("/"):
        raise ValueError("Invalid storage key")
    return key


class LocalStorage:
    name = "local"

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / _check_key(key)).resolve()
        if self.root not in p.parents:
            raise ValueError("Invalid storage key")
        return p

    def save(self, organisation_id: uuid.UUID, extension: str, data: bytes) -> str:
        key = _new_key(organisation_id, extension)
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

    def check(self) -> None:
        probe = self.root / f".probe-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()


class S3Storage:
    """S3 or S3-compatible object storage (boto3)."""

    name = "s3"

    def __init__(self, s: Settings, client=None):
        import boto3
        from botocore.config import Config

        self.bucket = s.s3_bucket
        self.prefix = s.s3_prefix.strip("/")
        self.sse = s.s3_server_side_encryption
        self.kms_key = s.s3_kms_key_id
        self.client = client or boto3.client(
            "s3", region_name=s.s3_region, endpoint_url=s.s3_endpoint_url or None,
            aws_access_key_id=s.s3_access_key_id or None, aws_secret_access_key=s.s3_secret_access_key or None,
            config=Config(s3={"addressing_style": s.s3_addressing_style}, retries={"max_attempts": 5, "mode": "standard"},
                          connect_timeout=10, read_timeout=60))

    def _object(self, key: str) -> str:
        _check_key(key)
        return f"{self.prefix}/{key}" if self.prefix else key

    def save(self, organisation_id: uuid.UUID, extension: str, data: bytes) -> str:
        key = _new_key(organisation_id, extension)
        extra = {}
        if self.sse == "AES256":
            extra["ServerSideEncryption"] = "AES256"
        elif self.sse == "aws:kms":
            extra.update(ServerSideEncryption="aws:kms", SSEKMSKeyId=self.kms_key)
        self.client.put_object(Bucket=self.bucket, Key=self._object(key), Body=data,
                               ContentType="application/octet-stream", **extra)
        return key

    def read(self, key: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            return self.client.get_object(Bucket=self.bucket, Key=self._object(key))["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
                raise FileNotFoundError(key) from exc
            raise

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._object(key))

    def check(self) -> None:
        self.client.head_bucket(Bucket=self.bucket)


_storage: Storage | None = None


def make_storage(s: Settings) -> Storage:
    return S3Storage(s) if s.storage_backend == "s3" else LocalStorage(s.storage_path)


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = make_storage(get_settings())
    return _storage


def set_storage(storage: Storage | None) -> None:
    """For tests and tools: use a given storage (None: re-read settings on next use)."""
    global _storage
    _storage = storage


def reset_storage() -> None:
    """For tests: re-read settings on next use."""
    set_storage(None)
