"""Business Central general journal lines for accepted reconciliation adjustments (D-090, D-091).

Produced by deterministic code from validated data. The file is for a person to review and bring into
Business Central (Edit in Excel on the General Journals page, or a configuration package for the
Gen. Journal Line table). NOTHING IS POSTED by this application.

Which adjustments become lines: accepted adjustments that need a cashbook entry:
  - bank credits not yet in the cashbook (direct credits)
  - bank debits not yet in the cashbook (bank charges, direct debits)
  - cashbook corrections (for example reversing a duplicate entry)
Deposits in transit and unpresented payments are timing differences that clear by themselves; bank
errors are for the bank to correct. They are listed as excluded, never journalled.

Line shape (Microsoft Learn, "Work with general journals"): a positive Amount is debited to the main
account and credited to the balancing account. The main account is the Business Central *bank account*
and the balancing account is the G/L account for the category, so Amount = the adjustment amount
(+ money into the bank, - money out).
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.agents.bank_reconciliation.reports.data import ReportData
from app.platform.exports import safe_text

JOURNAL_COMPONENTS = ("unrecorded_bank_credits", "unrecorded_bank_debits", "cashbook_corrections")
CATEGORIES = {"bank_charges": "Bank charges", "direct_debits": "Direct debits", "direct_credits": "Direct credits",
              "cashbook_corrections": "Cashbook corrections"}
ALL_COLUMNS = ("Journal Template Name", "Journal Batch Name", "Line No.", "Posting Date", "Document Type",
               "Document No.", "External Document No.", "Account Type", "Account No.", "Description", "Amount",
               "Bal. Account Type", "Bal. Account No.", "Currency Code")
DEFAULT_COLUMNS = ("Posting Date", "Document Type", "Document No.", "External Document No.", "Account Type",
                   "Account No.", "Description", "Amount", "Bal. Account Type", "Bal. Account No.")
TEXT_LIMITS = {"Document No.": 20, "External Document No.": 35, "Description": 100, "Account No.": 20,
               "Bal. Account No.": 20, "Journal Template Name": 10, "Journal Batch Name": 10}
CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/-]{0,19}$")


@dataclass(frozen=True)
class JournalOptions:
    bc_bank_account_no: str
    offset_accounts: dict[str, str | None]
    document_no_prefix: str = "BREC"
    posting_date: str = "transaction"            # transaction | period_end
    columns: tuple[str, ...] = DEFAULT_COLUMNS
    template_name: str | None = None
    batch_name: str | None = None
    file_format: str = "xlsx"                    # xlsx | csv
    csv_date_format: str = "%d/%m/%Y"


@dataclass(frozen=True)
class JournalLine:
    adjustment_id: str
    category: str
    posting_date: object
    document_no: str
    external_document_no: str | None
    description: str
    amount: Decimal
    bal_account_no: str | None

    def values(self, opts: JournalOptions, line_no: int, currency_code: str) -> dict:
        return {"Journal Template Name": opts.template_name or "", "Journal Batch Name": opts.batch_name or "",
                "Line No.": line_no * 10000, "Posting Date": self.posting_date, "Document Type": "",
                "Document No.": self.document_no, "External Document No.": self.external_document_no or "",
                "Account Type": "Bank Account", "Account No.": opts.bc_bank_account_no,
                "Description": self.description, "Amount": self.amount, "Bal. Account Type": "G/L Account",
                "Bal. Account No.": self.bal_account_no or "", "Currency Code": currency_code}


def validate_options(opts: JournalOptions) -> list[str]:
    errors = []
    if not CODE_RE.match(opts.bc_bank_account_no or ""):
        errors.append("Business Central bank account No. is required (up to 20 letters, digits, spaces or . _ / -).")
    if not re.fullmatch(r"[A-Za-z0-9]{1,8}", opts.document_no_prefix or ""):
        errors.append("Document No. prefix: 1 to 8 letters or digits.")
    for k, v in opts.offset_accounts.items():
        if k not in CATEGORIES:
            errors.append(f"Unknown offset account category '{k}'.")
        elif v and not CODE_RE.match(v):
            errors.append(f"Offset account for {CATEGORIES[k].lower()} is not a valid account No.")
    if opts.posting_date not in ("transaction", "period_end"):
        errors.append("Posting date must be 'transaction' or 'period_end'.")
    if not opts.columns or any(c not in ALL_COLUMNS for c in opts.columns) or len(set(opts.columns)) != len(opts.columns):
        errors.append("Columns must be a list of distinct Business Central general journal fields.")
    elif "Amount" not in opts.columns or "Account No." not in opts.columns:
        errors.append("The Amount and Account No. columns are always needed.")
    for name in ("template_name", "batch_name"):
        v = getattr(opts, name)
        if v and not re.fullmatch(r"[A-Za-z0-9_-]{1,10}", v):
            errors.append(f"{name.replace('_', ' ').capitalize()}: up to 10 letters, digits, _ or -.")
    if opts.file_format not in ("xlsx", "csv"):
        errors.append("File format must be xlsx or csv.")
    return errors


def build_lines(data: ReportData, opts: JournalOptions) -> tuple[list[JournalLine], dict]:
    rec = data.rec
    exc = {str(e["transaction_id"]): e for e in data.exceptions}
    accepted = [a for a in data.adjustments if a["status"] == "accepted" and a["component"] in JOURNAL_COMPONENTS]
    accepted.sort(key=lambda a: (JOURNAL_COMPONENTS.index(a["component"]),
                                 str(exc.get(a["transaction_id"] or "", {}).get("date", "")), a["id"]))
    yymm = f"{rec.period_end:%y%m}"
    lines: list[JournalLine] = []
    warnings: list[str] = []
    for n, a in enumerate(accepted, 1):
        e = exc.get(a["transaction_id"] or "")
        if a["component"] == "unrecorded_bank_credits":
            cat = "direct_credits"
        elif a["component"] == "cashbook_corrections":
            cat = "cashbook_corrections"
        else:
            cat = "bank_charges" if e and e["effective_classification"] == "bank_charge" else "direct_debits"
        when = e["date"] if (e and opts.posting_date == "transaction") else rec.period_end
        if when < rec.period_start or when > rec.period_end:
            when = rec.period_end
        lines.append(JournalLine(adjustment_id=a["id"], category=cat, posting_date=when,
                                 document_no=f"{opts.document_no_prefix.upper()}-{yymm}-{n:03d}",
                                 external_document_no=(e["reference"] or None)[:35] if e and e["reference"] else None,
                                 description=a["description"][:100], amount=Decimal(a["amount"]),
                                 bal_account_no=(opts.offset_accounts.get(cat) or None)))
    missing = sorted({CATEGORIES[ln.category] for ln in lines if not ln.bal_account_no})
    if missing:
        warnings.append("No balancing G/L account was given for: " + ", ".join(missing) + ". Those lines have an "
                        "empty Bal. Account No.; fill it in Business Central (or set a default balancing account on "
                        "the journal batch) before posting.")
    excluded = {}
    for a in data.adjustments:
        if a["component"] in JOURNAL_COMPONENTS and a["status"] == "accepted":
            continue
        reason = ("timing difference, clears by itself" if a["component"] in ("deposits_in_transit",
                                                                               "unpresented_payments")
                  else "bank error, for the bank to correct" if a["component"] == "bank_errors"
                  else f"not accepted, {a['status']}")
        key = (a["component_label"], reason)
        cnt, tot = excluded.get(key, (0, Decimal("0.00")))
        excluded[key] = (cnt + 1, tot + Decimal(a["amount"]))
    by_cat = {}
    for ln in lines:
        cnt, tot = by_cat.get(ln.category, (0, Decimal("0.00")))
        by_cat[ln.category] = (cnt + 1, tot + ln.amount)
    summary = {
        "lines": len(lines), "total": f"{sum((ln.amount for ln in lines), Decimal('0.00')):.2f}",
        "by_category": {CATEGORIES[k]: {"lines": c, "total": f"{t:.2f}"} for k, (c, t) in by_cat.items()},
        "excluded": [{"component": k[0], "reason": k[1], "count": c, "total": f"{t:.2f}"}
                     for k, (c, t) in sorted(excluded.items())],
        "adjustment_ids": [ln.adjustment_id for ln in lines], "warnings": warnings,
    }
    return lines, summary


def _currency_code(data: ReportData, base_currency: str) -> str:
    return "" if data.header["currency"] == base_currency else data.header["currency"]


def to_csv(lines: list[JournalLine], opts: JournalOptions, data: ReportData, base_currency: str) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(opts.columns)
    cc = _currency_code(data, base_currency)
    for i, ln in enumerate(lines, 1):
        v = ln.values(opts, i, cc)
        row = []
        for col in opts.columns:
            x = v[col]
            if col == "Posting Date":
                row.append(x.strftime(opts.csv_date_format))
            elif col == "Amount":
                row.append(f"{x:.2f}")
            elif col == "Line No.":
                row.append(str(x))
            else:
                row.append(safe_text(x) or "")
        w.writerow(row)
    return buf.getvalue().encode("utf-8-sig")


HOW_TO_USE = ("Review every line. Then, in Business Central, open General Journals, choose the batch, and use Edit "
              "in Excel to paste the rows of the General Journal sheet; or import them with a configuration package "
              "for the Gen. Journal Line table. Post only after checking.")
SIGNS = ("A positive Amount debits the bank account (money in) and credits the balancing G/L account; a negative "
         "Amount credits the bank account (money out).")
NOT_INCLUDED = ("Deposits in transit and unpresented payments (timing differences), bank errors (for the bank to "
                "correct) and adjustments that are not accepted.")


def to_xlsx(lines: list[JournalLine], opts: JournalOptions, data: ReportData, base_currency: str,
            summary: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "General Journal"
    head = PatternFill("solid", fgColor="E8EEF4")
    for i, col in enumerate(opts.columns, 1):
        c = ws.cell(row=1, column=i, value=col)
        c.font, c.fill = Font(bold=True), head
        ws.column_dimensions[get_column_letter(i)].width = {"Description": 50, "External Document No.": 22,
                                                            "Document No.": 18}.get(col, 16)
    cc = _currency_code(data, base_currency)
    for r, ln in enumerate(lines, 2):
        v = ln.values(opts, r - 1, cc)
        for i, col in enumerate(opts.columns, 1):
            x = v[col]
            if col == "Posting Date":
                c = ws.cell(row=r, column=i, value=x)
                c.number_format = "dd/mm/yyyy"
            elif col == "Amount":
                c = ws.cell(row=r, column=i, value=x)
                c.number_format = "0.00"
            elif col == "Line No.":
                ws.cell(row=r, column=i, value=x)
            else:
                ws.cell(row=r, column=i, value=safe_text(x) or None)
    ws.freeze_panes = "A2"

    info = wb.create_sheet("Read me")
    h = data.header
    rows = [("Business Central general journal lines (NOT POSTED)", None),
            ("Organisation", h["organisation"]), ("Bank", h["bank"]),
            ("Bank account", f"{h['account_name']} · {h['account_number']}"), ("Currency", h["currency"]),
            ("Reconciliation period", h["period_label"]), ("Preparation date", f"{h['prepared_at']:%d %b %Y %H:%M}"),
            ("Prepared by", h["prepared_by"]), ("Run ID", f"Run {h['run_number']} · {h['run_id']}"),
            ("Preparation status", h["preparation_status"]), ("Review and approval status", h["review_status"]),
            (None, None),
            ("Business Central bank account No.", opts.bc_bank_account_no),
            ("Lines", summary["lines"]), ("Total amount", Decimal(summary["total"])), (None, None),
            ("How to use", HOW_TO_USE), ("Signs", SIGNS), ("Not included", NOT_INCLUDED)]
    for w in summary["warnings"]:
        rows.append(("Warning", w))
    for ex in summary["excluded"]:
        rows.append(("Excluded", f"{ex['component']} ({ex['reason']}): {ex['count']} item(s), {ex['total']}"))
    for r, (a, b) in enumerate(rows, 1):
        if a is not None:
            info.cell(row=r, column=1, value=safe_text(a)).font = Font(bold=True, size=13 if r == 1 else 11)
        if b is not None:
            c = info.cell(row=r, column=2, value=b if isinstance(b, Decimal | int) else safe_text(b))
            if isinstance(b, Decimal):
                c.number_format = "#,##0.00;-#,##0.00"
    info.column_dimensions["A"].width = 34
    info.column_dimensions["B"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
