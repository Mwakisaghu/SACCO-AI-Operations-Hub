"""Financial Reporting import types, built on the platform import pipeline (upload -> map -> validate ->
accept). Each source row is kept with its status and reasons; nothing is accepted while a check fails.

Header aliases are generic accounting column names, including names Business Central and NAV use
(No., Name, Net Change, Balance at Date, Income/Balance, Account Category...). They are suggestions
for the mapping, not claims about any particular export: confirm the mapping on the first upload and
save it as a profile.

Amounts are signed debit-positive internally. A signed column may carry CR/DR markers or brackets.
Blank amount cells in a mapped column are read as zero (exports leave zero balances blank).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.models import (
    FrAccount,
    FrAccountMapping,
    FrAssetRegister,
    FrBalance,
    FrDataset,
    FrFixedAsset,
    FrGlEntry,
    FrLoan,
    FrLoanPortfolio,
)
from app.core.errors import ValidationFailed
from app.platform.ingestion.mapping import ParsedRow
from app.platform.ingestion.parsing import ParseError, clean_text, is_blank, parse_amount, parse_date
from app.platform.ingestion.readers import RawTable
from app.platform.ingestion.schemas import FieldDef, TargetSchema, register_schema
from app.platform.ingestion.validation import check
from app.platform.models import ImportBatch, ImportRow, Organisation, UploadedFile
from app.platform.services.context import OrgContext

AGENT = "financial_reporting"
CHART = f"{AGENT}.chart_of_accounts"
TRIAL_BALANCE = f"{AGENT}.trial_balance"
GL_ENTRIES = f"{AGENT}.gl_entries"
FIXED_ASSETS = f"{AGENT}.fixed_assets"
LOAN_PORTFOLIO = f"{AGENT}.loan_portfolio"
ACCOUNT_MAPPING = f"{AGENT}.account_mapping"
ZERO = Decimal("0.00")
MAX_PERIOD_DAYS = 400
DIMS = ("branch", "department", "cost_centre", "dimension_1", "dimension_2")

ACCOUNT_NO = FieldDef("account_no", "Account No.", "text", required=True,
                      aliases=("No.", "No", "Account No", "Account Number", "G/L Account No.", "G/L Account No",
                               "GL Account No", "GL Account", "Account Code", "GL Code", "Account"))
ACCOUNT_NAME = FieldDef("account_name", "Account name", "text",
                        aliases=("Name", "Account Name", "G/L Account Name", "Account Description"))
DIM_FIELDS = (
    FieldDef("branch", "Branch", "text", aliases=("Branch Code", "Branch_Code")),
    FieldDef("department", "Department", "text", aliases=("Department Code", "Dept")),
    FieldDef("cost_centre", "Cost centre", "text", aliases=("Cost Center", "Cost Centre Code", "Cost Center Code")),
    FieldDef("dimension_1", "Global dimension 1", "text",
             aliases=("Global Dimension 1 Code", "Shortcut Dimension 1 Code", "Global Dimension 1", "Dimension 1")),
    FieldDef("dimension_2", "Global dimension 2", "text",
             aliases=("Global Dimension 2 Code", "Shortcut Dimension 2 Code", "Global Dimension 2", "Dimension 2")),
)
CURRENCY = FieldDef("currency", "Currency", "text", aliases=("Currency Code", "Ccy"),
                    help="Optional. Must match the organisation's currency (amounts are not converted).")

TB_FIELDS = (
    ACCOUNT_NO, ACCOUNT_NAME,
    FieldDef("opening_debit", "Opening balance: debit", "money",
             aliases=("Opening Debit", "Debit Opening", "Opening Balance Debit", "Beginning Debit")),
    FieldDef("opening_credit", "Opening balance: credit", "money",
             aliases=("Opening Credit", "Credit Opening", "Opening Balance Credit", "Beginning Credit")),
    FieldDef("opening_balance", "Opening balance (signed)", "money",
             aliases=("Opening Balance", "Beginning Balance", "Balance at Start", "Balance b/f", "Opening"),
             help="One signed column: debit positive, credit negative (or CR/DR markers)."),
    FieldDef("period_debit", "Movement: debit", "money",
             aliases=("Net Change Debit", "Debit Movement", "Period Debit", "Debits", "Debit Amount", "Debit")),
    FieldDef("period_credit", "Movement: credit", "money",
             aliases=("Net Change Credit", "Credit Movement", "Period Credit", "Credits", "Credit Amount", "Credit")),
    FieldDef("net_change", "Net change (signed)", "money",
             aliases=("Net Change", "Movement", "Net Movement", "Period Movement", "Budget Amount", "Budget"),
             help="One signed column: debit positive, credit negative. For a budget, the budgeted amount."),
    FieldDef("closing_debit", "Closing balance: debit", "money",
             aliases=("Balance Debit", "Closing Debit", "Balance at Date Debit", "Ending Debit", "Debit Balance")),
    FieldDef("closing_credit", "Closing balance: credit", "money",
             aliases=("Balance Credit", "Closing Credit", "Balance at Date Credit", "Ending Credit",
                      "Credit Balance")),
    FieldDef("closing_balance", "Closing balance (signed)", "money",
             aliases=("Balance at Date", "Closing Balance", "Ending Balance", "Balance", "Balance c/f", "Closing")),
    *DIM_FIELDS, CURRENCY,
)
TB_GROUPS = {"opening": ("opening_debit", "opening_credit", "opening_balance"),
             "movement": ("period_debit", "period_credit", "net_change"),
             "closing": ("closing_debit", "closing_credit", "closing_balance")}

GL_FIELDS = (
    FieldDef("posting_date", "Posting date", "date", required=True,
             aliases=("Posting Date", "Date", "Entry Date", "Transaction Date", "Document Date")),
    ACCOUNT_NO, ACCOUNT_NAME,
    FieldDef("document_no", "Document No.", "text", aliases=("Document No", "Doc No", "Voucher No", "Document Number")),
    FieldDef("document_type", "Document type", "text", aliases=("Document Type", "Doc Type")),
    FieldDef("external_document_no", "External document No.", "text",
             aliases=("External Document No", "External Doc No", "Reference")),
    FieldDef("description", "Description", "text", aliases=("Narration", "Details", "Particulars")),
    FieldDef("debit", "Debit", "money", aliases=("Debit Amount", "Dr", "Debit (LCY)")),
    FieldDef("credit", "Credit", "money", aliases=("Credit Amount", "Cr", "Credit (LCY)")),
    FieldDef("amount", "Amount", "money", aliases=("Amount (LCY)", "Amount LCY"),
             help="Single signed amount (positive = debit)."),
    FieldDef("dc_indicator", "Debit/credit indicator", "text", aliases=("DR/CR", "D/C", "Debit/Credit")),
    FieldDef("entry_no", "Entry No.", "text", aliases=("Entry No", "Entry Number"),
             help="Unique ledger entry number (recommended: duplicates are rejected)."),
    FieldDef("source_code", "Source code", "text", aliases=("Source Code",)),
    *DIM_FIELDS, CURRENCY,
)

CHART_FIELDS = (
    ACCOUNT_NO,
    FieldDef("name", "Account name", "text", required=True,
             aliases=("Name", "Account Name", "Description", "G/L Account Name")),
    FieldDef("account_type", "Account type", "text", aliases=("Account Type", "Type"),
             help="Posting, Heading, Total, Begin-Total or End-Total. Only posting accounts hold balances."),
    FieldDef("income_balance", "Income/Balance", "text", aliases=("Income/Balance", "Income Balance", "Statement"),
             help="Balance Sheet or Income Statement."),
    FieldDef("category", "Account category", "text", aliases=("Account Category", "Category", "Class"),
             help="Assets, Liabilities, Equity, Income, Cost of Goods Sold or Expense."),
    FieldDef("subcategory", "Account subcategory", "text", aliases=("Account Subcategory", "Subcategory",
                                                                    "Sub Category", "Group")),
    FieldDef("blocked", "Blocked", "text", aliases=("Blocked",)),
)

FA_FIELDS = (
    FieldDef("asset_no", "Asset No.", "text", required=True, aliases=("No.", "No", "Asset No", "Asset Number",
                                                                       "FA No.", "Asset Code")),
    FieldDef("description", "Description", "text", required=True, aliases=("Name", "Asset Description",
                                                                            "Asset Name")),
    FieldDef("asset_class", "Asset class", "text", aliases=("Class", "FA Class Code", "Asset Class Code",
                                                            "Category", "FA Subclass Code")),
    FieldDef("branch", "Branch", "text", aliases=("Branch Code", "Location", "Location Code")),
    FieldDef("cost_opening", "Cost at start", "money", aliases=("Opening Cost", "Cost b/f", "Cost at Start")),
    FieldDef("additions", "Additions", "money", aliases=("Additions at Cost", "Acquisitions")),
    FieldDef("disposals", "Disposals at cost", "money", aliases=("Disposals", "Disposals Cost")),
    FieldDef("cost_closing", "Cost at end", "money", aliases=("Closing Cost", "Cost c/f", "Cost at End",
                                                              "Acquisition Cost")),
    FieldDef("depreciation_opening", "Accumulated depreciation at start", "money",
             aliases=("Opening Depreciation", "Accumulated Depreciation b/f", "Depreciation b/f")),
    FieldDef("depreciation_charge", "Depreciation charge", "money",
             aliases=("Depreciation", "Charge for the Period", "Depreciation for the Period")),
    FieldDef("depreciation_disposals", "Depreciation on disposals", "money",
             aliases=("Disposals Depreciation", "Depreciation Written Back")),
    FieldDef("depreciation_closing", "Accumulated depreciation at end", "money",
             aliases=("Closing Depreciation", "Accumulated Depreciation", "Accumulated Depreciation c/f")),
    FieldDef("disposal_proceeds", "Disposal proceeds", "money", aliases=("Proceeds", "Proceeds on Disposal",
                                                                         "Sale Proceeds")),
)
FA_MONEY = ("cost_opening", "additions", "disposals", "cost_closing", "depreciation_opening", "depreciation_charge",
            "depreciation_disposals", "depreciation_closing", "disposal_proceeds")

LOAN_FIELDS = (
    FieldDef("loan_no", "Loan No.", "text", required=True, aliases=("Loan No", "Loan Number", "Loan Account",
                                                                    "Loan ID", "Account No")),
    FieldDef("member_no", "Member No.", "text", aliases=("Member No", "Member Number", "Member ID", "Client No"),
             help="Member names are not imported."),
    FieldDef("product", "Loan product", "text", aliases=("Product", "Loan Type", "Product Name", "Loan Product Type")),
    FieldDef("branch", "Branch", "text", aliases=("Branch Code",)),
    FieldDef("disbursement_date", "Disbursement date", "date", aliases=("Disbursement Date", "Date Disbursed",
                                                                        "Issue Date")),
    FieldDef("outstanding_balance", "Outstanding balance", "money", required=True,
             aliases=("Outstanding Balance", "Balance", "Principal Outstanding", "Loan Balance")),
    FieldDef("days_in_arrears", "Days in arrears", "text", aliases=("Days in Arrears", "Arrears Days", "Days Overdue",
                                                                    "Days Past Due", "DPD")),
    FieldDef("arrears_amount", "Arrears amount", "money", aliases=("Arrears", "Amount in Arrears", "Arrears Amount")),
    FieldDef("classification", "Classification", "text", aliases=("Classification", "Loan Classification",
                                                                   "Risk Class", "Status")),
    FieldDef("provision", "Provision", "money", aliases=("Provision", "Provision Amount", "Loan Loss Provision",
                                                         "Impairment")),
)

MAPPING_FIELDS = (
    ACCOUNT_NO,
    FieldDef("line_code", "Report line code", "text", required=True,
             aliases=("Line Code", "Report Line", "Report Line Code", "Mapping", "Line")),
    FieldDef("effective_from", "Effective from", "date", aliases=("Effective From", "From", "Valid From")),
    FieldDef("effective_to", "Effective to", "date", aliases=("Effective To", "To", "Valid To")),
)

ROW_CHECKS_TB = (("chart_of_accounts", "Accounts in the chart of accounts"),
                 ("duplicate_accounts", "Each account appears once"),
                 ("rollforward", "Closing balance = opening balance + movements"),
                 ("currency", "Currency matches the organisation"))


# --- context ---------------------------------------------------------------------------------------------------
def _today_anywhere() -> date:
    # Servers run on UTC; the latest time zone is UTC+14.
    return (datetime.now(UTC) + timedelta(hours=14)).date()


def _date(v, label: str, *, required: bool = True) -> date | None:
    if is_blank(v):
        if required:
            raise ValidationFailed(f"Enter the {label}")
        return None
    try:
        return parse_date(v, date_format="%Y-%m-%d")
    except ParseError as exc:
        raise ValidationFailed(f"The {label} must be a date (YYYY-MM-DD)") from exc


def _period(data: dict) -> tuple[date, date]:
    start, end = _date(data.get("period_start"), "period start"), _date(data.get("period_end"), "period end")
    if start > end:
        raise ValidationFailed("Invalid period: the start date is after the end date")
    if end > _today_anywhere():
        raise ValidationFailed("Invalid period: the end date is in the future")
    if (end - start).days > MAX_PERIOD_DAYS:
        raise ValidationFailed(f"Invalid period: longer than {MAX_PERIOD_DAYS} days")
    return start, end


def _currency(db: Session, ctx: OrgContext) -> str:
    return db.get(Organisation, ctx.organisation_id).base_currency


def _label(data: dict, default: str) -> str:
    return (clean_text(data.get("label")) or default)[:150]


def _truthy(v) -> bool:
    return str(v).strip().lower() in {"1", "true", "yes", "on"}


def resolve_tb_context(db: Session, ctx: OrgContext, data: dict) -> dict:
    start, end = _period(data)
    kind = (data.get("dataset_kind") or "actual").strip().lower()
    if kind not in ("actual", "budget"):
        raise ValidationFailed("The dataset kind must be actual or budget")
    what = "Budget" if kind == "budget" else "Trial balance"
    return {"dataset_kind": kind, "period_start": start.isoformat(), "period_end": end.isoformat(),
            "currency": _currency(db, ctx), "label": _label(data, f"{what} {start.isoformat()} to {end.isoformat()}")}


def resolve_gl_context(db: Session, ctx: OrgContext, data: dict) -> dict:
    start, end = _period(data)
    history = _truthy(data.get("includes_history"))
    opening_id = None
    if not is_blank(data.get("opening_dataset_id")):
        if history:
            raise ValidationFailed("Choose either 'the file includes earlier entries' or an opening balances dataset, "
                                   "not both")
        try:
            oid = uuid.UUID(str(data["opening_dataset_id"]))
        except ValueError as exc:
            raise ValidationFailed("Choose an opening balances dataset") from exc
        ds = db.scalars(select(FrDataset).where(FrDataset.id == oid,
                                                FrDataset.organisation_id == ctx.organisation_id)).first()
        if ds is None:
            raise ValidationFailed("Opening balances dataset not found")
        if ds.kind != "actual" or not ds.has_closing:
            raise ValidationFailed("The opening balances dataset must be actual figures with closing balances")
        if ds.period_end != start - timedelta(days=1):
            raise ValidationFailed(f"The opening balances dataset ends {ds.period_end.isoformat()}; it must end the "
                                   f"day before the period starts ({(start - timedelta(days=1)).isoformat()})")
        opening_id = str(ds.id)
    return {"period_start": start.isoformat(), "period_end": end.isoformat(), "currency": _currency(db, ctx),
            "includes_history": history, "opening_dataset_id": opening_id,
            "label": _label(data, f"G/L entries {start.isoformat()} to {end.isoformat()}")}


def resolve_fa_context(db: Session, ctx: OrgContext, data: dict) -> dict:
    start, end = _period(data)
    return {"period_start": start.isoformat(), "period_end": end.isoformat(),
            "label": _label(data, f"Fixed asset register {start.isoformat()} to {end.isoformat()}")}


def resolve_loan_context(db: Session, ctx: OrgContext, data: dict) -> dict:
    as_at = _date(data.get("as_at") or data.get("period_end"), "portfolio date")
    if as_at > _today_anywhere():
        raise ValidationFailed("The portfolio date is in the future")
    return {"as_at": as_at.isoformat(), "label": _label(data, f"Loan portfolio at {as_at.isoformat()}")}


def resolve_none(db: Session, ctx: OrgContext, data: dict) -> dict:
    return {}


# --- shared checks ------------------------------------------------------------------------------------------------
def _dup_file_check(db, ctx, batch: ImportBatch, f: UploadedFile) -> dict:
    prev = db.execute(
        select(ImportBatch.id, ImportBatch.accepted_at).join(UploadedFile, UploadedFile.id == ImportBatch.uploaded_file_id)
        .where(ImportBatch.organisation_id == ctx.organisation_id, ImportBatch.target_schema == batch.target_schema,
               ImportBatch.status == "accepted", UploadedFile.sha256 == f.sha256, ImportBatch.id != batch.id)).first()
    if prev:
        return check("duplicate_file", "File not previously imported", "error",
                     f"This exact file was already accepted on {prev.accepted_at:%d %b %Y} (import {prev.id})")
    return check("duplicate_file", "File not previously imported", "passed", "No earlier import of this file")


def _signed(pr: ParsedRow, cfg: dict, fname: str, credit_column: bool = False) -> tuple[bool, Decimal | None]:
    """(mapped, value). Debit-positive. CR/DR markers decide the side when present."""
    col = (cfg.get("columns") or {}).get(fname)
    if not col:
        return False, None
    raw = pr.raw.get(col)
    if is_blank(raw):
        return True, None
    try:
        amt, ind = parse_amount(raw, decimal_separator=cfg.get("decimal_separator", "."))
    except ParseError:
        return True, None  # already reported by the generic engine
    if amt is None:
        return True, None
    if ind == "CR":
        amt = abs(amt) if credit_column else -abs(amt)
    elif ind == "DR":
        amt = -abs(amt) if credit_column else abs(amt)
    return True, amt


def _chart(db, ctx) -> dict[str, FrAccount]:
    return {a.account_no: a for a in db.scalars(select(FrAccount).where(FrAccount.organisation_id == ctx.organisation_id))}


def _dims(pr: ParsedRow) -> tuple:
    return tuple((pr.normalised.get(d) or "")[:50] for d in DIMS)


def _currency_row(pr: ParsedRow, currency: str) -> None:
    cur = (pr.normalised.get("currency") or "").upper().strip()
    if cur in {"KSH", "KSHS"}:
        cur = "KES"
    if cur and cur != currency:
        pr.add("error", "currency", f"Currency {cur} does not match the organisation currency {currency}", "currency")


def _active(rows):
    return [r for r in rows if r.status != "skipped"]


def _overlap_check(db, ctx, kind: str, start: str, end: str) -> dict:
    prev = db.scalars(select(FrDataset).where(FrDataset.organisation_id == ctx.organisation_id, FrDataset.kind == kind,
                                              FrDataset.period_start == date.fromisoformat(start),
                                              FrDataset.period_end == date.fromisoformat(end))).first()
    if prev:
        return check("same_period", "No other dataset for this period", "warning",
                     f"'{prev.label}' covers the same period. Both are kept; each run states which dataset it used.")
    return check("same_period", "No other dataset for this period", "passed", "No other dataset for this period")


# --- trial balance ----------------------------------------------------------------------------------------------------
def validate_tb_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                      rows: list[ParsedRow]) -> dict:
    c, cfg = batch.context, batch.mapping or {}
    mapped = {g: [x for x in fs if x in (cfg.get("columns") or {})] for g, fs in TB_GROUPS.items()}
    checks = [_dup_file_check(db, ctx, batch, f)]
    for g, fs in mapped.items():
        signed = f"{g}_balance" if g != "movement" else "net_change"
        dc = [x for x in fs if x != signed]
        if signed in fs and dc:
            checks.append(check("columns", "Amount columns consistent", "error",
                                f"Map either the debit and credit columns or the signed column for the {g} "
                                "figures, not both"))
        elif len(dc) == 1:
            checks.append(check("columns", "Amount columns consistent", "error",
                                f"Both the debit and the credit column must be mapped for the {g} figures"))
    present = {g for g, fs in mapped.items() if fs}
    if not present:
        checks.append(check("columns", "Amount columns mapped", "error",
                            "Map at least one group of amount columns: opening balances, movements or closing "
                            "balances"))
    if c.get("dataset_kind") == "budget" and "movement" not in present:
        checks.append(check("columns", "Amount columns mapped", "error",
                            "A budget needs the budgeted amounts: map the net change (signed) column or the debit and "
                            "credit movement columns"))
    chart = _chart(db, ctx)
    seen: dict[tuple, int] = {}
    totals = defaultdict(lambda: ZERO)
    mapped_flat = {x for fs in mapped.values() for x in fs}

    def grp(vals: dict, d: str, cr: str, s: str) -> Decimal | None:
        if d in mapped_flat or cr in mapped_flat:
            return (vals[d] or ZERO) - (vals[cr] or ZERO)
        if s in mapped_flat:
            return vals[s] or ZERO
        return None

    for pr in _active(rows):
        no = (pr.normalised.get("account_no") or "").strip()
        pr.normalised["account_no"] = no[:40]
        acct = chart.get(no)
        if acct is not None and acct.account_type != "posting":
            pr.skip_reason = (f"Account {no} is a {acct.account_type} account in the chart of accounts: excluded so "
                              "totals and headings are not counted twice")
            continue
        if chart and acct is None and pr.status != "rejected":
            pr.add("warning", "chart_of_accounts", f"Account {no} is not in the chart of accounts", "account_no")
        if pr.status == "rejected":
            continue
        vals = {}
        for fname in (*TB_GROUPS["opening"], *TB_GROUPS["movement"], *TB_GROUPS["closing"]):
            vals[fname] = _signed(pr, cfg, fname, credit_column=fname.endswith("_credit"))[1]
        opening = grp(vals, "opening_debit", "opening_credit", "opening_balance")
        closing = grp(vals, "closing_debit", "closing_credit", "closing_balance")
        if "period_debit" in mapped_flat:
            d_raw, c_raw = vals["period_debit"] or ZERO, vals["period_credit"] or ZERO
            # A negative figure in a movement column belongs on the other side.
            debit = max(d_raw, ZERO) + max(-c_raw, ZERO)
            credit = max(c_raw, ZERO) + max(-d_raw, ZERO)
            net = debit - credit
        elif "net_change" in mapped_flat:
            net = vals["net_change"] or ZERO
            debit, credit = (net, ZERO) if net >= 0 else (ZERO, -net)
        else:
            net = debit = credit = None
        if net is None and opening is not None and closing is not None:
            net = closing - opening
            debit, credit = (net, ZERO) if net >= 0 else (ZERO, -net)
        if opening is None and net is not None and closing is not None:
            opening = closing - net
        if closing is None and net is not None and opening is not None:
            closing = opening + net
        if opening is not None and closing is not None and net is not None and opening + net != closing:
            pr.add("error", "rollforward", f"Closing balance {closing} does not equal opening balance {opening} plus "
                                           f"movements {net}")
        _currency_row(pr, c["currency"])
        key = (no, _dims(pr))
        if key in seen:
            pr.add("error", "duplicate_accounts", f"Account {no} appears again (first on row {seen[key]}) with the same "
                                                  "dimensions: it would be counted twice")
        else:
            seen[key] = pr.row_number
        pr.normalised.update({"opening": None if opening is None else str(opening),
                              "debit": None if debit is None else str(debit),
                              "credit": None if credit is None else str(credit),
                              "closing": None if closing is None else str(closing)})
        if pr.status != "rejected":
            for k, v in (("opening", opening), ("closing", closing)):
                if v is not None:
                    totals[f"{k}_debit"] += v if v > 0 else ZERO
                    totals[f"{k}_credit"] += -v if v < 0 else ZERO
            if debit is not None:
                totals["debit"] += debit
                totals["credit"] += credit
    has = {"opening": False, "movement": False, "closing": False}
    has["movement"] = "movement" in present or {"opening", "closing"} <= present
    has["opening"] = "opening" in present or {"movement", "closing"} <= present
    has["closing"] = "closing" in present or {"opening", "movement"} <= present
    if c.get("dataset_kind") == "actual":
        for g, (d, cr) in (("opening", ("opening_debit", "opening_credit")), ("movement", ("debit", "credit")),
                           ("closing", ("closing_debit", "closing_credit"))):
            if not has[g]:
                continue
            diff = totals[d] - totals[cr]
            title = f"Trial balance balances ({g})"
            checks.append(check(f"balanced_{g}", title, "warning" if diff else "passed",
                                f"Debits less credits = {diff:,}. The import can be accepted; reporting runs will show "
                                "this difference as an exception." if diff else "Debits equal credits"))
        if not has["opening"]:
            checks.append(check("groups", "Opening balances available", "warning",
                                "No opening balances (and they cannot be derived): the statement of cash flows and "
                                "changes in equity cannot be prepared from this dataset"))
        checks.append(_overlap_check(db, ctx, "actual", c["period_start"], c["period_end"]))
    else:
        checks.append(_overlap_check(db, ctx, "budget", c["period_start"], c["period_end"]))
    if not chart:
        checks.append(check("chart_of_accounts_loaded", "Chart of accounts imported", "warning",
                            "No chart of accounts has been imported: total and heading rows cannot be recognised "
                            "automatically, and account names come from this file"))
    dims_present = [d for d in DIMS if d in (cfg.get("columns") or {})]
    accounts = {r.normalised.get("account_no") for r in rows if r.status in ("valid", "warning")}
    return {"row_checks": ROW_CHECKS_TB, "checks": checks, "summary": {
        "dataset_kind": c.get("dataset_kind"), "account_count": len(accounts), "has_opening": has["opening"],
        "has_movements": has["movement"], "has_closing": has["closing"], "dimensions": dims_present,
        "totals": {k: str(v) for k, v in totals.items()}}}


def commit_tb(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    c, s = batch.context, batch.summary
    ds = FrDataset(organisation_id=ctx.organisation_id, kind=c["dataset_kind"], source="trial_balance",
                   label=c["label"], period_start=date.fromisoformat(c["period_start"]),
                   period_end=date.fromisoformat(c["period_end"]), currency=c["currency"], import_batch_id=batch.id,
                   source_file_id=f.id, has_opening=s["has_opening"], has_movements=s["has_movements"],
                   has_closing=s["has_closing"], dimensions=s.get("dimensions") or [], totals=s.get("totals") or {},
                   account_count=s.get("account_count") or 0, created_by=ctx.actor.user_id)
    db.add(ds)
    db.flush()
    db.add_all([FrBalance(
        organisation_id=ctx.organisation_id, dataset_id=ds.id, account_no=r.normalised["account_no"],
        account_name=(r.normalised.get("account_name") or None) and r.normalised["account_name"][:255],
        opening=_d(r.normalised.get("opening")) if ds.has_opening else None,
        debit=_d(r.normalised.get("debit")) or ZERO, credit=_d(r.normalised.get("credit")) or ZERO,
        closing=_d(r.normalised.get("closing")) if ds.has_closing else None,
        **{d: (r.normalised.get(d) or None) and r.normalised[d][:50] for d in DIMS},
        import_row_id=r.id, source_row_number=r.row_number) for r in rows])
    db.flush()
    return {"dataset_id": str(ds.id), "accounts": len(rows)}


def _d(v) -> Decimal | None:
    return None if v in (None, "") else Decimal(v)


# --- G/L entries ---------------------------------------------------------------------------------------------------------
def normalise_gl_row(pr: ParsedRow, ctx: dict) -> None:
    pr.normalised["account_no"] = (pr.normalised.get("account_no") or "").strip()[:40]
    d = pr.normalised.get("posting_date")
    if d:
        if d > ctx["period_end"]:
            pr.add("error", "period", f"Posting date {d} is after the period end {ctx['period_end']}", "posting_date")
        elif d < ctx["period_start"] and not ctx.get("includes_history"):
            pr.add("error", "period", f"Posting date {d} is before the period start {ctx['period_start']}. If the file "
                                      "deliberately includes earlier entries (to give opening balances), say so when "
                                      "uploading", "posting_date")
    _currency_row(pr, ctx["currency"])


def validate_gl_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                      rows: list[ParsedRow]) -> dict:
    c = batch.context
    checks = [_dup_file_check(db, ctx, batch, f)]
    chart = _chart(db, ctx)
    seen: dict[str, int] = {}
    tot = defaultdict(lambda: ZERO)
    count = 0
    for pr in _active(rows):
        no = pr.normalised.get("account_no") or ""
        acct = chart.get(no)
        if acct is not None and acct.account_type != "posting":
            pr.add("error", "chart_of_accounts", f"Account {no} is a {acct.account_type} account: entries can only be "
                                                 "posted to posting accounts", "account_no")
        elif chart and acct is None:
            pr.add("warning", "chart_of_accounts", f"Account {no} is not in the chart of accounts", "account_no")
        en = pr.normalised.get("entry_no")
        if en:
            if en in seen:
                pr.add("error", "duplicate_entries", f"Entry No. {en} appears again (first on row {seen[en]})",
                       "entry_no")
            else:
                seen[en] = pr.row_number
        if pr.status != "rejected" and "debit" in pr.normalised:
            count += 1
            key = "period" if pr.normalised["posting_date"] >= c["period_start"] else "history"
            tot[f"{key}_debit"] += Decimal(pr.normalised["debit"])
            tot[f"{key}_credit"] += Decimal(pr.normalised["credit"])
    diff = tot["period_debit"] - tot["period_credit"]
    checks.append(check("balanced_movement", "Entries balance (debits = credits) for the period",
                        "warning" if diff else "passed",
                        f"Debits less credits = {diff:,}. The export may be filtered to some accounts only; reporting "
                        "runs will show the difference." if diff else "Debits equal credits"))
    if not seen:
        checks.append(check("entry_numbers", "Entry numbers present", "warning",
                            "No entry numbers mapped: duplicated lines cannot be told apart from genuine repeats"))
    if not c.get("includes_history") and not c.get("opening_dataset_id"):
        checks.append(check("groups", "Opening balances available", "warning",
                            "No opening balances: the dataset will have movements only, so the statement of "
                            "financial position, cash flows and changes in equity cannot be prepared from it"))
    checks.append(_overlap_check(db, ctx, "actual", c["period_start"], c["period_end"]))
    cfg = batch.mapping or {}
    return {"row_checks": (("chart_of_accounts", "Accounts in the chart of accounts"),
                           ("duplicate_entries", "Entry numbers unique"), ("period", "Entries within the period"),
                           ("currency", "Currency matches the organisation")),
            "checks": checks, "summary": {
                "entry_count": count, "dimensions": [d for d in DIMS if d in (cfg.get("columns") or {})],
                "has_opening": bool(c.get("includes_history") or c.get("opening_dataset_id")),
                "totals": {k: str(v) for k, v in tot.items()}}}


def commit_gl(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    c, s = batch.context, batch.summary
    start = date.fromisoformat(c["period_start"])
    has_opening = bool(s.get("has_opening"))
    ds = FrDataset(organisation_id=ctx.organisation_id, kind="actual", source="gl_entries", label=c["label"],
                   period_start=start, period_end=date.fromisoformat(c["period_end"]), currency=c["currency"],
                   import_batch_id=batch.id, source_file_id=f.id, has_opening=has_opening, has_movements=True,
                   has_closing=has_opening, dimensions=s.get("dimensions") or [], totals=s.get("totals") or {},
                   includes_history=bool(c.get("includes_history")),
                   opening_dataset_id=uuid.UUID(c["opening_dataset_id"]) if c.get("opening_dataset_id") else None,
                   entry_count=len(rows), created_by=ctx.actor.user_id)
    db.add(ds)
    db.flush()
    groups: dict[tuple, dict] = {}

    def group(no: str, dims: tuple, name: str | None) -> dict:
        g = groups.get((no, dims))
        if g is None:
            g = groups[(no, dims)] = {"opening": ZERO, "debit": ZERO, "credit": ZERO, "name": None, "count": 0}
        g["name"] = g["name"] or name
        return g

    entries = []
    for r in rows:
        n = r.normalised
        pd = date.fromisoformat(n["posting_date"])
        in_period = pd >= start
        dims = tuple((n.get(d) or "")[:50] for d in DIMS)
        debit, credit = Decimal(n["debit"]), Decimal(n["credit"])
        g = group(n["account_no"], dims, n.get("account_name"))
        if in_period:
            g["debit"] += debit
            g["credit"] += credit
            g["count"] += 1
        else:
            g["opening"] += debit - credit
        entries.append(FrGlEntry(
            organisation_id=ctx.organisation_id, dataset_id=ds.id, posting_date=pd, in_period=in_period,
            entry_no=(n.get("entry_no") or None) and n["entry_no"][:40],
            document_no=(n.get("document_no") or None) and n["document_no"][:100],
            document_type=(n.get("document_type") or None) and n["document_type"][:50],
            external_document_no=(n.get("external_document_no") or None) and n["external_document_no"][:100],
            account_no=n["account_no"], description=n.get("description"), debit=debit, credit=credit,
            source_code=(n.get("source_code") or None) and n["source_code"][:30],
            **{d: v or None for d, v in zip(DIMS, dims, strict=True)}, import_row_id=r.id,
            source_row_number=r.row_number))
    if ds.opening_dataset_id:
        for b in db.scalars(select(FrBalance).where(FrBalance.dataset_id == ds.opening_dataset_id)):
            dims = tuple(getattr(b, d) or "" for d in DIMS)
            group(b.account_no, dims, b.account_name)["opening"] += b.closing or ZERO
    db.add_all(entries)
    names = {a.account_no: a.name for a in _chart(db, ctx).values()}
    tot = defaultdict(lambda: ZERO)
    balances = []
    for (no, dims), g in groups.items():
        closing = g["opening"] + g["debit"] - g["credit"] if has_opening else None
        balances.append(FrBalance(organisation_id=ctx.organisation_id, dataset_id=ds.id, account_no=no,
                                  account_name=(g["name"] or names.get(no) or None),
                                  opening=g["opening"] if has_opening else None, debit=g["debit"], credit=g["credit"],
                                  closing=closing, entry_count=g["count"],
                                  **{d: v or None for d, v in zip(DIMS, dims, strict=True)}))
        tot["debit"] += g["debit"]
        tot["credit"] += g["credit"]
        if has_opening:
            for k, v in (("opening", g["opening"]), ("closing", closing)):
                tot[f"{k}_debit"] += v if v > 0 else ZERO
                tot[f"{k}_credit"] += -v if v < 0 else ZERO
    db.add_all(balances)
    ds.totals = {k: str(v) for k, v in tot.items()}
    ds.account_count = len({no for no, _ in groups})
    db.flush()
    return {"dataset_id": str(ds.id), "entries": len(entries), "accounts": ds.account_count}


# --- chart of accounts -----------------------------------------------------------------------------------------------
_TYPES = {"posting": "posting", "heading": "heading", "total": "total", "begin-total": "begin_total",
          "begin total": "begin_total", "end-total": "end_total", "end total": "end_total"}
_CATEGORY_NATURE = {"assets": "asset", "asset": "asset", "liabilities": "liability", "liability": "liability",
                    "equity": "equity", "income": "income", "revenue": "income", "cost of goods sold": "expense", "cost of goods": "expense",
                    "expense": "expense", "expenses": "expense"}


def validate_chart_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                         rows: list[ParsedRow]) -> dict:
    seen: dict[str, int] = {}
    counts = defaultdict(int)
    for pr in _active(rows):
        no = (pr.normalised.get("account_no") or "").strip()[:40]
        pr.normalised["account_no"] = no
        if no in seen:
            pr.add("error", "duplicate_accounts", f"Account {no} appears again (first on row {seen[no]})", "account_no")
        else:
            seen[no] = pr.row_number
        raw_type = (pr.normalised.get("account_type") or "").strip().lower()
        t = _TYPES.get(raw_type)
        if raw_type and t is None:
            pr.add("warning", "account_type", f"Unrecognised account type '{pr.normalised['account_type']}': treated as "
                                              "a posting account", "account_type")
        pr.normalised["account_type_code"] = t or "posting"
        ib = (pr.normalised.get("income_balance") or "").strip().lower().replace("_", " ")
        ib_code = ("balance_sheet" if ib in ("balance sheet", "balance", "bs") else
                   "income_statement" if ib in ("income statement", "income", "p&l", "profit and loss", "is") else None)
        if ib and ib_code is None:
            pr.add("warning", "income_balance", f"Unrecognised Income/Balance value '{pr.normalised['income_balance']}'",
                   "income_balance")
        pr.normalised["income_balance_code"] = ib_code
        cat = (pr.normalised.get("category") or "").strip().lower()
        nature = _CATEGORY_NATURE.get(cat)
        pr.normalised["nature"] = nature
        pr.normalised["blocked_flag"] = str(pr.normalised.get("blocked") or "").strip().lower() in (
            "yes", "true", "1", "y", "x")
        counts[pr.normalised["account_type_code"]] += 1
    existing = len(_chart(db, ctx))
    checks = [_dup_file_check(db, ctx, batch, f),
              check("replaces", "Updates the chart of accounts", "passed" if not existing else "warning",
                    "No chart of accounts yet" if not existing else
                    f"Accepting updates the existing chart of {existing} accounts: names and classifications are "
                    "replaced; accounts not in this file are kept")]
    return {"row_checks": (("duplicate_accounts", "Each account appears once"),
                           ("account_type", "Account types recognised"),
                           ("income_balance", "Income/Balance values recognised")),
            "checks": checks, "summary": {"account_count": len(seen), "by_type": dict(counts)}}


def commit_chart(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    existing = _chart(db, ctx)
    created = updated = 0
    for r in rows:
        n = r.normalised
        vals = {"name": (n.get("name") or "")[:255], "account_type": n["account_type_code"], "nature": n.get("nature"),
                "income_balance": n.get("income_balance_code"),
                "category": (n.get("category") or None) and n["category"][:100],
                "subcategory": (n.get("subcategory") or None) and n["subcategory"][:150],
                "blocked": bool(n.get("blocked_flag")), "source_batch_id": batch.id, "source_row_number": r.row_number}
        a = existing.get(n["account_no"])
        if a is None:
            db.add(FrAccount(organisation_id=ctx.organisation_id, account_no=n["account_no"], **vals))
            created += 1
        else:
            for k, v in vals.items():
                setattr(a, k, v)
            updated += 1
    db.flush()
    return {"created": created, "updated": updated}


# --- fixed asset register --------------------------------------------------------------------------------------------
def validate_fa_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                      rows: list[ParsedRow]) -> dict:
    cfg = batch.mapping or {}
    cols = cfg.get("columns") or {}
    checks = [_dup_file_check(db, ctx, batch, f)]
    needed = [("cost_opening", "cost_closing"), ("depreciation_opening", "depreciation_closing")]
    for a, b in needed:
        if a not in cols and b not in cols:
            checks.append(check("columns", "Register columns mapped", "error",
                                f"Map the {a.replace('_', ' ')} or the {b.replace('_', ' ')} column"))
    seen: dict[str, int] = {}
    tot = defaultdict(lambda: ZERO)
    for pr in _active(rows):
        no = (pr.normalised.get("asset_no") or "").strip()[:50]
        pr.normalised["asset_no"] = no
        if no in seen:
            pr.add("error", "duplicate_assets", f"Asset {no} appears again (first on row {seen[no]})", "asset_no")
        else:
            seen[no] = pr.row_number
        v = {}
        for k in FA_MONEY:
            mapped, val = _signed(pr, cfg, k)
            if val is not None and val < 0:
                pr.add("warning", "signs", f"{k.replace('_', ' ').capitalize()} {val} is negative: read as {-val}", k)
                val = -val
            v[k] = (val or ZERO) if mapped else None
        for o, add, dis, cl, label in (("cost_opening", "additions", "disposals", "cost_closing", "Cost"),
                                       ("depreciation_opening", "depreciation_charge", "depreciation_disposals",
                                        "depreciation_closing", "Accumulated depreciation")):
            a_, d_ = v[add] or ZERO, v[dis] or ZERO
            if v[cl] is None and v[o] is not None:
                v[cl] = v[o] + a_ - d_
            elif v[o] is None and v[cl] is not None:
                v[o] = v[cl] - a_ + d_
            elif v[o] is not None and v[cl] is not None and v[o] + a_ - d_ != v[cl]:
                pr.add("error", "rollforward", f"{label} at end {v[cl]} does not equal the start {v[o]} plus additions "
                                               f"{a_} less disposals {d_}")
            v[add], v[dis] = a_, d_
        v["disposal_proceeds"] = v["disposal_proceeds"] or ZERO
        for k in FA_MONEY:
            pr.normalised[k] = str(v[k] if v[k] is not None else ZERO)
            if pr.status != "rejected":
                tot[k] += v[k] or ZERO
    return {"row_checks": (("duplicate_assets", "Each asset appears once"),
                           ("rollforward", "Cost and depreciation roll forward"), ("signs", "Amounts positive")),
            "checks": checks, "summary": {"asset_count": len(seen), "totals": {k: str(x) for k, x in tot.items()}}}


def commit_fa(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    c, s = batch.context, batch.summary
    reg = FrAssetRegister(organisation_id=ctx.organisation_id, period_start=date.fromisoformat(c["period_start"]),
                          period_end=date.fromisoformat(c["period_end"]), label=c["label"], import_batch_id=batch.id,
                          source_file_id=f.id, asset_count=len(rows), totals=s.get("totals") or {},
                          created_by=ctx.actor.user_id)
    db.add(reg)
    db.flush()
    db.add_all([FrFixedAsset(organisation_id=ctx.organisation_id, register_id=reg.id, asset_no=r.normalised["asset_no"],
                             description=(r.normalised.get("description") or "")[:255],
                             asset_class=(r.normalised.get("asset_class") or None) and r.normalised["asset_class"][:100],
                             branch=(r.normalised.get("branch") or None) and r.normalised["branch"][:50],
                             **{k: Decimal(r.normalised[k]) for k in FA_MONEY}, import_row_id=r.id,
                             source_row_number=r.row_number) for r in rows])
    db.flush()
    return {"register_id": str(reg.id), "assets": len(rows)}


# --- loan portfolio ----------------------------------------------------------------------------------------------------
_CLASS_ALIASES = {"normal": "Performing", "performing": "Performing", "current": "Performing", "standard": "Performing",
                  "watch": "Watch", "substandard": "Substandard", "sub-standard": "Substandard",
                  "sub standard": "Substandard", "doubtful": "Doubtful", "loss": "Loss"}


def validate_loan_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                        rows: list[ParsedRow]) -> dict:
    checks = [_dup_file_check(db, ctx, batch, f)]
    seen: dict[str, int] = {}
    gross = ZERO
    for pr in _active(rows):
        no = (pr.normalised.get("loan_no") or "").strip()[:50]
        pr.normalised["loan_no"] = no
        if no in seen:
            pr.add("error", "duplicate_loans", f"Loan {no} appears again (first on row {seen[no]})", "loan_no")
        else:
            seen[no] = pr.row_number
        bal = pr.normalised.get("outstanding_balance")
        if bal is not None and Decimal(bal) < 0:
            pr.add("warning", "balances", f"Negative outstanding balance {bal} (an overpaid loan?)",
                   "outstanding_balance")
        days = pr.normalised.get("days_in_arrears")
        if days not in (None, ""):
            try:
                n = int(Decimal(str(days).replace(",", "")))
                if n < 0:
                    raise ValueError
                pr.normalised["days_in_arrears"] = n
            except (ValueError, ArithmeticError):
                pr.add("error", "days_in_arrears", f"Days in arrears '{days}' is not a whole number of days",
                       "days_in_arrears")
        else:
            pr.normalised["days_in_arrears"] = None
        cls = (pr.normalised.get("classification") or "").strip()
        if cls:
            known = _CLASS_ALIASES.get(cls.lower())
            if known is None:
                pr.add("warning", "classification", f"Unrecognised classification '{cls}': the template's arrears "
                                                    "bands will be used", "classification")
            pr.normalised["classification"] = known
        if pr.status != "rejected" and bal is not None:
            gross += Decimal(bal)
    member_mapped = "member_no" in ((batch.mapping or {}).get("columns") or {})
    return {"row_checks": (("duplicate_loans", "Each loan appears once"), ("balances", "Balances not negative"),
                           ("days_in_arrears", "Days in arrears valid"), ("classification", "Classifications recognised")),
            "checks": checks, "summary": {"loan_count": len(seen), "gross": str(gross),
                                          "member_numbers": member_mapped}}


def commit_loans(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    c, s = batch.context, batch.summary
    p = FrLoanPortfolio(organisation_id=ctx.organisation_id, as_at=date.fromisoformat(c["as_at"]), label=c["label"],
                        import_batch_id=batch.id, source_file_id=f.id, loan_count=len(rows),
                        totals={"gross": s.get("gross")}, created_by=ctx.actor.user_id)
    db.add(p)
    db.flush()

    def cut(n, k, size):
        return (n.get(k) or None) and str(n[k])[:size]

    db.add_all([FrLoan(organisation_id=ctx.organisation_id, portfolio_id=p.id, loan_no=r.normalised["loan_no"],
                       member_no=cut(r.normalised, "member_no", 50), product=cut(r.normalised, "product", 100),
                       branch=cut(r.normalised, "branch", 50),
                       disbursement_date=(date.fromisoformat(r.normalised["disbursement_date"])
                                          if r.normalised.get("disbursement_date") else None),
                       balance=Decimal(r.normalised["outstanding_balance"]),
                       days_in_arrears=r.normalised.get("days_in_arrears"),
                       arrears_amount=_d(r.normalised.get("arrears_amount")),
                       classification=r.normalised.get("classification"), provision=_d(r.normalised.get("provision")),
                       import_row_id=r.id, source_row_number=r.row_number) for r in rows])
    db.flush()
    return {"portfolio_id": str(p.id), "loans": len(rows)}


# --- account mappings --------------------------------------------------------------------------------------------------
def validate_mapping_batch(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, table: RawTable,
                           rows: list[ParsedRow]) -> dict:
    from app.agents.financial_reporting.domain.template import line_index
    from app.agents.financial_reporting.services.templates import current_template

    template, version = current_template(db, ctx.organisation_id)
    lines = line_index(template)
    seen: dict[tuple, int] = {}
    for pr in _active(rows):
        no = (pr.normalised.get("account_no") or "").strip()[:40]
        pr.normalised["account_no"] = no
        code = (pr.normalised.get("line_code") or "").strip().upper()
        pr.normalised["line_code"] = code
        ln = lines.get(code)
        if code and (ln is None or ln["kind"] != "line"):
            pr.add("error", "line_code", f"'{code}' is not a line accounts can be mapped to in template {version}",
                   "line_code")
        ef, et = pr.normalised.get("effective_from"), pr.normalised.get("effective_to")
        if ef and et and ef > et:
            pr.add("error", "effective_dates", "Effective from is after effective to", "effective_to")
        key = (no, ef)
        if key in seen:
            pr.add("error", "duplicate_mappings", f"Account {no} has another mapping from the same date on row "
                                                  f"{seen[key]}", "account_no")
        else:
            seen[key] = pr.row_number
    by_acct = defaultdict(list)
    for pr in _active(rows):
        if pr.status != "rejected":
            by_acct[pr.normalised["account_no"]].append(pr)
    for prs in by_acct.values():
        spans = sorted(((p.normalised.get("effective_from") or "0001-01-01", p.normalised.get("effective_to")
                         or "9999-12-31", p) for p in prs), key=lambda x: x[0])
        for (_, e1, _), (s2, _, p2) in pairwise(spans):
            if s2 <= e1:
                p2.add("error", "effective_dates", "This mapping's dates overlap another mapping of the same account")
    return {"row_checks": (("line_code", "Report lines exist in the current template"),
                           ("effective_dates", "Effective dates valid"),
                           ("duplicate_mappings", "No duplicate mappings")),
            "checks": [check("template", "Template", "passed", f"Checked against template {version}"),
                       check("replaces", "Replaces mappings", "warning",
                             "Accepting replaces the mappings of the accounts in this file (they become confirmed); "
                             "other accounts' mappings are kept")],
            "summary": {"mapping_count": len(seen), "template_version": version}}


def commit_mappings(db: Session, ctx: OrgContext, batch: ImportBatch, f: UploadedFile, rows: list[ImportRow]) -> dict:
    accounts = {r.normalised["account_no"] for r in rows}
    existing = list(db.scalars(select(FrAccountMapping).where(FrAccountMapping.organisation_id == ctx.organisation_id,
                                                               FrAccountMapping.account_no.in_(accounts))))
    for m in existing:
        db.delete(m)
    db.flush()
    for r in rows:
        n = r.normalised
        db.add(FrAccountMapping(organisation_id=ctx.organisation_id, account_no=n["account_no"],
                                line_code=n["line_code"],
                                effective_from=date.fromisoformat(n["effective_from"]) if n.get("effective_from") else None,
                                effective_to=date.fromisoformat(n["effective_to"]) if n.get("effective_to") else None,
                                status="confirmed", reason=f"Imported (import {batch.id})", updated_by=ctx.actor.user_id))
    db.flush()
    if existing:
        # Kept in the audit trail so a replaced mapping can be reconstructed.
        batch.summary = {**(batch.summary or {}), "replaced": [
            {"account_no": m.account_no, "line_code": m.line_code, "status": m.status,
             "effective_from": m.effective_from.isoformat() if m.effective_from else None,
             "effective_to": m.effective_to.isoformat() if m.effective_to else None} for m in existing]}
    return {"mappings": len(rows), "replaced": len(existing)}


# --- registration --------------------------------------------------------------------------------------------------------
def register() -> None:
    register_schema(TargetSchema(
        code=CHART, agent_code=AGENT, name="Chart of accounts",
        description="The accounts of the general ledger with their type and classification.",
        fields=CHART_FIELDS, has_amounts=False,
        template_columns=("No.", "Name", "Account Type", "Income/Balance", "Account Category", "Account Subcategory",
                          "Blocked"),
        template_notes=("Account Type: Posting, Heading, Total, Begin-Total or End-Total.",
                        "Income/Balance: Balance Sheet or Income Statement.",
                        "Account Category: Assets, Liabilities, Equity, Income, Cost of Goods Sold or Expense."),
        resolve_context=resolve_none, validate_batch=validate_chart_batch, commit=commit_chart))
    register_schema(TargetSchema(
        code=TRIAL_BALANCE, agent_code=AGENT, name="Trial balance or budget",
        description="Balances per account for a period: opening balances, movements and closing balances (any two "
                    "are enough). Also used for comparative periods, opening balances and budgets.",
        fields=TB_FIELDS, has_amounts=False,
        default_skip_patterns=(r"^\s*(grand\s+)?totals?\s*$", r"^\s*total\s+(debits?|credits?)\b"),
        template_columns=("No.", "Name", "Opening Balance", "Net Change Debit", "Net Change Credit", "Balance at Date",
                          "Branch Code"),
        template_notes=("Signed balances: debit positive, credit negative (or use separate debit and credit columns).",
                        "Give at least two of: opening balance, movements (net change), closing balance.",
                        "Include posting accounts only, or import the chart of accounts first so totals are excluded.",
                        "A budget needs the budgeted amount per account in the Net Change column."),
        resolve_context=resolve_tb_context, validate_batch=validate_tb_batch, commit=commit_tb))
    register_schema(TargetSchema(
        code=GL_ENTRIES, agent_code=AGENT, name="G/L entries",
        description="General ledger entries for a period (optionally with earlier entries for opening balances).",
        fields=GL_FIELDS, has_amounts=True,
        template_columns=("Entry No.", "Posting Date", "Document No.", "G/L Account No.", "Description", "Debit Amount",
                          "Credit Amount", "Global Dimension 1 Code"),
        template_notes=("Debit = debit to the account; Credit = credit to the account.",
                        "Or one Amount column: positive = debit, negative = credit.",
                        "Dates as DD/MM/YYYY or YYYY-MM-DD."),
        extra={"signed_positive_means": "debit"},
        resolve_context=resolve_gl_context, normalise_row=normalise_gl_row, validate_batch=validate_gl_batch,
        commit=commit_gl))
    register_schema(TargetSchema(
        code=FIXED_ASSETS, agent_code=AGENT, name="Fixed asset register",
        description="Cost and accumulated depreciation movements per asset for a period.",
        fields=FA_FIELDS, has_amounts=False,
        default_skip_patterns=(r"^\s*(grand\s+)?totals?\s*$",),
        template_columns=("Asset No.", "Description", "Asset Class", "Cost at Start", "Additions", "Disposals",
                          "Cost at End", "Accumulated Depreciation b/f", "Depreciation", "Depreciation Written Back",
                          "Accumulated Depreciation", "Proceeds"),
        template_notes=("All amounts positive. Accumulated depreciation as a positive amount.",
                        "Give the start or end figures (or both: they must roll forward)."),
        resolve_context=resolve_fa_context, validate_batch=validate_fa_batch, commit=commit_fa))
    register_schema(TargetSchema(
        code=LOAN_PORTFOLIO, agent_code=AGENT, name="Loan portfolio",
        description="Outstanding loans at a date, with arrears, classification and provision where available.",
        fields=LOAN_FIELDS, has_amounts=False,
        default_skip_patterns=(r"^\s*(grand\s+)?totals?\s*$",),
        template_columns=("Loan No.", "Member No.", "Product", "Branch", "Disbursement Date", "Outstanding Balance",
                          "Days in Arrears", "Classification", "Provision"),
        template_notes=("Do not include member names: they are not needed and are not imported.",
                        "Classification (optional): Performing, Watch, Substandard, Doubtful or Loss."),
        resolve_context=resolve_loan_context, validate_batch=validate_loan_batch, commit=commit_loans))
    register_schema(TargetSchema(
        code=ACCOUNT_MAPPING, agent_code=AGENT, name="Account mappings",
        description="Account to report line mappings (for example exported from another organisation or edited in "
                    "Excel).",
        fields=MAPPING_FIELDS, has_amounts=False,
        template_columns=("Account No.", "Line Code", "Effective From", "Effective To"),
        template_notes=("Line Code: a code from the reporting template, for example CASH or INTEREST_INCOME.",
                        "Effective dates are optional; leave both blank for a mapping that always applies."),
        resolve_context=resolve_none, validate_batch=validate_mapping_batch, commit=commit_mappings))
