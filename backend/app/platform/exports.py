"""Safe values for files people open in spreadsheet programs (D-089).

Text that starts with = + - @ (or a tab/carriage return) can be run as a formula by Excel, LibreOffice
or Google Sheets ("CSV/formula injection"). Such text is written with a leading apostrophe, which
spreadsheets show as plain text. Numbers are always written as numbers, never as text.
"""

from __future__ import annotations

import re
import unicodedata

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def safe_text(value) -> str | None:
    if value is None:
        return None
    s = str(value)
    return "'" + s if s.startswith(_DANGEROUS) else s


def file_part(value: str | None, max_len: int = 40) -> str:
    """One segment of a file name: letters, digits and hyphens only."""
    s = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")
    return (s[:max_len].strip("-")) or "x"
