"""Bank Reconciliation import schemas: bank statements and cashbook (bank GL) extracts.

Header aliases are generic English column names seen across banking and ERP
exports. They are NOT claims about any specific bank's layout. Bank-specific,
versioned profiles (NCBA, KCB, Co-op, Equity) arrive in Phase 3 and will be
marked unverified until tested against real sample statements.
"""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.agents.bank_reconciliation.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    CashbookExtract,
    CashbookTransaction,
)
from app.core.errors import Conflict, ValidationFailed
from app.platform.ingestion.mapping import ParsedRow
from app.platform.ingestion.parsing import ParseError, is_blank, parse_amount, parse_date
from app.platform.ingestion.readers import RawTable
from app.platform.ingestion.schemas import FieldDef, TargetSchema, register_schema
from app.platform.ingestion.validation import check
from app.platform.models import ImportBatch, ImportRow, UploadedFile
from app.platform.repositories.tenant import TenantRepository
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

AGENT = "bank_reconciliation"
BANK_STATEMENT = f"{AGENT}.bank_statement"
CASHBOOK = f"{AGENT}.cashbook"
ZERO = Decimal("0.00")
MAX_PERIOD_DAYS = 400

_AMOUNT_FIELDS = (
    FieldDef("debit", "Debit", "money", aliases=("Debits", "Debit Amount", "Withdrawal", "Withdrawals", "Money Out",
                                                 "Paid Out", "Dr", "Debit (KES)"),
             help="Bank statement: money leaving the bank. Cashbook: increase in the bank GL."),
    FieldDef("credit", "Credit", "money", aliases=("Credits", "Credit Amount", "Deposit", "Deposits", "Money In",
                                                   "Paid In", "Cr", "Credit (KES)"),
             help="Bank statement: money entering the bank. Cashbook: decrease in the bank GL."),
    FieldDef("amount", "Amount", "money", aliases=("Transaction Amount", "Amt", "Amount (LCY)", "Amount LCY"),
             help="Single signed amount column (use instead of Debit/Credit)."),
    FieldDef("dc_indicator", "Debit/credit indicator", "text",
             aliases=("DR/CR", "CR/DR", "D/C", "Dr Cr", "Debit/Credit", "Sign"),
             help="Column holding CR/DR (or similar) next to a single Amount column."),
)

BANK_FIELDS = (
    FieldDef("transaction_date", "Transaction date", "date", required=True,
             aliases=("Trans Date", "Txn Date", "Tran Date", "Date", "Posting Date", "Post Date", "Booking Date",
                      "Transaction_Date")),
    FieldDef("value_date", "Value date", "date", aliases=("Val Date", "Effective Date", "Value_Date")),
    FieldDef("reference", "Reference", "text",
             aliases=("Ref", "Ref No", "Reference No", "Reference Number", "Cheque No", "Cheque Number", "Chq No",
                      "Transaction Reference", "Transaction Ref")),
    FieldDef("description", "Description", "text", required=True,
             aliases=("Narration", "Narrative", "Details", "Transaction Details", "Particulars", "Remarks",
                      "Transaction Description")),
    *_AMOUNT_FIELDS,
    FieldDef("balance", "Running balance", "money",
             aliases=("Balance", "Running Balance", "Book Balance", "Ledger Balance")),
    FieldDef("currency", "Currency", "text", aliases=("Ccy", "Currency Code", "Cur")),
)

CASHBOOK_FIELDS = (
    FieldDef("posting_date", "Posting date", "date", required=True,
             aliases=("Posting_Date", "Date", "Transaction Date", "Entry Date", "Document Date")),
    FieldDef("document_no", "Document No.", "text",
             aliases=("Document_No", "Document No", "Doc No", "Document Number", "Voucher No", "Voucher Number")),
    FieldDef("external_document_no", "External Document No.", "text",
             aliases=("External_Document_No", "External Document No", "External Doc No", "Ext Doc No",
                      "Cheque No", "Reference")),
    FieldDef("description", "Description", "text", required=True, aliases=("Narration", "Details", "Particulars")),
    *_AMOUNT_FIELDS,
    FieldDef("account_no", "Account No.", "text",
             aliases=("Account_No", "Account No", "G/L Account No", "GL Account No", "GL Account", "Account Number",
                      "Bank Account No", "Bank Account No."),
             help="G/L account number or, for Business Central bank ledger exports, the bank account code. Rows for "
                  "other accounts are excluded (kept as skipped)."),
    FieldDef("document_type", "Document type", "text", aliases=("Document Type", "Doc Type")),
    FieldDef("entry_no", "Entry No.", "text", aliases=("Entry No", "Entry No.", "Entry Number"),
             help="Unique ledger entry number from the accounting system (recommended)."),
    FieldDef("reversed", "Reversed", "text", aliases=("Reversed",),
             help="Business Central 'Reversed' flag; reversed entries are kept and flagged."),
    FieldDef("source_code", "Source code", "text", aliases=("Source Code",)),
    FieldDef("currency_code", "Currency code", "text", aliases=("Currency_Code", "Currency", "Ccy")),
    FieldDef("source_system", "Source system", "text", aliases=("Source_System", "Source System")),
    FieldDef("branch_code", "Branch code", "text", aliases=("Branch_Code", "Branch")),
)

BANK_SKIP = (r"\bopening\s+balance\b", r"\bclosing\s+balance\b", r"\bbalance\s+(b/f|c/f|brought|carried)\b",
             r"\bbrought\s+forward\b", r"\bcarried\s+forward\b", r"^\s*(sub[- ]?)?totals?\b")
CASHBOOK_SKIP = (r"\bopening\s+balance\b", r"\bclosing\s+balance\b", r"^\s*(sub[- ]?)?totals?\b")
_OPENING_ROW = re.compile(r"opening\s+balance|balance\s+b/f|brought\s+forward", re.IGNORECASE)
_CLOSING_ROW = re.compile(r"closing\s+balance|balance\s+c/f|carried\s+forward", re.IGNORECASE)


# --- context ---------------------------------------------------------------------------------------
def _money(v, label: str) -> Decimal | None:
    if is_blank(v):
        return None
    try:
        amt, ind = parse_amount(v)
    except ParseError as exc:
        raise ValidationFailed(f"{label}: {exc}") from exc
    return -amt if ind == "DR" else amt


def _resolve(db: Session, ctx: OrgContext, data: dict, *, cashbook: bool) -> dict:
    try:
        account_id = uuid.UUID(str(data.get("bank_account_id")))
    except ValueError as exc:
        raise ValidationFailed("Choose a bank account") from exc
    acct = TenantRepository(db, BankAccount, ctx.organisation_id).get(account_id)
    if acct.status == "closed":
        raise ValidationFailed("This bank account is closed")
    try:
        start = parse_date(data.get("period_start"), date_format="%Y-%m-%d")
        end = parse_date(data.get("period_end"), date_format="%Y-%m-%d")
    except ParseError as exc:
        raise ValidationFailed("Period dates must be YYYY-MM-DD") from exc
    if not start or not end:
        raise ValidationFailed("Enter the period start and end dates")
    if start > end:
        raise ValidationFailed("Invalid period: the start date is after the end date")
    # "Today" anywhere in the world: servers run on UTC, and the latest time zone is UTC+14.
    if end > (datetime.now(UTC) + timedelta(hours=14)).date():
        raise ValidationFailed("Invalid period: the end date is in the future")
    if (end - start).days > MAX_PERIOD_DAYS:
        raise ValidationFailed(f"Invalid period: longer than {MAX_PERIOD_DAYS} days")
    if cashbook and acct.cashbook_account is None:
        raise ValidationFailed("Link this bank account to its cashbook GL account before importing a cashbook")
    opening = _money(data.get("opening_balance"), "Opening balance")
    closing = _money(data.get("closing_balance"), "Closing balance")
    return {
        "bank_account_id": str(acct.id), "bank_name": acct.bank_name, "account_number": acct.account_number,
        "account_name": acct.account_name, "currency": acct.currency,
        "period_start": start.isoformat(), "period_end": end.isoformat(),
        "declared_opening": None if opening is None else str(opening),
        "declared_closing": None if closing is None else str(closing),
        "cashbook_account_id": str(acct.cashbook_account_id) if acct.cashbook_account_id else None,
        "gl_account_no": acct.cashbook_account.gl_account_no if acct.cashbook_account else None,
        "gl_account_codes": ([acct.cashbook_account.gl_account_no, *(acct.cashbook_account.external_codes or [])]
                             if acct.cashbook_account else []),
        "bank_code": acct.bank_code,
        "account_opening_balance": str(acct.opening_balance),
    }


def resolve_bank_context(db, ctx, data):
    from app.agents.bank_reconciliation.services.profiles import resolve

    c = _resolve(db, ctx, data, cashbook=False)
    prof = resolve(db, data.get("bank_profile") or None, c["bank_code"])
    c["bank_profile"] = {"code": prof.code, "version": prof.version, "name": prof.name, "bank_code": prof.bank_code,
                         "validation_status": prof.validation_status, "formats": list(prof.formats)}
    c["mapping_defaults"] = prof.mapping_defaults
    c["reader_options"] = prof.reader_options
    return c


def resolve_cashbook_context(db, ctx, data):
    return _resolve(db, ctx, data, cashbook=True)


# --- row normalisation ------------------------------------------------------------------------------
def _in_period(pr: ParsedRow, field: str, label: str, ctx: dict) -> None:
    d = pr.normalised.get(field)
    if d and not (ctx["period_start"] <= d <= ctx["period_end"]):
        pr.add("error", "statement_period", f"{label} {d} is outside the period {ctx['period_start']} to "
                                            f"{ctx['period_end']}", field)


def _currency(pr: ParsedRow, field: str, ctx: dict) -> None:
    cur = (pr.normalised.get(field) or "").upper().strip()
    if cur in {"KSH", "KSHS"}:
        cur = "KES"
    if cur and cur != ctx["currency"]:
        pr.add("error", "currency", f"Currency {cur} does not match the account currency {ctx['currency']}", field)
    pr.normalised[field] = ctx["currency"]


def normalise_bank_row(pr: ParsedRow, ctx: dict) -> None:
    if "debit" in pr.normalised:
        # Bank statement: credit = money in (+), debit = money out (-).
        pr.normalised["signed_amount"] = str(Decimal(pr.normalised["credit"]) - Decimal(pr.normalised["debit"]))
    _in_period(pr, "transaction_date", "Transaction date", ctx)
    _currency(pr, "currency", ctx)
    if not pr.normalised.get("reference"):
        pr.add("warning", "references", "No reference on this transaction; matching will rely on amount, date and "
                                        "description", "reference")


def normalise_cashbook_row(pr: ParsedRow, ctx: dict) -> None:
    acct_no = (pr.normalised.get("account_no") or "").strip()
    codes = {c.strip().upper() for c in (ctx.get("gl_account_codes") or [ctx.get("gl_account_no")]) if c}
    if acct_no and codes and acct_no.upper() not in codes:
        pr.skip_reason = (f"Entry for GL account {acct_no}; this import is for GL account {ctx['gl_account_no']}"
                          + (f" (also known as {', '.join(sorted(codes - {ctx['gl_account_no'].upper()}))})"
                             if len(codes) > 1 else ""))
        return
    if (pr.normalised.get("reversed") or "").strip().lower() in {"yes", "true", "1", "y"}:
        pr.add("warning", "reversals", "Reversed entry (Business Central 'Reversed' = Yes). It is kept; it and its "
                                       "reversing entry net to zero in the cashbook", "reversed")
    if "debit" in pr.normalised:
        # Bank GL: debit = increase in the bank asset (+), credit = decrease (-).
        pr.normalised["signed_amount"] = str(Decimal(pr.normalised["debit"]) - Decimal(pr.normalised["credit"]))
    _in_period(pr, "posting_date", "Posting date", ctx)
    _currency(pr, "currency_code", ctx)
    if not pr.normalised.get("document_no") and not pr.normalised.get("external_document_no"):
        pr.add("warning", "references", "No document number or external document number", "document_no")


# --- batch validation ---------------------------------------------------------------------------------
ROW_CHECKS = (
    ("statement_period", "Transactions within the period"),
    ("currency", "Currency matches the account"),
    ("references", "References present"),
)
CASHBOOK_ROW_CHECKS = (("reversals", "Reversed entries identified"), *ROW_CHECKS)


def _dup_file_check(db, ctx, batch: ImportBatch, f: UploadedFile) -> dict:
    prev = db.execute(
        select(ImportBatch.id, ImportBatch.accepted_at).join(UploadedFile, UploadedFile.id == ImportBatch.uploaded_file_id)
        .where(ImportBatch.organisation_id == ctx.organisation_id, ImportBatch.target_schema == batch.target_schema,
               ImportBatch.status == "accepted", UploadedFile.sha256 == f.sha256, ImportBatch.id != batch.id)).first()
    if prev:
        return check("duplicate_file", "File not previously imported", "error",
                     f"This exact file was already accepted on {prev.accepted_at:%d %b %Y} (import {prev.id})")
    return check("duplicate_file", "File not previously imported", "passed", "No earlier import of this file")


def _ambiguity_check(rows: list[ParsedRow]) -> dict:
    dated = [r for r in rows if r.status != "skipped" and any(k.endswith("_date") and v for k, v in r.normalised.items())]
    amb = [r for r in dated if r.normalised.get("_ambiguous_dates")]
    if dated and len(amb) == len(dated):
        return check("date_format", "Date format unambiguous", "warning",
                     "Every date could be read either day-first or month-first. They were read day-first "
                     "(DD/MM/YYYY). Set an explicit date format in the mapping if that is wrong.",
                     [r.row_number for r in amb])
    return check("date_format", "Date format unambiguous", "passed", "Dates can be read unambiguously")


def _included(rows):
    return [r for r in rows if r.status in ("valid", "warning", "rejected") and "signed_amount" in r.normalised]


def _totals(rows) -> tuple[Decimal, Decimal]:
    inc = [r for r in rows if r.status in ("valid", "warning") and "signed_amount" in r.normalised]
    return (sum((Decimal(r.normalised["debit"]) for r in inc), ZERO),
            sum((Decimal(r.normalised["credit"]) for r in inc), ZERO))


def _overlap_check(db, ctx, model, context: dict, label: str) -> dict:
    acct = uuid.UUID(context["bank_account_id"])
    start, end = date.fromisoformat(context["period_start"]), date.fromisoformat(context["period_end"])
    hit = db.scalars(select(model).where(model.organisation_id == ctx.organisation_id, model.bank_account_id == acct,
                                         and_(model.period_start <= end, model.period_end >= start))).first()
    if hit:
        return check("period_overlap", f"No overlap with earlier {label}s", "error",
                     f"The period overlaps an accepted {label} for {hit.period_start:%d %b %Y} to "
                     f"{hit.period_end:%d %b %Y}. Importing it again would duplicate transactions.")
    return check("period_overlap", f"No overlap with earlier {label}s", "passed", "No overlapping accepted imports")


def _previous(db, ctx, model, context: dict):
    acct = uuid.UUID(context["bank_account_id"])
    start = date.fromisoformat(context["period_start"])
    return db.scalars(select(model).where(model.organisation_id == ctx.organisation_id, model.bank_account_id == acct,
                                          model.period_end < start).order_by(model.period_end.desc())).first()


def _balance_from_skipped(rows: list[ParsedRow], table: RawTable, mapping_col: str | None, pattern) -> Decimal | None:
    if not mapping_col:
        return None
    for r in rows:
        if r.skip_reason and pattern.search(" ".join(r.raw.values())):
            v = r.raw.get(mapping_col)
            try:
                amt, ind = parse_amount(v)
            except ParseError:
                continue
            if amt is not None:
                return -amt if ind == "DR" else amt
    return None


_ACCT_LABEL = re.compile(r"\b(?:account|acct|a/c)\s*(?:no\.?|number|num|#)?\s*[:.\-]?\s*([0-9][0-9 \-]{5,})", re.IGNORECASE)


def _account_check(c: dict, preamble: list[str], meta: dict | None = None) -> dict:
    """Confirm the statement belongs to the chosen account: structured account field first, then header text."""
    title = "Account number confirmed"
    digits = re.sub(r"\D", "", c["account_number"])
    file_acct = (meta or {}).get("account")
    if file_acct:
        fd = re.sub(r"\D", "", file_acct)
        if digits and (fd.endswith(digits) or digits.endswith(fd) and len(fd) >= 6):
            return check("account_number", title, "passed", f"Statement account {file_acct} matches")
        return check("account_number", title, "error",
                     f"The statement is for account {file_acct}, but this import is for {c['bank_name']} "
                     f"{c['account_number']}. Choose the correct bank account.")
    text = " ".join(preamble)
    labelled = [re.sub(r"\D", "", m.group(1)) for m in _ACCT_LABEL.finditer(text)]
    if digits and digits in re.sub(r"\D", "", text):
        return check("account_number", title, "passed", "Account number found in the statement header")
    if labelled:
        return check("account_number", title, "error",
                     f"The statement header shows account {labelled[0]}, but this import is for {c['bank_name']} "
                     f"{c['account_number']}. Choose the correct bank account.")
    return check("account_number", title, "warning",
                 f"No account number was found in the file header. Confirm this statement belongs to "
                 f"{c['bank_name']} {c['account_number']}.")


def _profile_checks(c: dict, f: UploadedFile, table: RawTable, meta: dict) -> list[dict]:
    from app.agents.bank_reconciliation import bank_profiles as bp

    out = []
    prof = c.get("bank_profile") or {}
    status = prof.get("validation_status")
    if status == bp.UNVERIFIED:
        out.append(check("bank_profile", "Bank profile", "info",
                         f"Using the {prof['name']} profile v{prof['version']}. It is UNVERIFIED: it has not yet been "
                         "tested against real statements from this bank, so rely on the balance checks, not the "
                         "profile, to confirm the file was read correctly."))
    elif prof:
        out.append(check("bank_profile", "Bank profile", "passed",
                         f"Using the {prof['name']} profile v{prof['version']} ({status})"))
    fmt = f.detected_format
    if prof and fmt not in prof.get("formats", []) and prof.get("code") != "generic":
        out.append(check("bank_format", "Format expected for this bank", "warning",
                         f"{fmt.upper()} is not among the formats expected from {prof['name']} "
                         f"({', '.join(x.upper() for x in prof['formats'])}). Check the file came from this bank."))
    # Only the statement header (text above the transaction table) and structured bank identifiers are used:
    # transaction narratives often name other banks ("transfer to NCBA").
    text = "\n".join([*table.preamble, f.original_filename])
    detected, kind, evidence = bp.detect(text, meta.get("bank_identifier"))
    if detected is None:
        out.append(check("bank_detected", "Bank identified from the file", "info",
                         "The issuing bank could not be identified from the file" +
                         (f" (several banks named: {evidence})" if kind == "ambiguous" else "")))
    elif prof.get("bank_code") == "OTHER":
        out.append(check("bank_detected", "Bank identified from the file", "info",
                         f"The file looks like {detected.name} ({evidence}); the generic profile was used"))
    elif detected.bank_code == prof.get("bank_code"):
        out.append(check("bank_detected", "Bank identified from the file", "passed",
                         f"{detected.name} identified by {evidence}"))
    else:
        out.append(check("bank_detected", "Bank identified from the file", "error" if kind == "bic" else "warning",
                         f"The file appears to be from {detected.name} ({evidence}), but this import uses the "
                         f"{prof.get('name')} profile. Check the bank account and the file."))
    if meta.get("currency") and meta["currency"] != c["currency"]:
        out.append(check("statement_currency", "Statement currency matches the account", "error",
                         f"The statement currency is {meta['currency']}, but the account currency is {c['currency']}"))
    for i, w in enumerate(meta.get("warnings") or []):
        out.append(check(f"statement_note_{i + 1}", "Statement file note", "warning", w))
    review = (meta.get("extraction") or {}).get("ocr_review_rows")
    if review is not None:
        out.append(check("ocr_review", "OCR text confidence", "warning" if review else "passed",
                         f"{len(review)} row(s) contain characters OCR read with low confidence. Amounts are proven "
                         "by the balance checks, but compare references and descriptions on these rows with the PDF."
                         if review else "All OCR text was read with good confidence", review))
    return out


def _extraction_check(f: UploadedFile, meta: dict, checks: list[dict]) -> dict:
    """PDF and OCR extraction is only trusted when the balance proofs succeed (uncertain extraction is never
    accepted silently)."""
    title = "Extraction verified"
    ext = meta.get("extraction") or {}
    method = ext.get("method", f.detected_format)
    if f.detected_format not in ("pdf",):
        return check("extraction", title, "passed", f"Read from a structured or tabular file ({method})")
    levels = {c["check"]: c["level"] for c in checks}
    running_ok = levels.get("running_balance") == "passed"
    closing_ok = levels.get("closing_balance") == "passed"
    conf = ext.get("confidence", "low")
    detail = f"method {method}, layout confidence {conf}"
    if ext.get("ocr_pages"):
        detail += f", OCR pages {ext['ocr_pages']}, mean OCR confidence {ext.get('ocr_mean_confidence', '?')}%"
    if running_ok and closing_ok:
        return check("extraction", title, "passed",
                     f"Every running balance and the closing balance agree with the extracted rows ({detail})")
    if closing_ok and levels.get("running_balance") != "error":
        return check("extraction", title, "warning",
                     f"Totals agree with the closing balance, but there is no running balance to verify each row "
                     f"({detail}). Review the rows against the PDF.")
    return check("extraction", title, "error",
                 f"The extracted rows could not be proven against the statement balances ({detail}). Map a running "
                 "balance column and enter the opening and closing balances, or correct the mapping; uncertain "
                 "PDF/OCR extractions are never accepted.")


def validate_bank_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                        rows: list[ParsedRow]) -> dict:
    c = batch.context
    tol = Decimal(SettingsService(db).value(ctx.organisation_id, f"{AGENT}.import.running_balance_tolerance"))
    checks = [_dup_file_check(db, ctx, batch, f), _overlap_check(db, ctx, BankStatement, c, "statement"),
              _ambiguity_check(rows)]

    meta = table.meta or {}
    checks.append(_account_check(c, table.preamble, meta))
    checks += _profile_checks(c, f, table, meta)

    inc = _included(rows)
    balance_col = (batch.mapping or {}).get("columns", {}).get("balance")
    has_balance = any(r.normalised.get("balance") for r in inc)
    chrono = list(inc)
    if len(chrono) > 1 and chrono[0].normalised.get("transaction_date", "") > chrono[-1].normalised.get(
            "transaction_date", ""):
        chrono.reverse()  # statement printed newest-first

    declared_open = Decimal(c["declared_opening"]) if c.get("declared_opening") else None
    declared_close = Decimal(c["declared_closing"]) if c.get("declared_closing") else None
    row_open = _balance_from_skipped(rows, table, balance_col, _OPENING_ROW)
    row_close = _balance_from_skipped(rows, table, balance_col, _CLOSING_ROW)
    derived_open = None
    if has_balance and chrono and chrono[0].normalised.get("balance"):
        derived_open = Decimal(chrono[0].normalised["balance"]) - Decimal(chrono[0].normalised["signed_amount"])

    # Opening balance: every available source must agree.
    file_open = Decimal(meta["opening_balance"]) if meta.get("opening_balance") else None
    file_close = Decimal(meta["closing_balance"]) if meta.get("closing_balance") else None
    candidates = {k: v for k, v in (("entered", declared_open), ("statement file", file_open),
                                    ("opening balance row", row_open),
                                    ("first transaction", derived_open)) if v is not None}
    opening = next(iter(candidates.values()), None)
    disagree = len(set(candidates.values())) > 1
    prev = _previous(db, ctx, BankStatement, c)
    if disagree:
        checks.append(check("opening_balance", "Opening balance consistent", "error",
                            "Opening balance sources disagree: " + ", ".join(f"{k} {v:,.2f}" for k, v in candidates.items())))
    elif opening is None:
        checks.append(check("opening_balance", "Opening balance consistent", "warning",
                            "No opening balance was entered or found in the file, so balances cannot be verified"))
    elif prev and prev.closing_balance is not None and prev.closing_balance != opening:
        checks.append(check("opening_balance", "Opening balance consistent", "error",
                            f"Opening balance {opening:,.2f} does not equal the closing balance {prev.closing_balance:,.2f}"
                            f" of the previous statement ({prev.period_end:%d %b %Y})"))
    elif not prev and Decimal(c["account_opening_balance"]) != opening:
        checks.append(check("opening_balance", "Opening balance consistent", "warning",
                            f"First statement for this account: opening balance {opening:,.2f} differs from the "
                            f"account's recorded opening balance {Decimal(c['account_opening_balance']):,.2f}"))
    else:
        checks.append(check("opening_balance", "Opening balance consistent", "passed",
                            f"Opening balance {opening:,.2f}" + (" agrees with the previous statement" if prev else "")))
    if prev and (date.fromisoformat(c["period_start"]) - prev.period_end).days > 1:
        checks.append(check("statement_gap", "No gap since the previous statement", "warning",
                            f"The previous accepted statement ended {prev.period_end:%d %b %Y}; this one starts "
                            f"{c['period_start']}. Transactions in between are not covered."))

    # Running balance: walk rows in chronological order, resynchronising after each break.
    if has_balance:
        bad = []
        running = opening if opening is not None else None
        for r in chrono:
            signed = Decimal(r.normalised["signed_amount"])
            bal = r.normalised.get("balance")
            if running is not None:
                running += signed
            if bal is None:
                continue
            bal = Decimal(bal)
            if running is not None and abs(running - bal) > tol:
                bad.append((r.row_number, running, bal))
            running = bal
        if bad:
            rn, exp, got = bad[0]
            checks.append(check("running_balance", "Running balances agree", "error",
                                f"{len(bad)} row(s) where the running balance does not follow from the previous row. "
                                f"First: row {rn}, expected {exp:,.2f}, statement shows {got:,.2f}. A transaction may "
                                "be missing or mis-read.", [b[0] for b in bad]))
        else:
            checks.append(check("running_balance", "Running balances agree", "passed",
                                "Every running balance follows from the previous row"))
    elif file_open is not None and file_close is not None:
        checks.append(check("running_balance", "Running balances agree", "passed",
                            "Structured statement without per-line balances: completeness is proven by the opening "
                            "and closing balances in the file (see Closing balance)"))
    else:
        checks.append(check("running_balance", "Running balances agree", "warning",
                            "No running balance column is mapped, so missing transactions cannot be detected row by row"))

    debits, credits = _totals(rows)
    last_balance = Decimal(chrono[-1].normalised["balance"]) if has_balance and chrono and chrono[-1].normalised.get(
        "balance") else None
    closes = {k: v for k, v in (("entered", declared_close), ("statement file", file_close),
                                ("closing balance row", row_close),
                                ("last running balance", last_balance)) if v is not None}
    computed = opening + credits - debits if opening is not None else None
    closing = next(iter(closes.values()), computed)
    if len(set(closes.values())) > 1:
        checks.append(check("closing_balance", "Closing balance agrees", "error",
                            "Closing balance sources disagree: " + ", ".join(f"{k} {v:,.2f}" for k, v in closes.items())))
    elif computed is not None and closes and computed != closing:
        checks.append(check("closing_balance", "Closing balance agrees", "error",
                            f"Opening {opening:,.2f} + credits {credits:,.2f} - debits {debits:,.2f} = {computed:,.2f}, "
                            f"but the statement closing balance is {closing:,.2f} (difference "
                            f"{closing - computed:,.2f})"))
    elif computed is None or not closes:
        checks.append(check("closing_balance", "Closing balance agrees", "warning",
                            "Enter the statement's opening and closing balances so the totals can be verified"))
    else:
        checks.append(check("closing_balance", "Closing balance agrees", "passed",
                            f"Opening + credits - debits = closing balance {closing:,.2f}"))

    checks.append(_extraction_check(f, meta, checks))
    dates = sorted(r.normalised["transaction_date"] for r in inc if r.normalised.get("transaction_date"))
    return {"row_checks": ROW_CHECKS, "checks": checks, "summary": {
        "opening_balance": None if opening is None else str(opening),
        "closing_balance": None if closing is None else str(closing),
        "total_debits": str(debits), "total_credits": str(credits), "net_movement": str(credits - debits),
        "first_date": dates[0] if dates else None, "last_date": dates[-1] if dates else None}}


def validate_cashbook_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                            rows: list[ParsedRow]) -> dict:
    c = batch.context
    checks = [_dup_file_check(db, ctx, batch, f), _overlap_check(db, ctx, CashbookExtract, c, "cashbook extract"),
              _ambiguity_check(rows)]
    other = [r.row_number for r in rows if r.skip_reason and r.skip_reason.startswith("Entry for GL account")]
    checks.append(check("gl_account", "Entries belong to the linked GL account", "info" if other else "passed",
                        f"{len(other)} row(s) for other GL accounts were excluded (kept as skipped rows)" if other else
                        f"All entries are for GL account {c.get('gl_account_no')} or carry no account number",
                        other))
    debits, credits = _totals(rows)
    net = debits - credits  # GL view: debits increase the bank balance
    opening = Decimal(c["declared_opening"]) if c.get("declared_opening") else None
    closing = Decimal(c["declared_closing"]) if c.get("declared_closing") else None
    prev = _previous(db, ctx, CashbookExtract, c)
    if opening is None:
        checks.append(check("opening_balance", "Opening balance consistent", "warning",
                            "Enter the cashbook opening balance for the period; the reconciliation needs it"))
    elif prev and prev.closing_balance is not None and prev.closing_balance != opening:
        checks.append(check("opening_balance", "Opening balance consistent", "error",
                            f"Opening balance {opening:,.2f} does not equal the previous cashbook closing balance "
                            f"{prev.closing_balance:,.2f} ({prev.period_end:%d %b %Y})"))
    else:
        checks.append(check("opening_balance", "Opening balance consistent", "passed", f"Opening balance {opening:,.2f}"))
    if opening is not None and closing is not None:
        computed = opening + net
        checks.append(check("closing_balance", "Closing balance agrees", "passed" if computed == closing else "error",
                            f"Opening + debits - credits = closing balance {closing:,.2f}" if computed == closing else
                            f"Opening {opening:,.2f} + debits {debits:,.2f} - credits {credits:,.2f} = {computed:,.2f}, "
                            f"but the closing balance entered is {closing:,.2f} (difference {closing - computed:,.2f})"))
    else:
        checks.append(check("closing_balance", "Closing balance agrees", "warning",
                            "Enter both opening and closing balances so the cashbook movement can be verified"))
        closing = closing if closing is not None else (opening + net if opening is not None else None)
    dates = sorted(r.normalised["posting_date"] for r in rows
                   if r.status in ("valid", "warning") and r.normalised.get("posting_date"))
    return {"row_checks": CASHBOOK_ROW_CHECKS, "checks": checks, "summary": {
        "opening_balance": None if opening is None else str(opening),
        "closing_balance": None if closing is None else str(closing),
        "total_debits": str(debits), "total_credits": str(credits), "net_movement": str(net),
        "first_date": dates[0] if dates else None, "last_date": dates[-1] if dates else None}}


# --- commit -------------------------------------------------------------------------------------------
def _d(v) -> Decimal | None:
    return None if v in (None, "") else Decimal(v)


def _date(v) -> date | None:
    return date.fromisoformat(v) if v else None


def commit_bank(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    c, s = batch.context, batch.summary
    if _overlap_check(db, ctx, BankStatement, c, "statement")["level"] == "error":
        raise Conflict("Another statement covering this period was accepted in the meantime")
    stmt = BankStatement(organisation_id=ctx.organisation_id, bank_account_id=uuid.UUID(c["bank_account_id"]),
                         import_batch_id=batch.id, source_file_id=f.id,
                         period_start=_date(c["period_start"]), period_end=_date(c["period_end"]), currency=c["currency"],
                         opening_balance=_d(s.get("opening_balance")), closing_balance=_d(s.get("closing_balance")),
                         total_debits=_d(s["total_debits"]), total_credits=_d(s["total_credits"]),
                         transaction_count=len(rows), source_format=f.detected_format,
                         bank_profile_code=(c.get("bank_profile") or {}).get("code"),
                         bank_profile_version=(c.get("bank_profile") or {}).get("version"),
                         statement_reference=((batch.table_meta.get("statement") or {}).get("statement_reference")
                                              or None))
    db.add(stmt)
    db.flush()
    db.add_all([BankTransaction(
        organisation_id=ctx.organisation_id, bank_account_id=stmt.bank_account_id, statement_id=stmt.id,
        source_file_id=f.id, import_batch_id=batch.id, import_row_id=r.id, source_row_number=r.row_number,
        transaction_date=_date(r.normalised["transaction_date"]), value_date=_date(r.normalised.get("value_date")),
        reference=(r.normalised.get("reference") or None) and r.normalised["reference"][:200],
        description=r.normalised.get("description"), debit=_d(r.normalised["debit"]), credit=_d(r.normalised["credit"]),
        signed_amount=_d(r.normalised["signed_amount"]), currency=r.normalised["currency"],
        running_balance=_d(r.normalised.get("balance")), original_values=r.raw, normalised_values=r.normalised,
        validation_status=r.status) for r in rows])
    db.flush()
    return {"statement_id": str(stmt.id), "transactions": len(rows)}


def commit_cashbook(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    c, s = batch.context, batch.summary
    if _overlap_check(db, ctx, CashbookExtract, c, "cashbook extract")["level"] == "error":
        raise Conflict("Another cashbook extract covering this period was accepted in the meantime")
    ext = CashbookExtract(organisation_id=ctx.organisation_id, bank_account_id=uuid.UUID(c["bank_account_id"]),
                          cashbook_account_id=uuid.UUID(c["cashbook_account_id"]) if c.get("cashbook_account_id") else None,
                          import_batch_id=batch.id, source_file_id=f.id,
                          period_start=_date(c["period_start"]), period_end=_date(c["period_end"]), currency=c["currency"],
                          opening_balance=_d(s.get("opening_balance")), closing_balance=_d(s.get("closing_balance")),
                          total_debits=_d(s["total_debits"]), total_credits=_d(s["total_credits"]),
                          transaction_count=len(rows))
    db.add(ext)
    db.flush()
    db.add_all([CashbookTransaction(
        organisation_id=ctx.organisation_id, bank_account_id=ext.bank_account_id, extract_id=ext.id,
        source_file_id=f.id, import_batch_id=batch.id, import_row_id=r.id, source_row_number=r.row_number,
        posting_date=_date(r.normalised["posting_date"]), document_no=_cut(r.normalised.get("document_no"), 100),
        external_document_no=_cut(r.normalised.get("external_document_no"), 100),
        description=r.normalised.get("description"), debit=_d(r.normalised["debit"]), credit=_d(r.normalised["credit"]),
        signed_amount=_d(r.normalised["signed_amount"]), currency=r.normalised["currency_code"],
        account_no=_cut(r.normalised.get("account_no"), 50), source_system=_cut(r.normalised.get("source_system"), 100),
        branch_code=_cut(r.normalised.get("branch_code"), 50), original_values=r.raw, normalised_values=r.normalised,
        validation_status=r.status) for r in rows])
    db.flush()
    return {"extract_id": str(ext.id), "transactions": len(rows)}


def _cut(v, n):
    return v[:n] if v else None


# --- registration ---------------------------------------------------------------------------------------
def register() -> None:
    register_schema(TargetSchema(
        code=BANK_STATEMENT, agent_code=AGENT, name="Bank statement",
        description="Transactions from the bank's statement for one account and period.",
        fields=BANK_FIELDS, default_skip_patterns=BANK_SKIP,
        template_columns=("Transaction_Date", "Value_Date", "Reference", "Description", "Debit", "Credit", "Balance"),
        template_notes=("Debit = money leaving the bank; Credit = money entering the bank.",
                        "Dates as DD/MM/YYYY or YYYY-MM-DD. Amounts without currency symbols.",
                        "Balance is the running balance after each transaction (recommended)."),
        resolve_context=resolve_bank_context, normalise_row=normalise_bank_row,
        validate_batch=validate_bank_batch, commit=commit_bank))
    register_schema(TargetSchema(
        code=CASHBOOK, agent_code=AGENT, name="Cashbook (bank GL)",
        description="Entries posted to the bank's GL account in the SACCO's books for the period.",
        fields=CASHBOOK_FIELDS, default_skip_patterns=CASHBOOK_SKIP,
        template_columns=("Posting_Date", "Document_No", "External_Document_No", "Description", "Debit", "Credit",
                          "Account_No", "Currency_Code", "Amount", "Source_System", "Branch_Code"),
        template_notes=("Debit = increase in the bank GL (e.g. deposit); Credit = decrease (e.g. payment).",
                        "Fill either Debit and Credit, or Amount (positive = debit, negative = credit), not both.",
                        "Account_No should be the bank GL account number (rows for other accounts are excluded).",
                        "Dates as DD/MM/YYYY or YYYY-MM-DD. Amounts without currency symbols."),
        extra={"signed_positive_means": "debit"},
        resolve_context=resolve_cashbook_context, normalise_row=normalise_cashbook_row,
        validate_batch=validate_cashbook_batch, commit=commit_cashbook))
