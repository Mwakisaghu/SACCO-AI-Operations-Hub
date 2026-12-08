"""Integrated three-statement forecasting (D-115). Deterministic, Decimal only, no database and no AI.

How it works:

1. The starting position is a reporting run's closing statement of financial position (actual figures). The
   run must balance; a forecast never starts from figures that do not.
2. Each assumption (driver) turns into balanced double-entry postings at report-line level for every projected
   period: interest income debits cash and credits interest income, depreciation debits depreciation and credits
   property and equipment, a loan disbursement debits loans and credits cash, and so on. Cash is never a plug:
   it is the result of the postings, so it can fall below zero (which is reported).
3. Each projected period's line-level trial balance goes through the SAME reporting engine that prepares the
   actual statements (domain/engine.py). The engine produces the projected statement of comprehensive income,
   statement of financial position, indirect cash flow and changes in equity, and checks that the trial
   balance and the statement of financial position balance and that the cash flow reconciles to cash.
4. At each period end the income statement is closed into retained earnings, so the net surplus flows into
   equity and the next period starts from the projected closing position.

Rates are annual and applied pro rata to the balance at the start of each period (simple, not compounded
within a period; compounding happens across periods because balances move). Monthly amounts are multiplied
by the months in the period; growth on monthly amounts steps up with the months elapsed. Every posting is
rounded to the cent. Projected figures are never mixed with actual figures: actuals stay in the base run.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.agents.financial_reporting.analyst.domain import kpis as kpi_mod
from app.agents.financial_reporting.analyst.domain.common import (
    ZERO,
    add_months,
    d,
    m,
    month_end,
    period_months,
    q2,
)
from app.agents.financial_reporting.domain import checks as ck
from app.agents.financial_reporting.domain import engine
from app.agents.financial_reporting.domain.template import SCI, SFP, all_lines

FREQUENCIES = {"monthly": 1, "quarterly": 3, "annual": 12}
MAX_PERIODS = 36
MAX_HORIZON_MONTHS = 60
INTEGRITY = {ck.TB_OUT_OF_BALANCE, ck.SFP_OUT_OF_BALANCE, ck.CASH_FLOW_UNRECONCILED}
FORECAST_KPIS = ("liquidity", "loan_to_deposit", "roa", "cost_to_income", "institutional_capital_to_assets")

# --- report-line roles -------------------------------------------------------------------------------------------
SFP_ROLES = {"LOANS_CURRENT": "loans", "LOANS_NONCURRENT": "loans", "LOAN_PROVISION": "provision", "PPE": "ppe",
             "MEMBER_DEPOSITS": "deposits", "MEMBER_SAVINGS": "savings", "BORROWINGS_CURRENT": "borrowings",
             "BORROWINGS_NONCURRENT": "borrowings", "SHARE_CAPITAL": "share_capital",
             "RETAINED_EARNINGS": "retained"}
SCI_ROLES = {"INTEREST_INCOME": "loan_yield_pct", "INTEREST_EXPENSE": "cost_of_funds_pct",
             "FEE_INCOME": "fee_income_monthly", "OTHER_OPERATING_INCOME": "other_income_monthly",
             "IMPAIRMENT": "impairment_rate_pct", "PERSONNEL": "personnel_monthly",
             "ADMINISTRATIVE": "administrative_monthly", "DEPRECIATION": "depreciation_rate_pct",
             "OTHER_OPERATING_EXPENSES": "other_opex_monthly", "NON_OPERATING": "non_operating_monthly",
             "TAX_EXPENSE": "tax_rate_pct"}

# code: (label, unit, group, minimum, maximum, description)
A = {
    "loan_yield_pct": ("Yield on loans", "% a year", "Income", 0, 100,
                       "Interest income as a percentage of gross loans at the start of each period"),
    "fee_income_monthly": ("Fee and commission income", "per month", "Income", 0, None,
                           "Fee and commission income per month before growth"),
    "fee_income_growth_pct": ("Growth in fee income", "% a year", "Income", -100, 1000,
                              "Annual growth applied to fee income, stepping up with the months elapsed"),
    "other_income_monthly": ("Other operating income", "per month", "Income", 0, None,
                             "Other operating income per month"),
    "non_operating_monthly": ("Other income and expenses (net)", "per month", "Income", None, None,
                              "Non-operating items per month (often one-off; positive is income)"),
    "cost_of_funds_pct": ("Cost of funds", "% a year", "Expenses", 0, 100,
                          ("Interest expense as a percentage of members' deposits, savings and borrowings at the "
                           "start of each period")),
    "personnel_monthly": ("Personnel expenses", "per month", "Expenses", 0, None,
                          "Personnel expenses per month before growth"),
    "administrative_monthly": ("Administrative expenses", "per month", "Expenses", 0, None,
                               "Administrative expenses per month before growth"),
    "other_opex_monthly": ("Other operating expenses", "per month", "Expenses", 0, None,
                           "Other operating expenses per month before growth"),
    "opex_growth_pct": ("Growth in operating expenses", "% a year", "Expenses", -100, 1000,
                        "Annual growth applied to personnel, administrative and other operating expenses"),
    "impairment_rate_pct": ("Impairment charge rate", "% a year", "Loans", 0, 100,
                            "Impairment charge as a percentage of gross loans at the start of each period"),
    "loan_disbursements_monthly": ("Loan disbursements", "per month", "Loans", 0, None,
                                   "New loans disbursed per month"),
    "loan_repayment_rate_pct": ("Loan repayment rate", "% a year", "Loans", 0, 1000,
                                "Principal repaid as a percentage of gross loans at the start of each period"),
    "loan_repayment_change_pct": ("Change in loan repayments", "%", "Loans", -100, 100,
                                  "Adjusts repayments: -10 means members repay 10% less than the repayment rate"),
    "deposit_growth_pct": ("Growth in members' deposits", "% a year", "Funding", -100, 1000,
                           "Net growth in non-withdrawable deposits"),
    "savings_growth_pct": ("Growth in members' savings", "% a year", "Funding", -100, 1000,
                           "Net growth in withdrawable savings"),
    "savings_withdrawal_shock_pct": ("One-off savings withdrawal", "% once", "Funding", 0, 100,
                                     "Share of withdrawable savings withdrawn in the first projected period"),
    "share_capital_growth_pct": ("Growth in share capital", "% a year", "Funding", -100, 1000,
                                 "Net growth in members' share capital"),
    "borrowings_repayment_monthly": ("Borrowings repaid", "per month", "Funding", 0, None,
                                     "Principal of external borrowings repaid per month"),
    "depreciation_rate_pct": ("Depreciation rate", "% a year", "Assets", 0, 100,
                              "Depreciation as a percentage of property and equipment at the start of each period"),
    "capex_monthly": ("Capital expenditure", "per month", "Assets", 0, None,
                      "Purchases of property and equipment per month"),
    "tax_rate_pct": ("Tax rate", "% of surplus", "Tax and dividends", 0, 100,
                     "Tax as a percentage of surplus before tax (nil on a deficit)"),
    "dividends_amount": ("Dividends and interest on shares paid", "once", "Tax and dividends", 0, None,
                         "Paid from retained earnings in the first projected period"),
}
ORDER = list(A)

# Scenario presets: illustrative inputs, not established facts (they are saved with the forecast and editable).
PRESETS = {
    "base": {"name": "Base case", "description": "Assumptions derived from the actual period, unchanged.",
             "adjustments": []},
    "optimistic": {"name": "Optimistic case",
                   "description": "Illustrative inputs: more lending, stronger deposit growth, lower impairment and "
                                  "slower cost growth.",
                   "adjustments": [("loan_disbursements_monthly", "multiply", "1.10"),
                                   ("deposit_growth_pct", "add", "2"), ("savings_growth_pct", "add", "2"),
                                   ("fee_income_growth_pct", "add", "5"), ("opex_growth_pct", "add", "-2"),
                                   ("impairment_rate_pct", "multiply", "0.8")]},
    "pessimistic": {"name": "Pessimistic case",
                    "description": "Illustrative inputs: repayments 10% lower, higher impairment, weaker deposit "
                                   "growth, a 5% one-off savings withdrawal and faster cost growth.",
                    "adjustments": [("loan_repayment_change_pct", "set", "-10"),
                                    ("impairment_rate_pct", "multiply", "1.5"), ("deposit_growth_pct", "add", "-3"),
                                    ("savings_growth_pct", "add", "-3"), ("savings_withdrawal_shock_pct", "set", "5"),
                                    ("fee_income_growth_pct", "add", "-5"), ("opex_growth_pct", "add", "3"),
                                    ("loan_disbursements_monthly", "multiply", "0.9")]},
}


class ForecastError(ValueError):
    """The forecast cannot be prepared from the data supplied (the message says why)."""


@dataclass(frozen=True)
class Base:
    """The actual starting point, read from one reporting run."""

    template: dict
    currency: str
    period_start: date
    period_end: date
    sfp: dict            # code -> line dict from the run (presentation signs)
    sci: dict
    sfp_balanced: bool
    tb_balanced: bool
    loan_flows: dict | None = None     # {"debits", "credits", "gross": bool}
    capex: Decimal | None = None       # fixed asset register additions for the period
    budget: dict | None = None         # code -> budget amount for the period (presentation)
    budget_period: dict | None = None


def base_from_run(template: dict, results: dict, **extra) -> Base:
    p = results["period"]
    sm = results["summary"]
    return Base(template=template, currency=results["currency"], period_start=date.fromisoformat(p["start"]),
                period_end=date.fromisoformat(p["end"]),
                sfp={ln["code"]: ln for ln in results["statements"]["sfp"]["lines"]},
                sci={ln["code"]: ln for ln in results["statements"]["sci"]["lines"]},
                sfp_balanced=bool(sm.get("sfp_balanced")), tb_balanced=bool(sm.get("tb_balanced")),
                budget_period=results.get("budget_period"), **extra)


# --- assumptions ---------------------------------------------------------------------------------------------------
def _a(code, value: Decimal, source: str, basis: str) -> dict:
    label, unit, group, *_ = A[code]
    return {"code": code, "label": label, "unit": unit, "group": group, "value": str(value), "source": source,
            "basis": basis, "description": A[code][5]}


def _cur(b: Base, code: str, col: str = "current") -> Decimal | None:
    ln = b.sfp.get(code) or b.sci.get(code)
    return d(ln.get(col)) if ln else None


def _total(b: Base, codes, col="current") -> Decimal | None:
    vals = [_cur(b, c, col) for c in codes if c in b.sfp]
    if not vals or any(v is None for v in vals):
        return None
    return sum(vals, ZERO)


def _avg(b: Base, codes) -> tuple[Decimal | None, str]:
    close = _total(b, codes)
    opening = _total(b, codes, "opening")
    if close is None:
        return None, "not available"
    if opening is None:
        return close, "closing balance"
    return (opening + close) / 2, "average of opening and closing balances"


def _rate(amount: Decimal | None, base: Decimal | None, months: Decimal) -> Decimal:
    if amount is None or not base:
        return Decimal("0.00")
    return q2(abs(amount) / abs(base) * 12 / months * 100)


def derive_assumptions(b: Base, basis: str = "actual") -> tuple[list[dict], list[str]]:
    """Base-case assumptions derived from the actual period (or its budget for income and expenses), each with
    the calculation it came from. Returns (assumptions, limitations)."""
    months = period_months(b.period_start, b.period_end)
    per = f"{b.period_start.isoformat()} to {b.period_end.isoformat()}"
    limits: list[str] = []
    out: list[dict] = []
    loans = [c for c, r in SFP_ROLES.items() if r == "loans" and c in b.sfp]
    funding = [c for c, r in SFP_ROLES.items() if r in ("deposits", "savings", "borrowings") and c in b.sfp]
    use_budget = basis == "budget" and b.budget
    if basis == "budget" and not b.budget:
        limits.append("The base run has no budget, so income and expenses use the actual period's run-rate.")
        use_budget = False
    src_label = f"budget {b.budget_period['start']} to {b.budget_period['end']}" if use_budget else f"actual {per}"

    def line(code):
        if use_budget and code in b.budget:
            return d(b.budget[code])
        return _cur(b, code)

    lavg, lnote = _avg(b, loans)
    favg, fnote = _avg(b, funding)
    ii, ie = _cur(b, "INTEREST_INCOME"), _cur(b, "INTEREST_EXPENSE")
    out.append(_a("loan_yield_pct", _rate(ii, lavg, months), "derived",
                  f"Interest income {m(ii)} for {per}, annualised, divided by gross loans ({lnote} {m(lavg)})."))
    for code, ln in (("fee_income_monthly", "FEE_INCOME"), ("other_income_monthly", "OTHER_OPERATING_INCOME")):
        v = line(ln)
        out.append(_a(code, q2(abs(v) / months) if v is not None else Decimal("0.00"), "derived",
                      f"{(b.sci.get(ln) or {}).get('label', ln)} {m(v)} for {src_label}, divided by "
                      f"{months} month(s)." if v is not None else "Line not in the reporting template: nil."))
    out.append(_a("fee_income_growth_pct", Decimal("0.00"), "default",
                  "No growth assumed: set a rate if fee volumes are expected to change."))
    out.append(_a("non_operating_monthly", Decimal("0.00"), "default",
                  "Not projected: other income and expenses are treated as non-recurring."))
    out.append(_a("cost_of_funds_pct", _rate(ie, favg, months), "derived",
                  f"Interest expense {m(ie)} for {per}, annualised, divided by deposits, savings and borrowings "
                  f"({fnote} {m(favg)})."))
    for code, ln in (("personnel_monthly", "PERSONNEL"), ("administrative_monthly", "ADMINISTRATIVE"),
                     ("other_opex_monthly", "OTHER_OPERATING_EXPENSES")):
        v = line(ln)
        out.append(_a(code, q2(abs(v) / months) if v is not None else Decimal("0.00"), "derived",
                      f"{(b.sci.get(ln) or {}).get('label', ln)} {m(abs(v))} for {src_label}, divided by "
                      f"{months} month(s)." if v is not None else "Line not in the reporting template: nil."))
    out.append(_a("opex_growth_pct", Decimal("0.00"), "default",
                  "No growth assumed: one period of actuals does not establish a trend. Set a rate (for example "
                  "expected salary increments or inflation)."))
    imp = _cur(b, "IMPAIRMENT")
    out.append(_a("impairment_rate_pct", _rate(imp, lavg, months), "derived",
                  f"Impairment charge {m(abs(imp) if imp is not None else None)} for {per}, annualised, divided by "
                  f"gross loans ({lnote} {m(lavg)})."))
    flows = b.loan_flows or {}
    lopen = _total(b, loans, "opening")
    lclose = _total(b, loans)
    if flows.get("gross"):
        disb = q2(d(flows["debits"]) / months)
        out.append(_a("loan_disbursements_monthly", disb, "derived",
                      f"Debits to loan accounts {m(d(flows['debits']))} for {per} (disbursements), divided by "
                      f"{months} month(s)."))
        out.append(_a("loan_repayment_rate_pct", _rate(d(flows["credits"]), lopen or lavg, months), "derived",
                      f"Credits to loan accounts {m(d(flows['credits']))} for {per} (repayments and write-offs), "
                      f"annualised, divided by gross loans at the start of the period {m(lopen or lavg)}."))
    else:
        net = (lclose - lopen) if lclose is not None and lopen is not None else None
        out.append(_a("loan_disbursements_monthly", q2(max(net, ZERO) / months) if net is not None else Decimal("0.00"),
                      "derived", f"Net growth in gross loans {m(net)} for {per}, divided by {months} month(s): the data "
                                 "shows net movements only." if net is not None else "No opening loan balance: nil."))
        out.append(_a("loan_repayment_rate_pct", Decimal("0.00"), "default",
                      "Gross repayments are not in the data (net movements only), so disbursements above are net of "
                      "repayments. Import G/L entries, or set disbursements and a repayment rate, to model "
                      "repayment scenarios."))
        limits.append("Gross loan disbursements and repayments are not in the data (the trial balance has net "
                      "movements), so loan growth is projected net and a change in repayments has no effect until a "
                      "repayment rate is set.")
    out.append(_a("loan_repayment_change_pct", Decimal("0.00"), "default", "No change to the repayment rate."))
    for code, ln, label in (("deposit_growth_pct", "MEMBER_DEPOSITS", "Members' deposits"),
                            ("savings_growth_pct", "MEMBER_SAVINGS", "Members' savings"),
                            ("share_capital_growth_pct", "SHARE_CAPITAL", "Share capital")):
        o, c = _cur(b, ln, "opening"), _cur(b, ln)
        if o is None or c is None:
            out.append(_a(code, Decimal("0.00"), "default", f"{label}: no opening balance, so no growth assumed."))
            continue
        out.append(_a(code, _rate(c - o, o, months) * (1 if c >= o else -1), "derived",
                      f"{label} moved from {m(o)} to {m(c)} during {per}; the change is annualised."))
    out.append(_a("savings_withdrawal_shock_pct", Decimal("0.00"), "default", "No one-off withdrawal."))
    bo, bc = _total(b, [c for c in b.sfp if SFP_ROLES.get(c) == "borrowings"], "opening"), \
        _total(b, [c for c in b.sfp if SFP_ROLES.get(c) == "borrowings"])
    rep = q2(max(bo - bc, ZERO) / months) if bo is not None and bc is not None else Decimal("0.00")
    out.append(_a("borrowings_repayment_monthly", rep, "derived" if bo is not None else "default",
                  f"Borrowings fell from {m(bo)} to {m(bc)} during {per}; the reduction per month is assumed to "
                  "continue." if bo is not None and bc is not None and bo > bc else "No reduction in borrowings in the "
                                                                                     "actual period: nil."))
    ppe_avg, pnote = _avg(b, ["PPE"])
    dep = _cur(b, "DEPRECIATION")
    out.append(_a("depreciation_rate_pct", _rate(dep, ppe_avg, months), "derived",
                  f"Depreciation {m(abs(dep) if dep is not None else None)} for {per}, annualised, divided by "
                  f"property and equipment ({pnote} {m(ppe_avg)})."))
    if b.capex is not None:
        out.append(_a("capex_monthly", q2(b.capex / months), "derived",
                      f"Additions in the fixed asset register {m(b.capex)} for {per}, divided by {months} month(s)."))
    else:
        po, pc = _cur(b, "PPE", "opening"), _cur(b, "PPE")
        net = (pc - po + abs(dep or ZERO)) if po is not None and pc is not None else None
        out.append(_a("capex_monthly", q2(max(net, ZERO) / months) if net is not None else Decimal("0.00"), "derived",
                      f"Movement in property and equipment plus depreciation {m(net)} for {per} (net of disposals: no "
                      "fixed asset register in the run), divided by the months." if net is not None else "No opening "
                      "balance for property and equipment: nil."))
    sbt, tax = _cur(b, "SURPLUS_BEFORE_TAX"), _cur(b, "TAX_EXPENSE")
    rate = q2(abs(tax) / sbt * 100) if sbt and sbt > 0 and tax is not None else Decimal("0.00")
    out.append(_a("tax_rate_pct", min(rate, Decimal(100)), "derived",
                  f"Tax expense {m(abs(tax) if tax is not None else None)} divided by surplus before tax {m(sbt)} for "
                  f"{per}." if sbt and sbt > 0 else "No surplus before tax in the actual period: nil."))
    out.append(_a("dividends_amount", Decimal("0.00"), "default", "No dividend payment assumed in the horizon."))
    for c in b.sci:
        ln = b.sci[c]
        if ln["kind"] == "line" and c not in SCI_ROLES:
            limits.append(f"Income statement line {c} ({ln['label']}) has no forecast driver and is not projected.")
    tcodes = {x["code"]: x for x in all_lines(b.template)}
    for c, ln in b.sfp.items():
        if ln["kind"] == "line" and c not in SFP_ROLES and (tcodes.get(c) or {}).get("cash_flow") != "cash" \
                and d(ln.get("current")):
                limits.append(f"{ln['label']} is held at its closing balance (no driver).")
    out.sort(key=lambda x: ORDER.index(x["code"]))
    return out, limits


def check_value(code: str, value) -> Decimal:
    if code not in A:
        raise ForecastError(f"Unknown assumption {code}")
    try:
        v = Decimal(str(value))
    except Exception as exc:
        raise ForecastError(f"{A[code][0]}: enter a number") from exc
    if not v.is_finite():
        raise ForecastError(f"{A[code][0]}: enter a number")
    lo, hi = A[code][3], A[code][4]
    if lo is not None and v < lo:
        raise ForecastError(f"{A[code][0]} must be at least {lo}")
    if hi is not None and v > hi:
        raise ForecastError(f"{A[code][0]} must be at most {hi}")
    return q2(v)


def apply_scenario(base: list[dict], adjustments: list, overrides: dict, scenario_name: str) -> list[dict]:
    """Base assumptions with the scenario's adjustments, then the user's overrides. Each changed assumption
    records what it was and why it changed."""
    out = [dict(a) for a in base]
    by = {a["code"]: a for a in out}
    for code, op, value in adjustments:
        a = by[code]
        old, v = Decimal(a["value"]), Decimal(str(value))
        new = old + v if op == "add" else old * v if op == "multiply" else v
        how = {"add": f"{'+' if v >= 0 else ''}{v} percentage points", "multiply": f"x {v}", "set": f"set to {v}"}[op]
        a.update(value=str(check_value(code, max(new, Decimal(A[code][3])) if A[code][3] is not None else new)),
                 source="scenario", basis=f"{scenario_name}: base value {old} {how} (illustrative scenario input). "
                                          f"Base: {a['basis']}")
    for code, value in (overrides or {}).items():
        a = by.get(code)
        if a is None:
            raise ForecastError(f"Unknown assumption {code}")
        v = check_value(code, value)
        if Decimal(a["value"]) != v or a["source"] != "user":
            a.update(value=str(v), source="user", basis=f"Set by the user (was {a['value']}).")
    return out


# --- projection ----------------------------------------------------------------------------------------------------
def _period_dates(base_end: date, months: int, n: int) -> list[tuple[date, date]]:
    out = []
    start = base_end + timedelta(days=1)
    for _ in range(n):
        end_month = add_months(date(start.year, start.month, 1), months - 1)
        end = month_end(end_month.year, end_month.month)
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


def _label(start: date, end: date, freq: str) -> str:
    if freq == "monthly":
        return f"{start:%b %Y}"
    if freq == "quarterly":
        return f"{start:%b}-{end:%b %Y}"
    return f"{start:%b %Y}-{end:%b %Y}"


def _dp(ln: dict, presentation: Decimal) -> Decimal:
    """Presentation sign -> debit-positive (assets are already debit-positive)."""
    return presentation if ln.get("nature") == "asset" else -presentation


class _Book:
    """Line-level double entry for one projected period."""

    def __init__(self, opening: dict[str, Decimal]):
        self.opening = dict(opening)
        self.dr: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self.cr: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self.postings: list[dict] = []

    def bal(self, code: str) -> Decimal:
        return self.opening.get(code, ZERO) + self.dr[code] - self.cr[code]

    def post(self, dr: str, cr: str, amount: Decimal, driver: str, text: str) -> None:
        amount = q2(amount)
        if amount == 0:
            return
        if amount < 0:
            dr, cr, amount = cr, dr, -amount
        self.dr[dr] += amount
        self.cr[cr] += amount
        self.postings.append({"driver": driver, "description": text, "debit": dr, "credit": cr, "amount": m(amount)})

    def split(self, codes: list[str], amount: Decimal) -> list[tuple[str, Decimal]]:
        """Share an amount across lines in proportion to their balances (the last takes the rounding)."""
        amount = q2(amount)
        weights = [max(abs(self.bal(c)), ZERO) for c in codes]
        total = sum(weights, ZERO)
        if not codes:
            return []
        if total == 0:
            return [(codes[0], amount)]
        out, left = [], amount
        for i, c in enumerate(codes):
            part = left if i == len(codes) - 1 else q2(amount * weights[i] / total)
            out.append((c, part))
            left -= part
        return out


def project(b: Base, assumptions: list[dict], frequency: str, periods: int,
            kpi_defs: list[dict] | None = None) -> dict:
    """Project `periods` periods of `frequency` from the base run. Returns the periods with their engine-
    prepared statements, integrity checks and postings, and a summary."""
    if frequency not in FREQUENCIES:
        raise ForecastError("Frequency must be monthly, quarterly or annual")
    mp = FREQUENCIES[frequency]
    if not 1 <= periods <= MAX_PERIODS or periods * mp > MAX_HORIZON_MONTHS:
        raise ForecastError(f"Choose 1 to {MAX_PERIODS} periods and at most {MAX_HORIZON_MONTHS} months in total")
    if not b.sfp_balanced:
        raise ForecastError("The base run's statement of financial position does not balance. A forecast needs a "
                            "balanced starting position: resolve the run's high-severity exceptions first.")
    v = {a["code"]: Decimal(a["value"]) for a in assumptions}
    missing = [c for c in A if c not in v]
    if missing:
        raise ForecastError(f"Missing assumption(s): {', '.join(missing)}")
    t = b.template
    codes = {ln["code"]: ln for ln in all_lines(t)}
    sfp_leaf = [c for c, ln in codes.items() if ln["statement"] == SFP and ln["kind"] == "line"]
    sci_leaf = [c for c, ln in codes.items() if ln["statement"] == SCI and ln["kind"] == "line"]
    cash = next((c for c in sfp_leaf if codes[c].get("cash_flow") == "cash"), None)
    if cash is None:
        raise ForecastError("The reporting template has no cash line")
    role = {c: SFP_ROLES[c] for c in sfp_leaf if c in SFP_ROLES}
    by_role: dict[str, list[str]] = defaultdict(list)
    for c, r in role.items():
        by_role[r].append(c)
    limitations = []
    for r in ("loans", "deposits", "savings", "retained", "ppe", "provision"):
        if not by_role.get(r):
            limitations.append(f"The template has no line for '{r}': drivers that post to it are skipped.")
    retained = (by_role.get("retained") or [None])[0]
    if retained is None:
        raise ForecastError("The reporting template has no retained earnings line to close the surplus into")

    # Opening position (debit-positive), the unclosed surplus folded into retained earnings.
    opening: dict[str, Decimal] = {}
    for c in sfp_leaf:
        ln = b.sfp.get(c)
        opening[c] = _dp(codes[c], d(ln.get("current")) or ZERO) if ln else ZERO
    for c, ln in codes.items():
        if ln["statement"] == SFP and ln["kind"] == "computed":
            opening[retained] += _dp(ln, d((b.sfp.get(c) or {}).get("current")) or ZERO)
    imbalance = sum(opening.values(), ZERO)
    if imbalance != 0:
        raise ForecastError(f"The base position does not balance (difference {m(imbalance)}). Resolve the run's "
                            "exceptions first.")

    def has(r):
        return bool(by_role.get(r))

    out_periods = []
    position = opening
    dates = _period_dates(b.period_end, mp, periods)
    for k, (start, end) in enumerate(dates, start=1):
        bk = _Book(position)
        elapsed = Decimal(mp * k)
        frac = Decimal(mp) / 12
        loans0 = sum((bk.bal(c) for c in by_role.get("loans", [])), ZERO)
        funding0 = -sum((bk.bal(c) for r in ("deposits", "savings", "borrowings") for c in by_role.get(r, [])), ZERO)
        ppe0 = sum((bk.bal(c) for c in by_role.get("ppe", [])), ZERO)
        opex_f = 1 + v["opex_growth_pct"] / 100 * elapsed / 12
        fee_f = 1 + v["fee_income_growth_pct"] / 100 * elapsed / 12

        def inc(line, amount, driver, text, bk=bk):
            if line in codes and amount:
                bk.post(cash, line, amount, driver, text)

        def exp(line, amount, driver, text, bk=bk):
            if line in codes and amount:
                bk.post(line, cash, amount, driver, text)

        inc("INTEREST_INCOME", v["loan_yield_pct"] / 100 * loans0 * frac, "loan_yield_pct",
            "Interest on gross loans at the start of the period")
        exp("INTEREST_EXPENSE", v["cost_of_funds_pct"] / 100 * funding0 * frac, "cost_of_funds_pct",
            "Interest on deposits, savings and borrowings at the start of the period")
        inc("FEE_INCOME", v["fee_income_monthly"] * mp * fee_f, "fee_income_monthly", "Fee and commission income")
        inc("OTHER_OPERATING_INCOME", v["other_income_monthly"] * mp, "other_income_monthly", "Other operating income")
        inc("NON_OPERATING", v["non_operating_monthly"] * mp, "non_operating_monthly", "Other income and expenses")
        exp("PERSONNEL", v["personnel_monthly"] * mp * opex_f, "personnel_monthly", "Personnel expenses")
        exp("ADMINISTRATIVE", v["administrative_monthly"] * mp * opex_f, "administrative_monthly",
            "Administrative expenses")
        exp("OTHER_OPERATING_EXPENSES", v["other_opex_monthly"] * mp * opex_f, "other_opex_monthly",
            "Other operating expenses")
        if has("provision") and "IMPAIRMENT" in codes:
            bk.post("IMPAIRMENT", by_role["provision"][0], v["impairment_rate_pct"] / 100 * loans0 * frac,
                    "impairment_rate_pct", "Impairment charge on gross loans at the start of the period")
        if has("ppe") and "DEPRECIATION" in codes:
            bk.post("DEPRECIATION", by_role["ppe"][0], v["depreciation_rate_pct"] / 100 * ppe0 * frac,
                    "depreciation_rate_pct", "Depreciation on property and equipment at the start of the period")
        sbt = -sum((bk.bal(c) for c in sci_leaf if c != "TAX_EXPENSE"), ZERO)
        if sbt > 0 and "TAX_EXPENSE" in codes:
            exp("TAX_EXPENSE", sbt * v["tax_rate_pct"] / 100, "tax_rate_pct", "Tax on the surplus before tax (paid)")
        if has("loans"):
            disb = v["loan_disbursements_monthly"] * mp
            for c, part in bk.split(by_role["loans"], disb):
                bk.post(c, cash, part, "loan_disbursements_monthly", "Loans disbursed")
            repay = loans0 * v["loan_repayment_rate_pct"] / 100 * frac * (1 + v["loan_repayment_change_pct"] / 100)
            for c, part in bk.split(by_role["loans"], repay):
                bk.post(cash, c, part, "loan_repayment_rate_pct", "Loan principal repaid")
        for r, key, text in (("deposits", "deposit_growth_pct", "Net change in members' deposits"),
                             ("savings", "savings_growth_pct", "Net change in members' savings"),
                             ("share_capital", "share_capital_growth_pct", "Net change in share capital")):
            if has(r):
                line = by_role[r][0]
                bk.post(cash, line, -bk.bal(line) * v[key] / 100 * frac, key, text)
        if has("savings") and k == 1 and v["savings_withdrawal_shock_pct"]:
            line = by_role["savings"][0]
            bk.post(line, cash, -bk.bal(line) * v["savings_withdrawal_shock_pct"] / 100,
                    "savings_withdrawal_shock_pct", "One-off withdrawal of savings")
        if has("ppe"):
            bk.post(by_role["ppe"][0], cash, v["capex_monthly"] * mp, "capex_monthly", "Purchases of property and "
                                                                                       "equipment")
        if has("borrowings"):
            owed = -sum((bk.bal(c) for c in by_role["borrowings"]), ZERO)
            amt = min(v["borrowings_repayment_monthly"] * mp, max(owed, ZERO))
            for c, part in bk.split(by_role["borrowings"], amt):
                bk.post(c, cash, part, "borrowings_repayment_monthly", "Borrowings repaid")
        if k == 1 and v["dividends_amount"]:
            bk.post(retained, cash, v["dividends_amount"], "dividends_amount", "Dividends and interest on shares paid")

        # Line-level trial balance -> the reporting engine.
        balances = []
        for c in sfp_leaf + sci_leaf:
            op = bk.opening.get(c, ZERO) if c in sfp_leaf else ZERO
            balances.append(engine.Balance(id=f"P{k}:{c}", account_no=c, account_name=codes[c]["label"], opening=op,
                                           debit=bk.dr[c], credit=bk.cr[c], closing=op + bk.dr[c] - bk.cr[c]))
        ds = engine.DatasetInput(id=f"projection-{k}", label=_label(start, end, frequency), kind="projection",
                                 source="forecast", period_start=start, period_end=end, has_opening=True,
                                 has_movements=True, has_closing=True, balances=tuple(balances))
        results, excs = engine.build(engine.EngineInput(
            template=t, currency=b.currency, current=ds, mapping={c: engine.MapEntry(c) for c in sfp_leaf + sci_leaf}))
        sm = results["summary"]
        integrity = [e for e in excs if e["category"] in INTEGRITY]
        cf = results["cash_flow"]
        period_kpis = kpi_mod.compute([x for x in (kpi_defs or kpi_mod.default_kpis())
                                       if x["code"] in FORECAST_KPIS and x["kind"] == "ratio"], results)
        closing_cash = bk.bal(cash)
        out_periods.append({
            "index": k, "label": ds.label, "start": start.isoformat(), "end": end.isoformat(), "kind": "projection",
            "sfp": _condense(results["statements"]["sfp"]["lines"]),
            "sci": _condense(results["statements"]["sci"]["lines"]),
            "cash_flow": {key: cf.get(key) for key in ("operating", "investing", "financing", "net_operating",
                                                       "net_investing", "net_financing", "net_change", "opening_cash",
                                                       "closing_cash_reported", "difference", "reconciled")},
            "changes_in_equity": results["changes_in_equity"],
            "checks": {"tb_balanced": sm["tb_balanced"], "sfp_balanced": sm["sfp_balanced"],
                       "sfp_difference": sm["sfp_difference"], "cash_flow_reconciled": bool(cf.get("reconciled")),
                       "cash_flow_difference": cf.get("difference"), "cash_matches_balance_sheet":
                           d(cf.get("closing_cash_reported")) == closing_cash,
                       "exceptions": [{"category": e["category"], "title": e["title"]} for e in integrity]},
            "key": {"net_surplus": sm["net_surplus"], "total_operating_income": sm["total_operating_income"],
                    "operating_expenses": sm["operating_expenses"], "total_assets": sm["total_assets"],
                    "total_liabilities": sm["total_liabilities"], "total_equity": sm["total_equity"],
                    "closing_cash": m(closing_cash),
                    "gross_loans": m(sum((bk.bal(c) for c in by_role.get("loans", [])), ZERO)),
                    "member_deposits": m(-sum((bk.bal(c) for r in ("deposits", "savings")
                                              for c in by_role.get(r, [])), ZERO)),
                    "net_operating_cash_flow": cf.get("net_operating"), "net_change_in_cash": cf.get("net_change")},
            "kpis": {x["code"]: x.get("value") for x in period_kpis},
            "postings": bk.postings,
        })
        # Close the income statement into retained earnings for the next period.
        nxt = {c: bk.bal(c) for c in sfp_leaf}
        nxt[retained] += sum((bk.bal(c) for c in sci_leaf), ZERO)
        position = nxt

    cash_path = [(d(p["key"]["closing_cash"]), p["label"]) for p in out_periods]
    low = min(cash_path, key=lambda x: x[0])
    total_surplus = sum((d(p["key"]["net_surplus"]) or ZERO for p in out_periods), ZERO)
    last = out_periods[-1]
    return {
        "frequency": frequency, "periods": out_periods, "limitations": limitations,
        "summary": {"total_net_surplus": m(total_surplus), "closing_cash": last["key"]["closing_cash"],
                    "min_cash": m(low[0]), "min_cash_period": low[1], "cash_shortfall": low[0] < 0,
                    "closing_total_assets": last["key"]["total_assets"], "closing_gross_loans": last["key"]["gross_loans"],
                    "closing_member_deposits": last["key"]["member_deposits"],
                    "closing_liquidity": last["kpis"].get("liquidity"),
                    "all_checks_passed": all(p["checks"]["tb_balanced"] and p["checks"]["sfp_balanced"]
                                             and p["checks"]["cash_flow_reconciled"]
                                             and p["checks"]["cash_matches_balance_sheet"] for p in out_periods)},
    }


def _condense(lines: list[dict]) -> list[dict]:
    return [{"code": ln["code"], "label": ln["label"], "kind": ln["kind"], "level": ln.get("level", 1),
             "strong": ln.get("strong", False), "amount": ln.get("current")} for ln in lines]


def actual_block(b: Base) -> dict:
    """The base period's actual figures, labelled as actual, for side-by-side display with projections."""
    def cond(lines: dict) -> list[dict]:
        return [{"code": c, "label": ln["label"], "kind": ln["kind"], "level": ln.get("level", 1),
                 "strong": ln.get("strong", False), "amount": ln.get("current")} for c, ln in lines.items()]
    return {"index": 0, "label": f"Actual {b.period_start:%d %b %Y}-{b.period_end:%d %b %Y}",
            "start": b.period_start.isoformat(), "end": b.period_end.isoformat(), "kind": "actual",
            "sfp": cond(b.sfp), "sci": cond(b.sci)}


__all__ = [
    "PRESETS",
    "A",
    "Base",
    "ForecastError",
    "apply_scenario",
    "base_from_run",
    "derive_assumptions",
    "project",
]
