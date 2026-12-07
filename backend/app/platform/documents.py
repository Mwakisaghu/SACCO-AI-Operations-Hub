"""Supporting-document (evidence) file safety, shared by every agent.

Accepted: PDF, PNG, JPEG, XLSX, DOCX, CSV and TXT. Each file's content is checked against its
extension (magic bytes / Office package structure). Office files containing macros and archives
that expand to unsafe sizes are rejected. Nothing is ever executed or rendered on the server;
downloads are sent as attachments with `nosniff`.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass

from app.core.errors import ValidationFailed
from app.platform.ingestion.files import MAX_RATIO, MAX_UNCOMPRESSED

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "csv": "text/csv",
    "txt": "text/plain",
}
_OFFICE_MAIN = {"xlsx": "xl/workbook.xml", "docx": "word/document.xml"}


@dataclass(frozen=True)
class EvidenceFile:
    file_name: str
    extension: str
    content_type: str


def safe_file_name(name: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f\"<>|:*?]", "", base).strip(" .")
    return (base or "document")[:200]


def check_evidence_file(name: str, data: bytes) -> EvidenceFile:
    file_name = safe_file_name(name)
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext not in CONTENT_TYPES:
        raise ValidationFailed("Attach a PDF, image (PNG/JPEG), Excel (.xlsx), Word (.docx), CSV or text file")
    if not data:
        raise ValidationFailed("The file is empty")
    ok = {
        "pdf": data.startswith(b"%PDF-"),
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": data.startswith(b"\xff\xd8\xff"),
        "jpeg": data.startswith(b"\xff\xd8\xff"),
    }.get(ext)
    if ext in _OFFICE_MAIN:
        _check_office(data, ext)
        ok = True
    elif ext in ("csv", "txt"):
        if b"\x00" in data:
            raise ValidationFailed("The file does not look like text")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("cp1252")
            except UnicodeDecodeError as exc:
                raise ValidationFailed("The file does not look like text") from exc
        ok = True
    if not ok:
        raise ValidationFailed(f"The file's content does not match its .{ext} extension")
    return EvidenceFile(file_name=file_name, extension=ext, content_type=CONTENT_TYPES[ext])


def _check_office(data: bytes, ext: str) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = {n.lower() for n in zf.namelist()}
        infos = zf.infolist()
    except zipfile.BadZipFile as exc:
        raise ValidationFailed(f"The .{ext} file is corrupt") from exc
    if "[content_types].xml" not in names or _OFFICE_MAIN[ext] not in names:
        raise ValidationFailed(f"The file is not a valid .{ext} document")
    if any(n.endswith("vbaproject.bin") for n in names):
        raise ValidationFailed("The document contains macros. Save it without macros and attach it again.")
    total = sum(i.file_size for i in infos)
    compressed = sum(i.compress_size for i in infos) or 1
    if total > MAX_UNCOMPRESSED or total / compressed > MAX_RATIO:
        raise ValidationFailed("The document expands to an unsafe size and was rejected")
