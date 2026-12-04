"""Rebuild a transaction table from positioned words (text PDFs and OCR output).

1. Words are grouped into lines by vertical position, and lines into phrases by gaps.
2. The heading line is the line whose phrases best match known column names.
3. Each phrase in a later line is assigned to a column by its kind and position:
   amounts align on the right edge of money columns (so an empty Debit or Credit cell
   never shifts the others), dates and text align on the left edge of their columns.
4. Text-only lines directly under a transaction continue its description; other text
   lines (page headers, footers, disclaimers) are not imported but are kept in the
   extraction metadata with their page number, so nothing disappears silently.

The result is a RawTable; the usual validation and balance proofs then verify it.
"""

import re
from dataclasses import dataclass, field

from app.platform.ingestion.parsing import normalise_header
from app.platform.ingestion.readers import RawTable
from app.platform.ingestion.statements.ocr import Word

_AMOUNT_RE = re.compile(r"^\(?-?(?:[A-Z]{3}\s?)?\d{1,3}(?:[,\s]\d{3})*(?:\.\d{2})\)?-?(?:\s?(?:CR|DR|Cr|Dr))?$|"
                        r"^\(?-?\d+\.\d{2}\)?-?(?:\s?(?:CR|DR|Cr|Dr))?$")
_BALANCE_LINE = re.compile(r"opening\s+balance|closing\s+balance|balance\s+(b/f|c/f)|brought\s+forward|"
                           r"carried\s+forward|^\s*(sub[- ]?)?totals?\b", re.IGNORECASE)
_DATE_RE = re.compile(r"^(\d{1,2}[/.\-](\d{1,2}|[A-Za-z]{3})[/.\-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s[A-Za-z]{3,9}\s\d{2,4})$")


OCR_REVIEW_BELOW = 75.0  # rows with any OCR word below this confidence are flagged for review


@dataclass
class Phrase:
    text: str
    x0: float
    x1: float
    conf: list[float] = field(default_factory=list)


@dataclass
class Line:
    page: int
    top: float
    bottom: float
    phrases: list[Phrase]

    @property
    def text(self) -> str:
        return " ".join(p.text for p in self.phrases)


def _lines(words: list[Word], page: int) -> list[Line]:
    if not words:
        return []
    heights = sorted(w.bottom - w.top for w in words)
    h = heights[len(heights) // 2] or 8.0
    tol = max(2.0, h * 0.45)
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (round(w.top, 1), w.x0)):
        if rows and abs(rows[-1][0].top - w.top) <= tol:
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    gap = max(4.0, h * 0.9)
    cleaned_rows = []
    for ws in rows:
        keep = []
        for w in ws:
            if w.conf is not None:  # OCR noise: stray punctuation stuck to words ("~=10/10/2026", "|DEP001")
                t = re.sub(r"^[^A-Za-z0-9(\-]+", "", w.text)
                t = re.sub(r"[^\w)\-.,%/]+$", "", t)
                if not t:
                    continue
                w = Word(t, w.x0, w.x1, w.top, w.bottom, w.conf)
            keep.append(w)
        if keep:
            cleaned_rows.append(keep)
    rows = cleaned_rows
    for ws in rows:
        ws.sort(key=lambda w: w.x0)
        phrases: list[Phrase] = []
        for w in ws:
            if phrases and w.x0 - phrases[-1].x1 <= gap:
                p = phrases[-1]
                p.text += " " + w.text
                p.x1 = max(p.x1, w.x1)
                if w.conf is not None:
                    p.conf.append(w.conf)
            else:
                phrases.append(Phrase(w.text, w.x0, w.x1, [w.conf] if w.conf is not None else []))
        out.append(Line(page, min(w.top for w in ws), max(w.bottom for w in ws), phrases))
    return out


def is_amount(s: str) -> bool:
    return bool(_AMOUNT_RE.match(s.strip()))


def is_date(s: str) -> bool:
    return bool(_DATE_RE.match(s.strip()))


def build_table(pages: list[list[Word]], alias_kinds: dict[str, str]) -> tuple[RawTable, dict]:
    """alias_kinds: normalised column alias -> 'date' | 'money' | 'text'."""
    all_lines: list[Line] = []
    for i, words in enumerate(pages):
        all_lines.extend(_lines(words, i + 1))

    def hits(line: Line) -> int:
        return sum(1 for p in line.phrases if normalise_header(p.text) in alias_kinds)

    header_idx, header_hits = None, 0
    for i, ln in enumerate(all_lines[:400]):
        n = hits(ln)
        if n > header_hits and len(ln.phrases) >= 3:
            header_idx, header_hits = i, n
    meta: dict = {"ignored_lines": [], "pages": len(pages)}
    if header_idx is None or header_hits < 2:
        return _fallback(all_lines, meta)

    hdr = all_lines[header_idx]
    cols = [(p.text, normalise_header(p.text), p.x0, p.x1) for p in hdr.phrases]
    kinds = [alias_kinds.get(n, "text") for _, n, _, _ in cols]
    headers = [c[0] for c in cols]
    preamble = [ln.text for ln in all_lines[:header_idx] if ln.page == hdr.page]
    meta["ignored_lines"] += [{"page": ln.page, "text": ln.text} for ln in all_lines[:header_idx] if ln.page != hdr.page]
    line_h = (hdr.bottom - hdr.top) or 10.0

    def column_for(p: Phrase) -> int:
        kind = "money" if is_amount(p.text) else "date" if is_date(p.text) else "text"
        cand = [i for i, k in enumerate(kinds) if k == kind] or list(range(len(cols)))
        if kind == "money":
            return min(cand, key=lambda i: abs(p.x1 - cols[i][3]))
        return min(cand, key=lambda i: (p.x0 < cols[i][2] - line_h * 2, abs(p.x0 - cols[i][2])))

    rows: list[list] = []
    row_lines: list[Line] = []
    row_min_conf: list[float] = []
    confs: list[float] = []
    for ln in all_lines[header_idx + 1:]:
        if hits(ln) >= max(2, header_hits - 1):
            continue  # heading repeated on a later page
        cells: list[str | None] = [None] * len(cols)
        line_conf = 100.0
        for p in ln.phrases:
            i = column_for(p)
            cells[i] = p.text if cells[i] is None else f"{cells[i]} {p.text}"
            confs.extend(p.conf)
            if p.conf:
                line_conf = min(line_conf, min(p.conf))
        has_date = any(cells[i] and kinds[i] == "date" and is_date(cells[i]) for i in range(len(cols)))
        has_amt = any(cells[i] and kinds[i] == "money" and is_amount(cells[i]) for i in range(len(cols)))
        if has_date or has_amt:
            rows.append(cells)
            row_lines.append(ln)
            row_min_conf.append(line_conf)
            continue
        prev = row_lines[-1] if row_lines else None
        if prev and prev.page == ln.page and ln.top - prev.bottom <= line_h * 1.2:
            # wrapped narration: append text to the previous row's text columns
            for i, c in enumerate(cells):
                if c:
                    j = i if kinds[i] == "text" else next((k for k, kk in enumerate(kinds) if kk == "text"), i)
                    rows[-1][j] = c if rows[-1][j] is None else f"{rows[-1][j]} {c}"
            row_lines[-1] = Line(prev.page, prev.top, ln.bottom, prev.phrases)
            row_min_conf[-1] = min(row_min_conf[-1], line_conf)
        else:
            meta["ignored_lines"].append({"page": ln.page, "text": ln.text})

    good = considered = 0
    for r in rows:
        text = " ".join(c for c in r if c)
        if _BALANCE_LINE.search(text):
            continue  # opening/closing/total lines are not transactions
        considered += 1
        d = any(r[i] and kinds[i] == "date" for i in range(len(cols)))
        a = sum(1 for i in range(len(cols)) if r[i] and kinds[i] == "money")
        good += 1 if d and a >= 1 else 0
    ratio = good / considered if considered else 0
    meta["header_matches"] = header_hits
    meta["confidence"] = "high" if header_hits >= 3 and ratio >= 0.9 else "medium" if ratio >= 0.7 else "low"
    if confs:
        meta["ocr_mean_confidence"] = round(sum(confs) / len(confs), 1)
        meta["ocr_low_confidence_words"] = sum(1 for c in confs if c < 60)
    table_rows = [[p] for p in preamble] + [headers] + rows
    if confs:
        # 1-based source row numbers (as shown in the import) of rows containing a low-confidence OCR word
        meta["ocr_review_rows"] = [len(preamble) + 2 + i for i, c in enumerate(row_min_conf) if c < OCR_REVIEW_BELOW]
    return RawTable(sheet_name=None, rows=table_rows, header_row=len(preamble), headers=headers), meta


def _fallback(lines: list[Line], meta: dict) -> tuple[RawTable, dict]:
    """No recognisable heading: emit phrases left to right as Column 1..N for manual mapping."""
    width = max((len(ln.phrases) for ln in lines), default=1)
    headers = [f"Column {i + 1}" for i in range(width)]
    rows = [[p.text for p in ln.phrases] + [None] * (width - len(ln.phrases)) for ln in lines]
    meta.update({"confidence": "low", "header_matches": 0,
                 "note": "No column headings were recognised; columns are numbered and must be mapped manually"})
    return RawTable(sheet_name=None, rows=[headers] + rows, header_row=0, headers=headers), meta
