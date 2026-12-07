"""Validation exceptions raised while building a reporting run.

Every exception carries a category, a severity, a description, the affected account or report line,
an amount where one applies, references to the source rows and suggested investigation steps. An
exception never changes a figure: it explains one (D-102).
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.agents.financial_reporting.domain.engine import Acct, EngineInput, Statements

TB_OUT_OF_BALANCE = "trial_balance_out_of_balance"
SFP_OUT_OF_BALANCE = "sfp_out_of_balance"
UNMAPPED_ACCOUNT = "unmapped_account"
UNREVIEWED_MAPPING = "unreviewed_mapping"
INVALID_MAPPING = "invalid_mapping"
INCONSISTENT_CLASSIFICATION = "inconsistent_classification"
UNEXPECTED_BALANCE = "unexpected_balance"
OPENING_MISMATCH = "opening_balance_mismatch"
ROLLFORWARD_MISMATCH = "rollforward_mismatch"
CASH_FLOW_UNRECONCILED = "cash_flow_unreconciled"
MISSING_DATA = "missing_data"
MISSING_COMPARATIVE = "missing_comparative"
INVALID_PERIOD = "invalid_period"
SCHEDULE_MISMATCH = "schedule_mismatch"
CLOSING_ENTRIES = "closing_entries_included"
UNKNOWN_ACCOUNT = "unknown_account"
NON_POSTING_ACCOUNT = "non_posting_account"

CATEGORY_LABELS = {
    TB_OUT_OF_BALANCE: "Trial balance out of balance",
    SFP_OUT_OF_BALANCE: "Statement of financial position out of balance",
    UNMAPPED_ACCOUNT: "Unmapped account",
    UNREVIEWED_MAPPING: "Mapping not reviewed",
    INVALID_MAPPING: "Invalid mapping",
    INCONSISTENT_CLASSIFICATION: "Inconsistent classification",
    UNEXPECTED_BALANCE: "Unexpected debit/credit balance",
    OPENING_MISMATCH: "Opening balance differs from prior closing",
    ROLLFORWARD_MISMATCH: "Closing balance does not roll forward",
    CASH_FLOW_UNRECONCILED: "Cash flow does not reconcile",
    MISSING_DATA: "Missing data",
    MISSING_COMPARATIVE: "Missing comparative data",
    INVALID_PERIOD: "Invalid reporting period",
    SCHEDULE_MISMATCH: "Supporting schedule does not agree",
    CLOSING_ENTRIES: "Closing entries included",
    UNKNOWN_ACCOUNT: "Account not in the chart of accounts",
    NON_POSTING_ACCOUNT: "Balance on a heading, total or blocked account",
}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
MAX_PER_CATEGORY = 200


class Collector:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self._counts: dict[str, int] = {}

    def add(self, category: str, severity: str, title: str, description: str, *, account_no: str | None = None,
            line_code: str | None = None, amount: Decimal | None = None, refs: list | None = None,
            steps: list[str] | None = None) -> None:
        n = self._counts.get(category, 0) + 1
        self._counts[category] = n
        if n == MAX_PER_CATEGORY + 1:
            self.items.append({"category": category, "severity": severity,
                               "title": f"More {CATEGORY_LABELS.get(category, category).lower()} exceptions",
                               "description": f"Only the first {MAX_PER_CATEGORY} are listed individually.",
                               "account_no": None, "line_code": None, "amount": None, "source_refs": [],
                               "steps": []})
        if n > MAX_PER_CATEGORY:
            return
        self.items.append({"category": category, "severity": severity, "title": title[:200],
                           "description": description, "account_no": account_no, "line_code": line_code,
                           "amount": None if amount is None else str(amount.quantize(Decimal("0.01"))),
                           "source_refs": (refs or [])[:20], "steps": steps or []})


def _m(v: Decimal | None) -> str:
    return "n/a" if v is None else f"{v.quantize(Decimal('0.01')):,}"


def run_checks(inp: EngineInput, accts: dict[str, Acct], comp_accts: dict[str, Acct], codes: dict,
               closing: Statements | None, opening: Statements | None, movement: Statements | None,
               exc: Collector) -> None:
    cur = inp.current
    tol = inp.settings.tolerance
    accounts = inp.accounts

    # Periods
    if cur.period_start > cur.period_end:
        exc.add(INVALID_PERIOD, "high", "Invalid reporting period", "The period starts after it ends.")
    if inp.comparative is not None:
        c = inp.comparative
        if c.period_end >= cur.period_start:
            exc.add(INVALID_PERIOD, "high", "Comparative period overlaps the current period",
                    f"The comparative period ends {c.period_end.isoformat()}, on or after the current period starts "
                    f"({cur.period_start.isoformat()}).", steps=["Choose a comparative dataset for an earlier period"])
        elif abs((c.period_end - c.period_start).days - (cur.period_end - cur.period_start).days) > 3:
            exc.add(INVALID_PERIOD, "low", "Comparative period has a different length",
                    f"The current period is {(cur.period_end - cur.period_start).days + 1} days and the comparative "
                    f"period {(c.period_end - c.period_start).days + 1} days, so income statement comparisons are "
                    "not like for like.", steps=["Use a comparative dataset covering a period of the same length"])
    else:
        exc.add(MISSING_COMPARATIVE, "low", "No comparative period",
                "No comparative dataset was chosen, so movements and percentage changes are not shown.",
                steps=["Import the previous period's trial balance and choose it as the comparative"])
    if inp.budget is not None and (inp.budget.period_start, inp.budget.period_end) != (cur.period_start,
                                                                                      cur.period_end):
        exc.add(INVALID_PERIOD, "medium", "Budget period differs from the reporting period",
                f"The budget covers {inp.budget.period_start.isoformat()} to {inp.budget.period_end.isoformat()}; "
                f"actual figures cover {cur.period_start.isoformat()} to {cur.period_end.isoformat()}.",
                steps=["Import a budget for the same period"])

    # Mapping
    for no in sorted(accts):
        a = accts[no]
        info = accounts.get(no)
        active = any(v not in (None, Decimal(0)) for v in (a.opening, a.closing, a.debit, a.credit))
        me = inp.mapping.get(no)
        if info is None and accounts:
            exc.add(UNKNOWN_ACCOUNT, "low", f"Account {no} is not in the chart of accounts",
                    f"Account {no} ({a.name or 'no name'}) has figures in the dataset but is not in the imported chart "
                    "of accounts.", account_no=no, refs=a.refs,
                    steps=["Re-import the chart of accounts if the account is new",
                           "Check the account number in the export"])
        if info is not None and (info.account_type != "posting" or info.blocked) and active:
            exc.add(NON_POSTING_ACCOUNT, "medium", f"Balance on {info.account_type} account {no}",
                    f"Account {no} {info.name} is a {info.account_type} account{' and is blocked' if info.blocked else ''}"
                    " but has figures. Totals or headings in a trial balance double-count other accounts.",
                    account_no=no, refs=a.refs,
                    steps=["Check the import excluded total and heading rows", "Check postings to blocked accounts"])
        if me is None:
            if active:
                amount = a.closing if a.closing is not None else a.movement
                exc.add(UNMAPPED_ACCOUNT, "high", f"Account {no} is not mapped to a report line",
                        f"Account {no} ({(info.name if info else a.name) or 'no name'}) has a closing balance of "
                        f"{_m(a.closing)} and movements of {_m(a.movement)} but no report line, so it is left out of "
                        "the statements.", account_no=no, amount=amount, refs=a.refs,
                        steps=["Map the account in Account Mapping and generate a new run"])
            continue
        ln = codes.get(me.line_code)
        if ln is None or ln["kind"] != "line":
            exc.add(INVALID_MAPPING, "high", f"Account {no} is mapped to an invalid line",
                    f"Account {no} is mapped to {me.line_code}, which is not a line accounts can be mapped to in this "
                    "template, so it is left out of the statements.", account_no=no, line_code=me.line_code,
                    refs=a.refs, steps=["Map the account to a current report line"])
            continue
        if me.status != "confirmed" and active:
            sev = "high" if me.confidence == "low" else "medium" if me.confidence == "medium" else "low"
            exc.add(UNREVIEWED_MAPPING, sev, f"Suggested mapping for {no} not reviewed",
                    f"Account {no} was mapped to {ln['label']} by a suggestion ({me.confidence or 'unknown'} "
                    "confidence) that nobody has confirmed.", account_no=no, line_code=ln["code"], refs=a.refs,
                    steps=["Review and confirm or change the mapping in Account Mapping"])
        _classification(no, a, info, ln, exc)
        _unexpected(no, a, info, ln, exc)

    # Accounts in the comparative period that are not mapped at that date
    for no, a in comp_accts.items():
        me = (inp.comparative_mapping or inp.mapping).get(no)
        if me is None and any(v not in (None, Decimal(0)) for v in (a.closing, a.debit, a.credit)) and no not in accts:
            exc.add(UNMAPPED_ACCOUNT, "medium", f"Comparative account {no} is not mapped",
                    f"Account {no} has figures in the comparative period but no report line at that date, so the "
                    "comparative figures leave it out.", account_no=no, refs=a.refs,
                    steps=["Map the account (with an effective date covering the comparative period)"])

    # Roll-forward per account
    for no in sorted(accts):
        a = accts[no]
        if a.opening is not None and a.closing is not None and abs(a.opening + a.movement - a.closing) > tol:
            diff = a.opening + a.movement - a.closing
            exc.add(ROLLFORWARD_MISMATCH, "high", f"Account {no} does not roll forward",
                    f"Opening {_m(a.opening)} plus movements {_m(a.movement)} differs from the closing balance "
                    f"{_m(a.closing)} by {_m(diff)}.", account_no=no, amount=diff, refs=a.refs,
                    steps=["Re-export the trial balance", "Check for entries posted after the export"])

    # Opening balances against the prior period's closing balances. Income statement accounts restart at zero
    # after the year-end close and retained earnings receive the closed surplus, so those are compared together:
    # retained earnings plus the unclosed surplus must carry forward.
    if inp.comparative is not None and cur.has_opening and inp.comparative.has_closing \
            and (cur.period_start - inp.comparative.period_end).days == 1:
        comp_map = inp.comparative_mapping if inp.comparative_mapping is not None else inp.mapping

        def pooled(no: str, mp) -> bool:
            me = mp.get(no)
            ln = codes.get(me.line_code) if me else None
            return ln is not None and (ln["statement"] == "sci" or ln.get("equity_column") == "retained_earnings")

        pool_o = pool_p = Decimal(0)
        pool_refs: list = []
        for no in sorted(set(accts) | set(comp_accts)):
            o = accts[no].opening if no in accts else Decimal(0)
            p = comp_accts[no].closing if no in comp_accts else Decimal(0)
            if pooled(no, inp.mapping) or pooled(no, comp_map):
                pool_o += o or 0
                pool_p += p or 0
                if (o or 0) != (p or 0):
                    pool_refs += (accts[no].refs if no in accts else []) + (comp_accts[no].refs if no in comp_accts
                                                                            else [])
                continue
            if abs(o - p) > tol:
                exc.add(OPENING_MISMATCH, "high", f"Opening balance of {no} differs from the prior closing balance",
                        f"Account {no}: opening balance {_m(o)}, prior period closing balance {_m(p)} (difference "
                        f"{_m(o - p)}).", account_no=no, amount=o - p,
                        refs=(accts[no].refs if no in accts else []) + (comp_accts[no].refs if no in comp_accts else []),
                        steps=["Check for entries posted to the prior period after it was reported",
                               "Check both exports use the same dimension filters"])
        if abs(pool_o - pool_p) > tol:
            exc.add(OPENING_MISMATCH, "high", "Retained earnings and the surplus do not carry forward",
                    f"At the start of the period, retained earnings plus income statement balances are {_m(-pool_o)} "
                    f"(credit); at the end of the prior period they were {_m(-pool_p)} (difference "
                    f"{_m(pool_o - pool_p)}). The year-end close moves the surplus into retained earnings without "
                    "changing this total.", amount=pool_o - pool_p, line_code="RETAINED_EARNINGS", refs=pool_refs,
                    steps=["Check for entries posted to the prior year after it was reported",
                           "Check the year-end close posted the full surplus"])

    # Closing entries included: income statement accounts closed in the period's own export
    if movement is not None and closing is not None:
        sci_accts = [no for no in accts if (inp.mapping.get(no) and codes.get(inp.mapping[no].line_code, {})
                                            .get("statement") == "sci")]
        if sci_accts and all((accts[no].closing or 0) == 0 for no in sci_accts) and any(
                accts[no].debit or accts[no].credit for no in sci_accts) and movement.amount("NET_SURPLUS") == 0:
            exc.add(CLOSING_ENTRIES, "high", "Income statement accounts are closed in this period",
                    "Every income and expense account has a zero closing balance and the period's result is zero. "
                    "The export probably includes the year-end closing entries, so the income statement shows "
                    "nothing.", steps=["Export the trial balance excluding closing entries",
                                       ("In Business Central, use a date filter that ends before the closing "
                                        "date entries or exclude them")])

    if not cur.has_movements:
        exc.add(MISSING_DATA, "medium", "No movements for the period",
                "The dataset has no movements, so the statement of comprehensive income, cash flows and changes in "
                "equity cannot be prepared.", steps=["Import a trial balance with net change or debit/credit columns"])
    if not cur.has_closing:
        exc.add(MISSING_DATA, "medium", "No closing balances",
                "The dataset has no closing balances, so the statement of financial position cannot be prepared.")


def _classification(no: str, a: Acct, info, ln: dict, exc: Collector) -> None:
    if info is None:
        return
    st = ln["statement"]
    if info.income_balance == "income_statement" and st == "sfp" or info.income_balance == "balance_sheet" and \
            st == "sci":
        exc.add(INCONSISTENT_CLASSIFICATION, "high", f"Account {no} is mapped to the other statement",
                f"The chart of accounts marks {no} {info.name} as {info.income_balance.replace('_', ' ')}, but it is "
                f"mapped to {ln['label']}.", account_no=no, line_code=ln["code"], refs=a.refs,
                steps=["Check the mapping and the account's Income/Balance setting"])
        return
    nature = ln.get("nature")
    if info.nature and nature and nature != "mixed" and info.nature != nature:
        exc.add(INCONSISTENT_CLASSIFICATION, "medium", f"Account {no} category differs from its report line",
                f"The chart of accounts puts {no} {info.name} under {info.nature}, but it is mapped to {ln['label']} "
                f"({nature}).", account_no=no, line_code=ln["code"], refs=a.refs,
                steps=["Check the mapping and the account category"])


_CONTRA = re.compile(r"accumulated|depreciation|amorti[sz]ation|provision|allowance|impairment", re.IGNORECASE)


def _unexpected(no: str, a: Acct, info, ln: dict, exc: Collector) -> None:
    nature = ln.get("nature")
    if ln.get("contra") or nature == "mixed":
        return
    name = (info.name if info else a.name) or ""
    if _CONTRA.search(name):
        return  # contra accounts (accumulated depreciation, provisions) carry the opposite balance by design
    if ln["statement"] == "sfp" and a.closing is not None and a.closing != 0:
        debit_normal = nature == "asset"
        if (a.closing > 0) != debit_normal:
            exc.add(UNEXPECTED_BALANCE, "low", f"Account {no} has a {'debit' if a.closing > 0 else 'credit'} balance",
                    f"{no} {name} is mapped to {ln['label']} ({nature}) but has a "
                    f"{'debit' if a.closing > 0 else 'credit'} closing balance of {_m(abs(a.closing))}.",
                    account_no=no, line_code=ln["code"], amount=a.closing, refs=a.refs,
                    steps=["Check for misposted entries or an account that should be reclassified",
                           "Overdrawn bank accounts are usually shown as liabilities"])
    elif ln["statement"] == "sci" and a.movement != 0:
        debit_normal = nature == "expense"
        if (a.movement > 0) != debit_normal:
            exc.add(UNEXPECTED_BALANCE, "low", f"Account {no} moved the unusual way",
                    f"{no} {name} is mapped to {ln['label']} ({nature}) but its net movement is a "
                    f"{'debit' if a.movement > 0 else 'credit'} of {_m(abs(a.movement))}.", account_no=no,
                    line_code=ln["code"], amount=a.movement, refs=a.refs,
                    steps=["Check for reversals, refunds or misposted entries in the period"])
