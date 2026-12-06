"""Tabular readers for CSV/TXT, XLSX and XLS.

Readers return a RawTable: every row of the chosen sheet as a list of cell
values (strings, numbers or dates; never evaluated formulas), plus the detected
header row. Rows above the header ("preamble": account number, period,
statement title...) are kept for display and validation.
"""

import csv
import re
import io
from dataclasses import dataclass, field

import openpyxl
import xlrd

from app.core.errors import ValidationFailed
from app.platform.ingestion.parsing import is_blank, normalise_header, to_text

MAX_SCAN_FOR_HEADER = 40


@dataclass
class RawTable:
    sheet_name: str | None
    rows: list[list]                       # all rows, as read
    header_row: int                        # 0-based index into rows
    headers: list[str]                     # de-duplicated header labels
    sheet_names: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # statement metadata from structured/PDF readers

    @property
    def preamble(self) -> list[str]:
        return [" ".join(to_text(c) for c in r if not is_blank(c)) for r in self.rows[: self.header_row]
                if any(not is_blank(c) for c in r)][:25]

    def data_rows(self):
        """(1-based source row number, row values padded to header width)."""
        width = len(self.headers)
        for i in range(self.header_row + 1, len(self.rows)):
            r = list(self.rows[i])[:width]
            yield i + 1, r + [None] * (width - len(r))


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("cp1252", errors="replace")  # common for Windows exports


def read_fixed_width(text: str) -> list[list]:
    """Split a fixed-width text report into columns at character positions that are blank on (almost) every
    non-empty line. Used for TXT exports that have no delimiter."""
    lines = [ln.rstrip("\n\r") for ln in text.splitlines()]
    body = [ln for ln in lines if ln.strip()]
    if not body:
        return []
    width = max(len(ln) for ln in body)
    # Column gaps are computed from table-like lines only (3+ segments separated by 2+ spaces), so titles and
    # preamble text above the table do not hide the gaps.
    table_like = [ln for ln in body if len(re.split(r"\s{2,}", ln.strip())) >= 3]
    padded = [ln.ljust(width) for ln in (table_like if len(table_like) >= 2 else body)]
    blank = [sum(1 for ln in padded if ln[i] == " ") >= 0.95 * len(padded) for i in range(width)]
    cuts, i = [], 0
    while i < width:
        if blank[i]:
            j = i
            while j < width and blank[j]:
                j += 1
            if j - i >= 2 and i > 0:
                cuts.append((i, j))
            i = j
        else:
            i += 1
    bounds, start = [], 0
    for a, b in cuts:
        bounds.append((start, a))
        start = b
    bounds.append((start, width))
    return [[ln.ljust(width)[a:b].strip() or None for a, b in bounds] if ln.strip() else [] for ln in lines]


def _looks_fixed_width(lines: list[str]) -> bool:
    """Delimited files have a consistent delimiter count on most lines; fixed-width reports do not (commas
    appear only inside amounts) but do have aligned runs of spaces."""
    if len(lines) < 2:
        return False
    for d in (",", ";", "\t", "|"):
        nonzero = [ln.count(d) for ln in lines if ln.count(d)]
        if len(nonzero) >= 0.8 * len(lines) and max(set(nonzero), key=nonzero.count) >= 1 and \
                nonzero.count(max(set(nonzero), key=nonzero.count)) >= 0.8 * len(nonzero):
            return False
    multi = [ln for ln in lines if len(re.split(r"\s{2,}", ln.strip())) >= 3]
    return len(multi) >= 0.5 * len(lines)


def read_csv(data: bytes, delimiter: str | None = None, *, allow_fixed_width: bool = False) -> list[list]:
    text = _decode(data)
    if allow_fixed_width and delimiter is None and _looks_fixed_width([ln for ln in text.splitlines()[:300] if ln.strip()]):
        return read_fixed_width(text)
    if delimiter is None:
        sample = text[:20000]
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            counts = {d: sample.count(d) for d in ",;\t|"}
            delimiter = max(counts, key=counts.get)
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def read_xlsx(data: bytes, sheet: str | None) -> tuple[list[list], str, list[str]]:
    # read_only + data_only: formulas are never evaluated; cached results are read as values.
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        names = wb.sheetnames
        ws = wb[sheet] if sheet and sheet in names else _best_sheet(wb, names)
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        return rows, ws.title, names
    finally:
        wb.close()


def _best_sheet(wb, names):
    # First visible sheet with data.
    for n in names:
        ws = wb[n]
        if getattr(ws, "sheet_state", "visible") == "visible" and (ws.max_row or 0) > 1:
            return ws
    return wb[names[0]]


def read_xls(data: bytes, sheet: str | None) -> tuple[list[list], str, list[str]]:
    book = xlrd.open_workbook(file_contents=data, on_demand=True)
    try:
        names = book.sheet_names()
        sh = book.sheet_by_name(sheet) if sheet and sheet in names else book.sheet_by_index(0)
        rows = []
        for r in range(sh.nrows):
            out = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    out.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    out.append(None)
                else:
                    out.append(cell.value)
            rows.append(out)
        return rows, sh.name, names
    finally:
        book.release_resources()


def detect_header_row(rows: list[list], known_aliases: set[str]) -> int:
    """Pick the row that best looks like column headings.

    Score = cells matching a known field alias (strong signal) + text cells.
    Rows with numbers or dates in most cells are data, not headers.
    """
    best, best_score = 0, -1.0
    for i, row in enumerate(rows[:MAX_SCAN_FOR_HEADER]):
        cells = [c for c in row if not is_blank(c)]
        if len(cells) < 2:
            continue
        texts = [c for c in cells if isinstance(c, str) and not _numeric_text(c)]
        alias_hits = sum(1 for c in texts if normalise_header(c) in known_aliases)
        if len(texts) < max(2, len(cells) * 0.6):
            continue
        score = alias_hits * 3 + len(texts)
        if score > best_score:
            best, best_score = i, score
    return best


def _numeric_text(s: str) -> bool:
    t = s.replace(",", "").replace(".", "").replace("-", "").replace("/", "").strip()
    return t.isdigit()


def dedupe_headers(raw: list) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for i, h in enumerate(raw):
        label = to_text(h) or f"Column {i + 1}"
        if label in seen:
            seen[label] += 1
            label = f"{label} ({seen[label]})"
        else:
            seen[label] = 1
        out.append(label)
    return out


def read_table(data: bytes, fmt: str, *, known_aliases: set[str], sheet: str | None = None,
               header_row: int | None = None, max_rows: int = 200_000, alias_kinds: dict[str, str] | None = None,
               reader_options: dict | None = None) -> RawTable:
    opts = reader_options or {}
    if fmt in ("mt940", "camt053", "ofx", "xml", "pdf"):
        table = _read_statement(data, fmt, alias_kinds or {a: "text" for a in known_aliases}, opts)
        if header_row is not None and header_row != table.header_row and header_row < len(table.rows):
            table.header_row = header_row
            table.headers = dedupe_headers(table.rows[header_row])
        if len(table.rows) > max_rows:
            raise ValidationFailed(f"The file has {len(table.rows):,} rows; the limit is {max_rows:,}")
        return table
    try:
        if fmt in ("csv", "txt"):
            rows, sheet_name, names = read_csv(data, allow_fixed_width=(fmt == "txt")), None, []
        elif fmt == "xlsx":
            rows, sheet_name, names = read_xlsx(data, sheet)
        elif fmt == "xls":
            rows, sheet_name, names = read_xls(data, sheet)
        else:
            raise ValidationFailed(f"No tabular reader for format {fmt}")
    except ValidationFailed:
        raise
    except Exception as exc:  # noqa: BLE001 - any parser failure means a malformed file
        raise ValidationFailed(f"The file could not be read: {exc.__class__.__name__}. It may be corrupt or "
                               "password-protected.") from exc
    # Drop trailing completely empty rows (common in Excel), keep interior blanks for row numbering.
    while rows and all(is_blank(c) for c in rows[-1]):
        rows.pop()
    if not rows:
        raise ValidationFailed("The file contains no rows")
    if len(rows) > max_rows:
        raise ValidationFailed(f"The file has {len(rows):,} rows; the limit is {max_rows:,}")
    hdr = header_row if header_row is not None else detect_header_row(rows, known_aliases)
    if hdr >= len(rows):
        raise ValidationFailed("The header row is beyond the end of the file")
    headers = dedupe_headers(rows[hdr])
    while headers and headers[-1].startswith("Column ") and all(
            len(r) < len(headers) or is_blank(r[len(headers) - 1]) for r in rows[hdr + 1:]):
        headers.pop()
    return RawTable(sheet_name=sheet_name, rows=rows, header_row=hdr, headers=headers, sheet_names=names)


def _read_statement(data: bytes, fmt: str, alias_kinds: dict[str, str], opts: dict) -> RawTable:
    from app.platform.ingestion.statements import camt, mt940, ofx, pdf, xmlgeneric

    try:
        if fmt == "mt940":
            return mt940.parse_mt940(_decode(data), field86_reference_regex=opts.get("mt940_field86_reference_regex"))
        if fmt == "camt053":
            return camt.parse_camt053(data)
        if fmt == "ofx":
            return ofx.parse_ofx(_decode(data))
        if fmt == "xml":
            return xmlgeneric.parse_generic_xml(data)
        return pdf.parse_pdf(data, alias_kinds)
    except ValidationFailed:
        raise
    except Exception as exc:  # noqa: BLE001 - any parser failure means a malformed file
        raise ValidationFailed(f"The {fmt.upper()} file could not be read: {exc}") from exc
