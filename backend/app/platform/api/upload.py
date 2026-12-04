from fastapi import UploadFile

from app.core.config import get_settings
from app.core.errors import ValidationFailed

CHUNK = 1024 * 1024


async def read_limited(file: UploadFile) -> bytes:
    """Read an upload, refusing anything over MAX_UPLOAD_MB without buffering it all first."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    buf = bytearray()
    while chunk := await file.read(CHUNK):
        buf.extend(chunk)
        if len(buf) > limit:
            raise ValidationFailed(f"The file is larger than the {get_settings().max_upload_mb} MB limit")
    return bytes(buf)
