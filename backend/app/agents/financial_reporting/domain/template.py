"""Reporting template: the structure of the statements, schedules, indicators and loan classification.

The built-in default below is a general SACCO structure in the style of IFRS financial statements.
It is a starting point, not a regulatory format: every organisation can change it (a new version is
saved each time and runs keep the version they used). Line kinds:

- header:   a label only
- line:     accounts are mapped to it; its amount is the sum of those accounts
- total:    the sum of the lines or totals listed in `sum_of`
- computed: calculated by the engine (`formula`): only `unclosed_surplus` exists, the surplus not
            yet transferred to retained earnings (the closing balances of all income statement
            accounts), so the statement of financial position includes the current year's result

Presentation signs: in the statement of financial position, assets are shown debit-positive and
liabilities and equity credit-positive; in the statement of comprehensive income everything is
credit-positive (income positive, expenses negative, shown in brackets). Totals are plain sums.

Cash flow attributes on statement of financial position lines (indirect method, D-105):
- cash_flow: cash | operating | investing | financing | tax | equity_reserve | none
- noncash_offset: the income statement line whose non-cash charge is part of this line's movement
  (depreciation in property and equipment, the impairment charge in the loan loss allowance)
Income statement lines marked non_cash are added back in operating activities; each must be the
noncash_offset of exactly one line, so the cash flow reconciles to the movement in cash.

Regulatory content (loan classification bands, non-performing classes, provision rates, the
indicators) is configurable and marked unverified (D-106): check it against the current SASRA
requirements before relying on it.
"""

from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation
from typing import Any

DEFAULT_CODE = "sacco-standard"
DEFAULT_VERSION = 1

SFP, SCI = "sfp", "sci"
STATEMENT_TITLES = {SFP: "Statement of Financial Position", SCI: "Statement of Comprehensive Income"}
NATURES = {"asset", "liability", "equity", "income", "expense", "mixed"}
SFP_NATURES = {"asset", "liability", "equity"}
SCI_NATURES = {"income", "expense", "mixed"}  # mixed: income and expenses (e.g. other items)
CASH_FLOW = {"cash", "operating", "investing", "financing", "tax", "equity_reserve", "none"}
EQUITY_COLUMNS = {"share_capital", "statutory_reserve", "retained_earnings", "other_reserves"}
EQUITY_COLUMN_LABELS = {"share_capital": "Share capital", "statutory_reserve": "Statutory reserve",
                        "retained_earnings": "Retained earnings", "other_reserves": "Other reserves"}
SCHEDULE_EXTRAS = {"loan_portfolio", "provision_rollforward", "fixed_assets"}

# Totals the engine relies on for checks, the cash flow and the summary.
REQUIRED_TOTALS = {SFP: ("TOTAL_ASSETS", "TOTAL_LIABILITIES", "TOTAL_EQUITY", "TOTAL_LIABILITIES_AND_EQUITY"),
                   SCI: ("SURPLUS_BEFORE_TAX", "NET_SURPLUS")}


def _l(code, label, nature, level=2, **kw) -> dict:
    return {"code": code, "label": label, "kind": "line", "nature": nature, "level": level, **kw}


def _t(code, label, sum_of, level=1, **kw) -> dict:
    return {"code": code, "label": label, "kind": "total", "sum_of": list(sum_of), "level": level, **kw}


def _h(code, label, level=0) -> dict:
    return {"code": code, "label": label, "kind": "header", "level": level}


_SFP_LINES = [
    _h("H_ASSETS", "Assets"),
    _h("H_CURRENT_ASSETS", "Current assets", 1),
    _l("CASH", "Cash and cash equivalents", "asset", current=True, cash_flow="cash"),
    _l("INVESTMENTS_CURRENT", "Short-term investments", "asset", current=True, cash_flow="investing"),
    _l("LOANS_CURRENT", "Loans to members: due within one year", "asset", current=True, cash_flow="operating"),
    _l("RECEIVABLES", "Receivables and prepayments", "asset", current=True, cash_flow="operating"),
    _t("TOTAL_CURRENT_ASSETS", "Total current assets",
       ("CASH", "INVESTMENTS_CURRENT", "LOANS_CURRENT", "RECEIVABLES")),
    _h("H_NON_CURRENT_ASSETS", "Non-current assets", 1),
    _l("LOANS_NONCURRENT", "Loans to members: due after one year", "asset", current=False, cash_flow="operating"),
    _l("LOAN_PROVISION", "Less: allowance for loan impairment", "asset", current=False, cash_flow="operating",
       noncash_offset="IMPAIRMENT", contra=True),
    _l("INVESTMENTS_NONCURRENT", "Long-term investments", "asset", current=False, cash_flow="investing"),
    _l("PPE", "Property and equipment", "asset", current=False, cash_flow="investing",
       noncash_offset="DEPRECIATION"),
    _l("INTANGIBLES", "Intangible assets", "asset", current=False, cash_flow="investing"),
    _l("OTHER_NON_CURRENT_ASSETS", "Other non-current assets", "asset", current=False, cash_flow="investing"),
    _t("TOTAL_NON_CURRENT_ASSETS", "Total non-current assets",
       ("LOANS_NONCURRENT", "LOAN_PROVISION", "INVESTMENTS_NONCURRENT", "PPE", "INTANGIBLES",
        "OTHER_NON_CURRENT_ASSETS")),
    _t("TOTAL_ASSETS", "Total assets", ("TOTAL_CURRENT_ASSETS", "TOTAL_NON_CURRENT_ASSETS"), level=0, strong=True),

    _h("H_LIABILITIES", "Liabilities"),
    _h("H_MEMBER_DEPOSITS", "Members' deposits and savings", 1),
    _l("MEMBER_DEPOSITS", "Members' deposits (non-withdrawable)", "liability", current=False,
       cash_flow="operating"),
    _l("MEMBER_SAVINGS", "Members' savings (withdrawable)", "liability", current=True, cash_flow="operating"),
    _t("TOTAL_MEMBER_DEPOSITS", "Total members' deposits and savings", ("MEMBER_DEPOSITS", "MEMBER_SAVINGS")),
    _h("H_CURRENT_LIABILITIES", "Current liabilities", 1),
    _l("PAYABLES", "Payables and accruals", "liability", current=True, cash_flow="operating"),
    _l("INTEREST_DIVIDENDS_PAYABLE", "Interest and dividends payable", "liability", current=True,
       cash_flow="financing"),
    _l("TAX_PAYABLE", "Tax payable", "liability", current=True, cash_flow="tax"),
    _l("BORROWINGS_CURRENT", "Borrowings: due within one year", "liability", current=True, cash_flow="financing"),
    _t("TOTAL_CURRENT_LIABILITIES", "Total current liabilities",
       ("PAYABLES", "INTEREST_DIVIDENDS_PAYABLE", "TAX_PAYABLE", "BORROWINGS_CURRENT")),
    _h("H_NON_CURRENT_LIABILITIES", "Non-current liabilities", 1),
    _l("BORROWINGS_NONCURRENT", "Borrowings: due after one year", "liability", current=False,
       cash_flow="financing"),
    _l("OTHER_NON_CURRENT_LIABILITIES", "Other non-current liabilities", "liability", current=False,
       cash_flow="financing"),
    _t("TOTAL_NON_CURRENT_LIABILITIES", "Total non-current liabilities",
       ("BORROWINGS_NONCURRENT", "OTHER_NON_CURRENT_LIABILITIES")),
    _t("TOTAL_LIABILITIES", "Total liabilities",
       ("TOTAL_MEMBER_DEPOSITS", "TOTAL_CURRENT_LIABILITIES", "TOTAL_NON_CURRENT_LIABILITIES"), level=0,
       strong=True),

    _h("H_EQUITY", "Equity"),
    _l("SHARE_CAPITAL", "Members' share capital", "equity", cash_flow="financing", equity_column="share_capital"),
    _h("H_INSTITUTIONAL_CAPITAL", "Institutional capital", 1),
    _l("STATUTORY_RESERVE", "Statutory reserve", "equity", cash_flow="equity_reserve",
       equity_column="statutory_reserve"),
    _l("CAPITAL_GRANTS", "Capital grants and donations", "equity", cash_flow="equity_reserve",
       equity_column="other_reserves"),
    _t("TOTAL_INSTITUTIONAL_CAPITAL", "Total institutional capital", ("STATUTORY_RESERVE", "CAPITAL_GRANTS")),
    _h("H_RETAINED_RESERVES", "Retained earnings and reserves", 1),
    _l("RETAINED_EARNINGS", "Retained earnings", "equity", cash_flow="equity_reserve",
       equity_column="retained_earnings"),
    {"code": "CURRENT_SURPLUS", "label": "Surplus for the year not yet transferred", "kind": "computed",
     "formula": "unclosed_surplus", "nature": "equity", "level": 2, "cash_flow": "equity_reserve",
     "equity_column": "retained_earnings"},
    _l("OTHER_RESERVES", "Other reserves", "equity", cash_flow="equity_reserve", equity_column="other_reserves"),
    _l("PROPOSED_DIVIDENDS", "Proposed dividends and interest on shares", "equity", cash_flow="equity_reserve",
       equity_column="retained_earnings"),
    _t("TOTAL_RETAINED_RESERVES", "Total retained earnings and reserves",
       ("RETAINED_EARNINGS", "CURRENT_SURPLUS", "OTHER_RESERVES", "PROPOSED_DIVIDENDS")),
    _t("TOTAL_EQUITY", "Total equity", ("SHARE_CAPITAL", "TOTAL_INSTITUTIONAL_CAPITAL", "TOTAL_RETAINED_RESERVES"),
       level=0, strong=True),
    _t("TOTAL_LIABILITIES_AND_EQUITY", "Total liabilities and equity", ("TOTAL_LIABILITIES", "TOTAL_EQUITY"),
       level=0, strong=True),
]

_SCI_LINES = [
    _l("INTEREST_INCOME", "Interest income", "income", level=1, operating=True),
    _l("INTEREST_EXPENSE", "Interest expense", "expense", level=1, operating=True),
    _t("NET_INTEREST_INCOME", "Net interest income", ("INTEREST_INCOME", "INTEREST_EXPENSE"), level=0),
    _l("FEE_INCOME", "Fee and commission income", "income", level=1, operating=True),
    _l("OTHER_OPERATING_INCOME", "Other operating income", "income", level=1, operating=True),
    _t("TOTAL_OPERATING_INCOME", "Total operating income",
       ("NET_INTEREST_INCOME", "FEE_INCOME", "OTHER_OPERATING_INCOME"), level=0, strong=True),
    _l("IMPAIRMENT", "Impairment and provision expenses", "expense", level=1, operating=True, non_cash=True),
    _h("H_OPERATING_EXPENSES", "Operating expenses", 1),
    _l("PERSONNEL", "Personnel expenses", "expense", level=2, operating=True),
    _l("ADMINISTRATIVE", "Administrative expenses", "expense", level=2, operating=True),
    _l("DEPRECIATION", "Depreciation and amortisation", "expense", level=2, operating=True, non_cash=True),
    _l("OTHER_OPERATING_EXPENSES", "Other operating expenses", "expense", level=2, operating=True),
    _t("OPERATING_EXPENSES", "Total operating expenses",
       ("PERSONNEL", "ADMINISTRATIVE", "DEPRECIATION", "OTHER_OPERATING_EXPENSES"), level=1),
    _t("OPERATING_SURPLUS", "Operating surplus/(deficit)",
       ("TOTAL_OPERATING_INCOME", "IMPAIRMENT", "OPERATING_EXPENSES"), level=0, strong=True),
    _l("NON_OPERATING", "Other income and expenses", "mixed", level=1, operating=False),
    _t("SURPLUS_BEFORE_TAX", "Surplus/(deficit) before tax", ("OPERATING_SURPLUS", "NON_OPERATING"), level=0,
       strong=True),
    _l("TAX_EXPENSE", "Tax expense", "expense", level=1, operating=False, tax=True),
    _t("NET_SURPLUS", "Net surplus/(deficit) for the period", ("SURPLUS_BEFORE_TAX", "TAX_EXPENSE"), level=0,
       strong=True),
]

_SCHEDULES = [
    {"code": "cash", "title": "Cash and cash equivalents", "lines": ["CASH"]},
    {"code": "investments", "title": "Investments", "lines": ["INVESTMENTS_CURRENT", "INVESTMENTS_NONCURRENT"]},
    {"code": "loans", "title": "Loans and advances to members", "lines": ["LOANS_CURRENT", "LOANS_NONCURRENT"],
     "extra": "loan_portfolio"},
    {"code": "provisions", "title": "Loan loss provisions and impairment", "lines": ["LOAN_PROVISION", "IMPAIRMENT"],
     "extra": "provision_rollforward"},
    {"code": "deposits", "title": "Members' deposits and savings", "lines": ["MEMBER_DEPOSITS", "MEMBER_SAVINGS"]},
    {"code": "borrowings", "title": "Borrowings", "lines": ["BORROWINGS_CURRENT", "BORROWINGS_NONCURRENT"]},
    {"code": "ppe", "title": "Property and equipment", "lines": ["PPE", "INTANGIBLES"], "extra": "fixed_assets"},
    {"code": "receivables", "title": "Receivables and prepayments", "lines": ["RECEIVABLES"]},
    {"code": "payables", "title": "Payables and accruals",
     "lines": ["PAYABLES", "INTEREST_DIVIDENDS_PAYABLE", "TAX_PAYABLE"]},
    {"code": "institutional_capital", "title": "Institutional capital",
     "lines": ["STATUTORY_RESERVE", "CAPITAL_GRANTS"]},
    {"code": "reserves", "title": "Share capital, retained earnings and reserves",
     "lines": ["SHARE_CAPITAL", "RETAINED_EARNINGS", "OTHER_RESERVES", "PROPOSED_DIVIDENDS"]},
    {"code": "admin_expenses", "title": "Administrative expenses", "lines": ["ADMINISTRATIVE"]},
    {"code": "personnel_expenses", "title": "Personnel expenses", "lines": ["PERSONNEL"]},
    {"code": "interest", "title": "Interest income and expense", "lines": ["INTEREST_INCOME", "INTEREST_EXPENSE"]},
]

_UNVERIFIED = ("Unverified: an illustrative calculation, not a regulatory return. Check the definition against "
               "the current SASRA requirements before relying on it.")

_INDICATORS = [
    {"code": "institutional_capital_to_assets", "label": "Institutional capital to total assets",
     "numerator": ["TOTAL_INSTITUTIONAL_CAPITAL", "TOTAL_RETAINED_RESERVES"], "denominator": ["TOTAL_ASSETS"],
     "note": _UNVERIFIED},
    {"code": "liquidity", "label": "Liquid assets to members' savings and current liabilities",
     "numerator": ["CASH", "INVESTMENTS_CURRENT"], "denominator": ["MEMBER_SAVINGS", "TOTAL_CURRENT_LIABILITIES"],
     "note": _UNVERIFIED},
    {"code": "loans_to_deposits", "label": "Gross loans to members' deposits and savings",
     "numerator": ["LOANS_CURRENT", "LOANS_NONCURRENT"], "denominator": ["TOTAL_MEMBER_DEPOSITS"],
     "note": "Ratio of the loan book to member funds."},
    {"code": "cost_to_income", "label": "Operating expenses to total operating income",
     "numerator": ["OPERATING_EXPENSES"], "denominator": ["TOTAL_OPERATING_INCOME"], "absolute": True,
     "note": "Lower is more efficient."},
    {"code": "npl_ratio", "label": "Non-performing loans to gross loan portfolio", "source": "loan_portfolio",
     "note": _UNVERIFIED + " Needs a loan portfolio import."},
]

_LOAN_CLASSIFICATION = {
    "validation_status": "unverified",
    "note": "Configure the bands, the non-performing classes and any provision rates to match the current SASRA "
            "requirements. Classifications supplied in the loan portfolio file take precedence over the bands.",
    # A loan falls in the last band whose min_days it reaches.
    "bands": [{"class": "Performing", "min_days": 0}, {"class": "Watch", "min_days": 31},
              {"class": "Substandard", "min_days": 91}, {"class": "Doubtful", "min_days": 181},
              {"class": "Loss", "min_days": 361}],
    "non_performing": ["Substandard", "Doubtful", "Loss"],
    # class -> rate as a decimal string, e.g. "0.05". Empty: no required-provision comparison is made.
    "provision_rates": {},
}

DEFAULT_TEMPLATE: dict[str, Any] = {
    "code": DEFAULT_CODE,
    "version": DEFAULT_VERSION,
    "name": "SACCO standard (IFRS style)",
    "validation_status": "default",
    "statements": {SFP: {"title": STATEMENT_TITLES[SFP], "lines": _SFP_LINES},
                   SCI: {"title": STATEMENT_TITLES[SCI], "lines": _SCI_LINES}},
    "schedules": _SCHEDULES,
    "indicators": _INDICATORS,
    "loan_classification": _LOAN_CLASSIFICATION,
}


def default_template() -> dict:
    return copy.deepcopy(DEFAULT_TEMPLATE)


# --- helpers ---------------------------------------------------------------------------------------------
def all_lines(template: dict) -> list[dict]:
    return [{**ln, "statement": st} for st in (SFP, SCI) for ln in template["statements"][st]["lines"]]


def line_index(template: dict) -> dict[str, dict]:
    return {ln["code"]: ln for ln in all_lines(template)}


def mappable_lines(template: dict) -> list[dict]:
    """Lines accounts can be mapped to."""
    return [ln for ln in all_lines(template) if ln["kind"] == "line"]


def is_income_statement_line(line: dict) -> bool:
    return line["statement"] == SCI


# --- validation --------------------------------------------------------------------------------------------
def template_problems(t: dict) -> list[str]:
    """Structural problems that would make the engine's results unreliable. A template is saved only
    when this returns nothing."""
    p: list[str] = []
    try:
        lines = all_lines(t)
    except (KeyError, TypeError):
        return ["The template must contain statements.sfp.lines and statements.sci.lines"]
    if not isinstance(t.get("name"), str) or not t["name"].strip():
        p.append("The template needs a name")
    codes: dict[str, dict] = {}
    for ln in lines:
        code = ln.get("code")
        if not isinstance(code, str) or not code.strip() or len(code) > 50:
            p.append(f"Every line needs a code of 1 to 50 characters ({ln.get('label')!r})")
            continue
        if code in codes:
            p.append(f"Line code {code} is used more than once")
        codes[code] = ln
        if not isinstance(ln.get("label"), str) or not ln["label"].strip():
            p.append(f"Line {code} needs a label")
        kind = ln.get("kind")
        if kind not in ("header", "line", "total", "computed"):
            p.append(f"Line {code}: unknown kind {kind!r}")
            continue
        if kind in ("line", "computed"):
            nature = ln.get("nature")
            allowed = SFP_NATURES if ln["statement"] == SFP else SCI_NATURES
            if nature not in allowed:
                p.append(f"Line {code}: nature must be one of {sorted(allowed)}")
        if kind == "computed" and (ln["statement"] != SFP or ln.get("formula") != "unclosed_surplus"):
            p.append(f"Line {code}: the only computed line is 'unclosed_surplus' in the statement of financial "
                     "position")
        if ln["statement"] == SFP and kind in ("line", "computed"):
            if ln.get("cash_flow", "none") not in CASH_FLOW:
                p.append(f"Line {code}: cash_flow must be one of {sorted(CASH_FLOW)}")
            if ln.get("equity_column") is not None and ln["equity_column"] not in EQUITY_COLUMNS:
                p.append(f"Line {code}: equity_column must be one of {sorted(EQUITY_COLUMNS)}")
            if ln.get("nature") == "equity" and not ln.get("equity_column"):
                p.append(f"Equity line {code} needs an equity_column for the statement of changes in equity")
    for ln in lines:
        if ln.get("kind") != "total":
            continue
        refs = ln.get("sum_of")
        if not isinstance(refs, list) or not refs:
            p.append(f"Total {ln.get('code')} must list the codes it adds up (sum_of)")
            continue
        for r in refs:
            target = codes.get(r)
            if target is None:
                p.append(f"Total {ln['code']} refers to unknown line {r}")
            elif target["statement"] != ln["statement"]:
                p.append(f"Total {ln['code']} adds a line from the other statement ({r})")
            elif target.get("kind") == "header":
                p.append(f"Total {ln['code']} adds a header ({r})")
    p += _cycle_problems(codes)
    for st, required in REQUIRED_TOTALS.items():
        for code in required:
            if code not in codes or codes[code]["statement"] != st or codes[code]["kind"] != "total":
                p.append(f"The {STATEMENT_TITLES[st]} must keep the total {code}")
    p += _coverage_problems(codes)
    cash_lines = [c for c, ln in codes.items() if ln["statement"] == SFP and ln.get("cash_flow") == "cash"]
    if not cash_lines:
        p.append("At least one statement of financial position line must have cash_flow 'cash'")
    # Non-cash income statement lines must each be offset by exactly one SFP line.
    for code, ln in codes.items():
        if ln["statement"] == SCI and ln.get("non_cash"):
            offsets = [c for c, x in codes.items() if x.get("noncash_offset") == code]
            if len(offsets) != 1:
                p.append(f"Non-cash line {code} must be the noncash_offset of exactly one statement of financial "
                         f"position line (found {len(offsets)})")
    for code, ln in codes.items():
        off = ln.get("noncash_offset")
        if off and (codes.get(off) is None or codes[off]["statement"] != SCI or not codes[off].get("non_cash")):
            p.append(f"Line {code}: noncash_offset {off} must be a non-cash income statement line")
    computed = [c for c, ln in codes.items() if ln.get("kind") == "computed"]
    if len(computed) > 1:
        p.append("Only one unclosed surplus line is allowed")
    p += _schedule_problems(t, codes)
    p += _indicator_problems(t, codes)
    p += _loan_classification_problems(t.get("loan_classification"))
    return p


def _cycle_problems(codes: dict[str, dict]) -> list[str]:
    state: dict[str, int] = {}
    out: list[str] = []

    def visit(c: str) -> None:
        if state.get(c) == 2:
            return
        if state.get(c) == 1:
            out.append(f"Total {c} refers back to itself")
            return
        state[c] = 1
        for r in codes[c].get("sum_of") or []:
            if r in codes:
                visit(r)
        state[c] = 2

    for c, ln in codes.items():
        if ln.get("kind") == "total":
            visit(c)
    return sorted(set(out))


def leaves(codes: dict[str, dict], code: str) -> list[str]:
    """The line/computed codes a total adds up (each once)."""
    ln = codes[code]
    if ln["kind"] != "total":
        return [code]
    out: list[str] = []
    for r in ln["sum_of"]:
        for leaf in leaves(codes, r):
            if leaf not in out:
                out.append(leaf)
    return out


def _coverage_problems(codes: dict[str, dict]) -> list[str]:
    """The checks only mean something if each line is counted exactly once in the main totals."""
    p: list[str] = []
    if any(c not in codes for st in REQUIRED_TOTALS.values() for c in st):
        return p
    try:
        checks = {
            "TOTAL_ASSETS": [c for c, ln in codes.items() if ln["statement"] == SFP and ln.get("nature") == "asset"
                             and ln["kind"] in ("line", "computed")],
            "TOTAL_LIABILITIES": [c for c, ln in codes.items() if ln["statement"] == SFP
                                  and ln.get("nature") == "liability" and ln["kind"] in ("line", "computed")],
            "TOTAL_EQUITY": [c for c, ln in codes.items() if ln["statement"] == SFP and ln.get("nature") == "equity"
                             and ln["kind"] in ("line", "computed")],
            "NET_SURPLUS": [c for c, ln in codes.items() if ln["statement"] == SCI
                            and ln["kind"] in ("line", "computed")],
        }
        for total, expected in checks.items():
            got = _leaf_counts(codes, total)
            missing = [c for c in expected if c not in got]
            twice = [c for c, n in got.items() if n > 1]
            wrong = [c for c in got if c not in expected]
            if missing:
                p.append(f"{total} does not include: {', '.join(missing)}")
            if twice:
                p.append(f"{total} counts these lines more than once: {', '.join(twice)}")
            if wrong:
                p.append(f"{total} includes lines of another kind: {', '.join(wrong)}")
        tle = _leaf_counts(codes, "TOTAL_LIABILITIES_AND_EQUITY")
        if set(tle) != set(checks["TOTAL_LIABILITIES"]) | set(checks["TOTAL_EQUITY"]) or any(n > 1 for n in
                                                                                             tle.values()):
            p.append("TOTAL_LIABILITIES_AND_EQUITY must add up every liability and equity line exactly once")
        sbt = set(_leaf_counts(codes, "SURPLUS_BEFORE_TAX"))
        tax = {c for c, ln in codes.items() if ln.get("tax")}
        if sbt & tax:
            p.append("SURPLUS_BEFORE_TAX must not include the tax line")
    except RecursionError:
        p.append("The totals refer to each other in a loop")
    return p


def _leaf_counts(codes: dict[str, dict], code: str) -> dict[str, int]:
    out: dict[str, int] = {}

    def walk(c: str) -> None:
        ln = codes[c]
        if ln["kind"] == "total":
            for r in ln["sum_of"]:
                if r in codes:
                    walk(r)
        elif ln["kind"] in ("line", "computed"):
            out[c] = out.get(c, 0) + 1

    walk(code)
    return out


def _schedule_problems(t: dict, codes: dict[str, dict]) -> list[str]:
    p: list[str] = []
    seen = set()
    for s in t.get("schedules") or []:
        code = s.get("code")
        if not code or code in seen:
            p.append(f"Schedule codes must be present and unique ({code!r})")
        seen.add(code)
        if not s.get("title"):
            p.append(f"Schedule {code} needs a title")
        for ln in s.get("lines") or []:
            if ln not in codes or codes[ln]["kind"] != "line":
                p.append(f"Schedule {code}: {ln} is not a line accounts can be mapped to")
        if s.get("extra") is not None and s["extra"] not in SCHEDULE_EXTRAS:
            p.append(f"Schedule {code}: unknown extra {s['extra']!r}")
    return p


def _indicator_problems(t: dict, codes: dict[str, dict]) -> list[str]:
    p: list[str] = []
    for i in t.get("indicators") or []:
        if not i.get("code") or not i.get("label"):
            p.append("Every indicator needs a code and a label")
            continue
        if i.get("source") == "loan_portfolio":
            continue
        for side in ("numerator", "denominator"):
            refs = i.get(side) or []
            if not refs:
                p.append(f"Indicator {i['code']} needs a {side}")
            for r in refs:
                if r not in codes or codes[r]["kind"] == "header":
                    p.append(f"Indicator {i['code']}: unknown line {r}")
    return p


def _loan_classification_problems(lc: Any) -> list[str]:
    if lc is None:
        return []
    p: list[str] = []
    bands = lc.get("bands") or []
    days = [b.get("min_days") for b in bands]
    if not bands or any(not isinstance(d, int) or d < 0 for d in days) or days != sorted(set(days)) or days[0] != 0:
        p.append("Loan classification bands must start at 0 days and increase")
    classes = {b.get("class") for b in bands}
    if any(not c for c in classes):
        p.append("Every loan classification band needs a class name")
    for c in lc.get("non_performing") or []:
        if c not in classes:
            p.append(f"Non-performing class {c} is not one of the bands")
    for c, rate in (lc.get("provision_rates") or {}).items():
        try:
            r = Decimal(str(rate))
            ok = r.is_finite() and Decimal(0) <= r <= Decimal(1)
        except InvalidOperation:
            ok = False
        if not ok:
            p.append(f"Provision rate for {c} must be between 0 and 1")
        if c not in classes:
            p.append(f"Provision rate given for unknown class {c}")
    return p
