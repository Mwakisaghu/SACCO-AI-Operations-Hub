"""Upload safety: format detection by content, size limits, macro and zip-bomb protection.

The browser-supplied MIME type is recorded but never trusted: the format is
decided from the file's bytes and must agree with its extension. Spreadsheet
macros are never executed (openpyxl/xlrd do not run them) and macro-enabled
workbooks are rejected outright.
"""

import io
import zipfile
from dataclasses import dataclass

from app.core.errors import ValidationFailed

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"
VBA_MARKER_UTF16 = "_VBA_PROJECT".encode("utf-16-le")
MAX_UNCOMPRESSED = 300 * 1024 * 1024
MAX_RATIO = 200

TABULAR_EXTENSIONS = {"csv", "txt", "xlsx", "xls"}
REJECTED_EXTENSIONS = {"xlsm", "xlsb", "xltm", "xla", "xlam"}


@dataclass(frozen=True)
class DetectedFile:
    extension: str
    format: str           # csv | xlsx | xls | txt
    mime: str


def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def detect_tabular(filename: str, data: bytes) -> DetectedFile:
    ext = _ext(filename)
    if ext in REJECTED_EXTENSIONS:
        raise ValidationFailed("Macro-enabled or binary workbooks are not accepted. Save the file as .xlsx or .csv "
                               "and upload it again.")
    if ext not in TABULAR_EXTENSIONS:
        raise ValidationFailed(f"Unsupported file type '.{ext or '?'}'. Accepted: .xlsx, .xls, .csv, .txt. "
                               "PDF, MT940, XML and OFX statements arrive with bank statement support (Phase 3).")
    if not data:
        raise ValidationFailed("The file is empty")

    if data.startswith(ZIP_MAGIC):
        if ext != "xlsx":
            raise ValidationFailed(f"File content is an Excel workbook but the name ends in .{ext}")
        _check_xlsx(data)
        return DetectedFile("xlsx", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if data.startswith(OLE_MAGIC):
        if ext != "xls":
            raise ValidationFailed(f"File content is a legacy Excel workbook but the name ends in .{ext}")
        if VBA_MARKER_UTF16 in data or b"_VBA_PROJECT" in data:
            raise ValidationFailed("This workbook contains macros. Save it as .xlsx without macros and upload again.")
        return DetectedFile("xls", "xls", "application/vnd.ms-excel")
    if ext in {"xlsx", "xls"}:
        raise ValidationFailed(f"The file is named .{ext} but is not a valid Excel workbook")
    if data.startswith(b"%PDF"):
        raise ValidationFailed("This is a PDF. PDF statements arrive with bank statement support (Phase 3).")
    head = data[:65536]
    if b"\x00" in head and not (head.startswith(b"\xff\xfe") or head.startswith(b"\xfe\xff")):
        raise ValidationFailed("The file is binary, not a text CSV")
    return DetectedFile(ext, "csv" if ext == "csv" else "txt", "text/csv" if ext == "csv" else "text/plain")


def _check_xlsx(data: bytes) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = set(zf.namelist())
        infos = zf.infolist()
    except zipfile.BadZipFile as exc:
        raise ValidationFailed("The Excel file is corrupt or not a real .xlsx") from exc
    if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
        raise ValidationFailed("The file is not a valid Excel workbook")
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        raise ValidationFailed("This workbook contains macros. Save it as .xlsx without macros and upload again.")
    total = sum(i.file_size for i in infos)
    compressed = sum(i.compress_size for i in infos) or 1
    if total > MAX_UNCOMPRESSED or total / compressed > MAX_RATIO:
        raise ValidationFailed("The workbook expands to an unsafe size and was rejected")
