"""The 13-sheet Excel reconciliation workbook (specification section O).

Every sheet starts with the same header block (organisation, bank, account, currency, period,
preparation date, run ID, preparation status, review and approval status). Amounts are written as
numbers with a number format; text goes through `safe_text` so nothing can run as a formula.
"""

from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.agents.bank_reconciliation.reports.data import ReportData
from app.platform.exports import safe_text

SHEETS = ("01_Summary", "02_Matched", "03_Bank_Unmatched", "04_Cashbook_Unmatched", "05_Deposits_Transit",
          "06_Unpresented", "07_Bank_Charges", "08_Direct_Credits", "09_Duplicates", "10_Potential_Matches",
          "11_Adjustments", "12_Reconciliation", "13_Audit_Log")
MONEY_FMT = "#,##0.00;-#,##0.00"
DATE_FMT = "dd-mmm-yyyy"
TIME_FMT = "dd-mmm-yyyy hh:mm"
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
HEAD_FILL = PatternFill("solid", fgColor="E8EEF4")
DRAFT_FONT = Font(bold=True, color="B45309")
HEADER_LABELS = (("Organisation", "organisation"), ("Bank", "bank"), ("Bank account", "account"),
                 ("Currency", "currency"), ("Reconciliation period", "period_label"),
                 ("Preparation date", "prepared_at"), ("Prepared by", "prepared_by"), ("Run ID", "run"),
                 ("Preparation status", "preparation_status"), ("Review and approval status", "review_status"))
SIDE = {"bank": "Bank statement", "book": "Cashbook"}


def _cell(ws, row, col, value, fmt=None, font=None):
    if isinstance(value, Decimal | int | float) and not isinstance(value, bool):
        c = ws.cell(row=row, column=col, value=value)
        c.number_format = fmt or MONEY_FMT
    elif isinstance(value, datetime):
        c = ws.cell(row=row, column=col, value=value.replace(tzinfo=None))
        c.number_format = TIME_FMT
    elif isinstance(value, date):
        c = ws.cell(row=row, column=col, value=value)
        c.number_format = DATE_FMT
    else:
        c = ws.cell(row=row, column=col, value=safe_text(value))
    if font:
        c.font = font
    return c


def _header(ws, data: ReportData, title: str) -> int:
    h = data.header
    values = {**h, "account": f"{h['account_name']} · {h['account_number']}",
              "run": f"Run {h['run_number']} · {h['run_id']}"}
    _cell(ws, 1, 1, f"Bank reconciliation: {title}", font=TITLE)
    r = 2
    for label, key in HEADER_LABELS:
        _cell(ws, r, 1, label, font=BOLD)
        _cell(ws, r, 2, values.get(key))
        r += 1
    if not data.is_completed:
        _cell(ws, r, 1, "DRAFT: this reconciliation has not been marked complete. Figures may change.",
              font=DRAFT_FONT)
        r += 1
    if h["sample_data"]:
        _cell(ws, r, 1, "SAMPLE DATA: synthetic demonstration records only.", font=DRAFT_FONT)
        r += 1
    return r + 1


def _table(ws, start: int, columns: list[tuple[str, int]], rows: list[list], totals: dict[int, Decimal] | None = None,
           empty: str = "No items.") -> int:
    for i, (name, width) in enumerate(columns, 1):
        c = _cell(ws, start, i, name, font=BOLD)
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(i)].width = max(ws.column_dimensions[get_column_letter(i)].width or 0,
                                                               width)
    ws.freeze_panes = ws.cell(row=start + 1, column=1)
    r = start + 1
    if not rows:
        _cell(ws, r, 1, empty)
        return r + 1
    for row in rows:
        for i, v in enumerate(row, 1):
            _cell(ws, r, i, v)
        r += 1
    ws.auto_filter.ref = f"A{start}:{get_column_letter(len(columns))}{r - 1}"
    if totals is not None:
        _cell(ws, r, 1, f"Total ({len(rows)} item{'s' if len(rows) != 1 else ''})", font=BOLD)
        for col, value in totals.items():
            _cell(ws, r, col, value, font=BOLD)
        r += 1
    return r


def _d(v) -> Decimal:
    return Decimal(str(v))


def _yes(v) -> str:
    return "Yes" if v else "No"


# --- sheets -------------------------------------------------------------------------------------------------
EXC_COLUMNS = [("Transaction ID", 38), ("Side", 14), ("Date", 12), ("Reference", 18), ("Description", 40),
               ("Amount", 15), ("Classification", 26), ("Classified by", 12), ("Reason", 50), ("Age (days)", 10),
               ("Prior period", 10), ("Long outstanding", 12), ("Status", 10), ("Adjustment", 30),
               ("Notes", 8), ("Latest note", 50)]


def _exc_rows(items: list[dict]) -> tuple[list[list], dict]:
    rows = [[str(e["transaction_id"]), SIDE[e["side"]], e["date"], e["reference"], e["description"],
             _d(e["amount"]), e["effective_label"], "User" if e["manually_classified"] else "Rules", e["reason"],
             e["age_days"], _yes(e["prior_period"]), _yes(e["long_outstanding"]), e["status"].capitalize(),
             e["adjustment"], e["notes_count"], e["latest_note"]] for e in items]
    return rows, {6: sum((_d(e["amount"]) for e in items), Decimal("0.00"))}


def _exc_sheet(ws, data, title, items, note=None):
    r = _header(ws, data, title)
    if note:
        _cell(ws, r, 1, note)
        r += 2
    rows, totals = _exc_rows(items)
    r = _table(ws, r, EXC_COLUMNS, rows, totals)
    for row in ws.iter_rows(min_row=r - len(rows) - 1, max_row=r, min_col=10, max_col=10):
        for c in row:
            c.number_format = "0"
    for row in ws.iter_rows(min_row=r - len(rows) - 1, max_row=r, min_col=15, max_col=15):
        for c in row:
            c.number_format = "0"


MATCH_COLUMNS = [("Match ID", 38), ("Type", 10), ("Rule", 34), ("Review status", 12), ("Score", 8),
                 ("Bank date", 12), ("Bank reference", 20), ("Bank description", 36), ("Bank total", 15),
                 ("Cashbook date", 12), ("Cashbook reference", 20), ("Cashbook description", 36),
                 ("Cashbook total", 15), ("Amount difference", 14), ("Date difference (days)", 10),
                 ("Reviewed by", 20), ("Review reason", 36)]


def _join(txns, key):
    vals = [t.get(key) for t in txns]
    if key == "date":
        return vals[0] if len(vals) == 1 else "; ".join(f"{v:%d-%b-%Y}" for v in vals)
    return "; ".join(str(v) for v in vals if v not in (None, ""))


def _match_rows(matches):
    rows = [[str(m["id"]), m["match_type"].capitalize(), m["rule_label"], m["review_status"].capitalize(),
             _d(m["score"]), _join(m["bank"], "date") if m["bank"] else None, _join(m["bank"], "reference"),
             _join(m["bank"], "description"), _d(m["bank_total"]),
             _join(m["book"], "date") if m["book"] else None, _join(m["book"], "reference"),
             _join(m["book"], "description"), _d(m["book_total"]), _d(m["amount_difference"]),
             m["date_difference_days"], m.get("reviewed_by_name"), m.get("review_reason")] for m in matches]
    totals = {9: sum((_d(m["bank_total"]) for m in matches), Decimal("0.00")),
              13: sum((_d(m["book_total"]) for m in matches), Decimal("0.00"))}
    return rows, totals


def _match_sheet(ws, data, title, matches, note):
    r = _header(ws, data, title)
    _cell(ws, r, 1, note)
    rows, totals = _match_rows(matches)
    end = _table(ws, r + 2, MATCH_COLUMNS, rows, totals)
    for row in ws.iter_rows(min_row=r + 3, max_row=end, min_col=5, max_col=5):
        for c in row:
            c.number_format = "0.00"
    for row in ws.iter_rows(min_row=r + 3, max_row=end, min_col=15, max_col=15):
        for c in row:
            c.number_format = "0"


def _summary(ws, data: ReportData):
    c = data.calc
    r = _header(ws, data, "Summary")
    _cell(ws, r, 1, "Figures (from the reconciliation engine)", font=BOLD)
    r += 1
    figures = [("Statement closing balance", c.get("statement_closing")),
               ("Cashbook closing balance", c.get("cashbook_closing")),
               ("Adjusted bank balance", c.get("adjusted_bank")),
               ("Adjusted cashbook balance", c.get("adjusted_cashbook")),
               ("Remaining difference", c.get("difference")),
               ("Allowed difference (precision)", c.get("precision"))]
    for label, v in figures:
        _cell(ws, r, 1, label)
        _cell(ws, r, 2, _d(v) if v is not None else None)
        r += 1
    _cell(ws, r, 1, "Balanced")
    _cell(ws, r, 2, _yes(c.get("balanced")), font=BOLD)
    r += 2
    open_bank = [e for e in data.exceptions if e["side"] == "bank" and e["status"] == "open"]
    open_book = [e for e in data.exceptions if e["side"] == "book" and e["status"] == "open"]
    counts = [("Matched (exact, confirmed, group and manual)", len(data.matched)),
              ("Suggested matches awaiting review", sum(1 for m in data.potential if m["review_status"] == "pending")),
              ("Open bank statement items", len(open_bank)), ("Open cashbook items", len(open_book)),
              ("Adjustments accepted", sum(1 for a in data.adjustments if a["status"] == "accepted")),
              ("Adjustments proposed (awaiting decision)", sum(1 for a in data.adjustments if a["status"] == "proposed"))]
    _cell(ws, r, 1, "Counts", font=BOLD)
    r += 1
    for label, n in counts:
        _cell(ws, r, 1, label)
        _cell(ws, r, 2, n, fmt="0")
        r += 1
    for title, items in (("Still to do before completion", c.get("blockers") or []), ("Notes", c.get("notes") or [])):
        if items:
            r += 1
            _cell(ws, r, 1, title, font=BOLD)
            r += 1
            for it in items:
                _cell(ws, r, 1, f"• {it}")
                r += 1
    ai = data.ai_commentary
    if ai:
        r += 1
        _cell(ws, r, 1, "Management commentary (written by AI; review before use)", font=BOLD)
        r += 1
        _cell(ws, r, 1, f"Generated {ai['created_at']:%d %b %Y %H:%M} UTC by {ai['model']}. The figures above come "
                        "from the reconciliation engine, not from the AI.")
        r += 1
        if ai.get("title"):
            _cell(ws, r, 1, ai["title"], font=BOLD)
            r += 1
        for p in ai["paragraphs"]:
            c2 = _cell(ws, r, 1, p)
            c2.alignment = Alignment(wrap_text=True, vertical="top")
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
            ws.row_dimensions[r].height = max(15, 15 * (len(p) // 110 + 1))
            r += 1
        for label, items in (("Risks", ai["risks"]), ("Actions required", ai["actions"])):
            if items:
                _cell(ws, r, 1, label, font=BOLD)
                r += 1
                for it in items:
                    _cell(ws, r, 1, f"• {it}")
                    r += 1
    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 60


def _adjustments(ws, data):
    r = _header(ws, data, "Adjustments")
    _cell(ws, r, 1, "Adjustments explain the reconciliation. Nothing here is posted to the ledger; accepted "
                    "cashbook items can be exported as a Business Central journal file.")
    cols = [("Component", 34), ("Amount", 15), ("Status", 12), ("Source", 10), ("Description", 44), ("Rule", 8),
            ("Transaction ID", 38), ("Side", 14), ("Evidence", 10), ("Documents", 10), ("Decision reason", 36),
            ("Decided by", 20), ("Decided at", 18), ("Created by", 20)]
    rows = [[a["component_label"], _d(a["amount"]), a["status"].capitalize(), a["source"].capitalize(),
             a["description"], a["rule"], a["transaction_id"], SIDE.get(a["side"]) if a["side"] else None,
             _yes(a["has_evidence"]), a["documents"], a["decision_reason"], a["decided_by"],
             datetime.fromisoformat(a["decided_at"]) if a["decided_at"] else None, a["created_by"]]
            for a in data.adjustments]
    accepted = sum((_d(a["amount"]) for a in data.adjustments if a["status"] == "accepted"), Decimal("0.00"))
    end = _table(ws, r + 2, cols, rows)
    if rows:
        _cell(ws, end, 1, "Total of accepted adjustments", font=BOLD)
        _cell(ws, end, 2, accepted, font=BOLD)
    for row in ws.iter_rows(min_row=r + 3, max_row=end, min_col=10, max_col=10):
        for c in row:
            c.number_format = "0"


def _statement(ws, data):
    c = data.calc
    r = _header(ws, data, "Reconciliation statement")
    comps = {x["code"]: x for x in c.get("components", [])}

    def side(title, closing_label, closing, codes, adjusted_label, adjusted):
        nonlocal r
        _cell(ws, r, 1, title, font=BOLD)
        r += 1
        _cell(ws, r, 1, closing_label)
        _cell(ws, r, 3, _d(closing) if closing is not None else None)
        r += 1
        for code in codes:
            comp = comps.get(code)
            if not comp:
                continue
            _cell(ws, r, 1, comp["label"])
            _cell(ws, r, 3, _d(comp["total"]))
            r += 1
            for ln in comp["lines"]:
                _cell(ws, r, 1, f"    {ln['description']}" + (" (proposed)" if ln["status"] == "proposed" else ""))
                _cell(ws, r, 2, _d(ln["amount"]))
                r += 1
        _cell(ws, r, 1, adjusted_label, font=BOLD)
        _cell(ws, r, 3, _d(adjusted) if adjusted is not None else None, font=BOLD)
        r += 2

    side("Bank side", "Balance per bank statement", c.get("statement_closing"),
         ("deposits_in_transit", "unpresented_payments", "bank_errors"), "Adjusted bank balance", c.get("adjusted_bank"))
    side("Cashbook side", "Balance per cashbook", c.get("cashbook_closing"),
         ("unrecorded_bank_credits", "unrecorded_bank_debits", "cashbook_corrections"), "Adjusted cashbook balance",
         c.get("adjusted_cashbook"))
    _cell(ws, r, 1, "Remaining difference (adjusted bank − adjusted cashbook)", font=BOLD)
    _cell(ws, r, 3, _d(c["difference"]) if c.get("difference") is not None else None, font=BOLD)
    r += 1
    _cell(ws, r, 1, f"Balanced (within {c.get('precision')})")
    _cell(ws, r, 3, _yes(c.get("balanced")), font=BOLD)
    r += 2
    _cell(ws, r, 1, "Signs: + is money into the bank, − is money out, on both sides. Proposed items are included in "
                    "the figures; the reconciliation cannot be completed until they are accepted or rejected.")
    ws.column_dimensions["A"].width = 64
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 18


def _audit(ws, data):
    r = _header(ws, data, "Audit log")
    if data.extra.get("audit_truncated"):
        _cell(ws, r, 1, "Only the first 5,000 entries are shown. The full trail is in the Audit Trail page.",
              font=DRAFT_FONT)
        r += 2
    cols = [("Time", 18), ("User", 24), ("Action", 36), ("Entity type", 24), ("Entity ID", 38), ("Reason", 50)]
    rows = [[a["time"], a["user"], a["action"], a["entity_type"], a["entity_id"], a["reason"]] for a in data.audit]
    _table(ws, r, cols, rows, empty="No audit entries.")


def build_workbook(data: ReportData) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    ws = {name: wb.create_sheet(name) for name in SHEETS}
    _summary(ws["01_Summary"], data)
    _match_sheet(ws["02_Matched"], data, "Matched transactions", data.matched,
                 "Exact matches confirmed by rule, matches confirmed by a person, group and manual matches.")
    open_ = [e for e in data.exceptions if e["status"] == "open"]
    _exc_sheet(ws["03_Bank_Unmatched"], data, "Unmatched bank statement items",
               [e for e in data.exceptions if e["side"] == "bank"],
               "Open and resolved items of the current run. Resolved items no longer need action.")
    _exc_sheet(ws["04_Cashbook_Unmatched"], data, "Unmatched cashbook items",
               [e for e in data.exceptions if e["side"] == "book"],
               "Open and resolved items of the current run. Resolved items no longer need action.")
    _exc_sheet(ws["05_Deposits_Transit"], data, "Deposits in transit", [e for e in open_ if e["effective_classification"] == "deposit_in_transit"])
    _exc_sheet(ws["06_Unpresented"], data, "Unpresented payments", [e for e in open_ if e["effective_classification"] == "unpresented_payment"])
    _exc_sheet(ws["07_Bank_Charges"], data, "Bank charges and direct debits",
               [e for e in open_ if e["effective_classification"] in ("bank_charge", "direct_debit")])
    _exc_sheet(ws["08_Direct_Credits"], data, "Direct bank credits", [e for e in open_ if e["effective_classification"] == "direct_credit"])
    _exc_sheet(ws["09_Duplicates"], data, "Duplicate transactions",
               [e for e in open_ if e["effective_classification"] in ("duplicate_bank", "duplicate_book")])
    _match_sheet(ws["10_Potential_Matches"], data, "Potential matches", data.potential,
                 "Suggested matches awaiting review, and suggestions a person rejected (kept for the audit trail).")
    _adjustments(ws["11_Adjustments"], data)
    _statement(ws["12_Reconciliation"], data)
    _audit(ws["13_Audit_Log"], data)
    wb.properties.creator = "SACCO AI Operations Hub"
    wb.properties.title = f"Bank reconciliation {data.header['bank']} {data.header['period_label']}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
