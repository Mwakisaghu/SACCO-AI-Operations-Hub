"""Financial performance indicators with configurable, documented formulas (D-113).

A definition names template line codes for its numerator and denominator and how each is measured:

- period:   the amount for the reporting period (income statement lines)
- closing:  the balance at the period end (statement of financial position lines)
- average:  (opening + closing) / 2 of a balance; the closing balance when no opening balance exists
            (the result then says so)

`annualise` scales period amounts to a year (x 12 / months in the period), so ratios of different period
lengths are comparable. `absolute` uses sizes (expenses are negative in the income statement). Loan
portfolio indicators (PAR, non-performing loans, provision coverage) use loan-level data.

Regulatory indicators are marked `unverified`: they are illustrative calculations, not SASRA returns, and
must be checked against the current requirements before anyone relies on them.
"""

from __future__ import annotations

import copy
from decimal import Decimal

from app.agents.financial_reporting.analyst.domain.common import HUNDRED, ZERO, d, m, pct2, period_months

UNVERIFIED = ("Unverified: an illustrative calculation, not a regulatory return. Check the definition against "
              "the current SASRA requirements before relying on it.")
GROSS_LOANS = ["LOANS_CURRENT", "LOANS_NONCURRENT"]
FUNDING = ["TOTAL_MEMBER_DEPOSITS", "BORROWINGS_CURRENT", "BORROWINGS_NONCURRENT"]
EARNING_ASSETS = ["LOANS_CURRENT", "LOANS_NONCURRENT", "INVESTMENTS_CURRENT", "INVESTMENTS_NONCURRENT"]
BASES = {"period", "closing", "average"}
PORTFOLIO_METRICS = {"par", "npl_ratio", "provision_coverage"}


def _r(code, label, num, num_basis, den, den_basis, *, annualise=False, absolute=False, better=None,
       status="standard", definition="", group="performance") -> dict:
    return {"code": code, "label": label, "kind": "ratio", "group": group, "numerator": list(num),
            "numerator_basis": num_basis, "denominator": list(den), "denominator_basis": den_basis,
            "annualise": annualise, "absolute": absolute, "higher_is_better": better, "status": status,
            "definition": definition}


def _p(code, label, metric, *, days=None, better=False, status="unverified", definition="") -> dict:
    return {"code": code, "label": label, "kind": "portfolio", "group": "portfolio", "metric": metric,
            "days": days, "higher_is_better": better, "status": status, "definition": definition}


DEFAULT_KPIS: list[dict] = [
    _r("roa", "Return on assets (ROA)", ["NET_SURPLUS"], "period", ["TOTAL_ASSETS"], "average", annualise=True,
       better=True, definition="Net surplus for the period, annualised, divided by average total assets."),
    _r("roe", "Return on equity (ROE)", ["NET_SURPLUS"], "period", ["TOTAL_EQUITY"], "average", annualise=True,
       better=True, definition="Net surplus for the period, annualised, divided by average total equity."),
    _r("net_interest_margin", "Net interest margin", ["NET_INTEREST_INCOME"], "period", EARNING_ASSETS, "average",
       annualise=True, better=True,
       definition="Net interest income, annualised, divided by average loans and investments (earning assets)."),
    _r("loan_yield", "Yield on loans", ["INTEREST_INCOME"], "period", GROSS_LOANS, "average", annualise=True,
       better=True, definition="Interest income, annualised, divided by average gross loans to members."),
    _r("cost_of_funds", "Cost of funds", ["INTEREST_EXPENSE"], "period", FUNDING, "average", annualise=True,
       absolute=True, better=False,
       definition="Interest expense, annualised, divided by average members' deposits, savings and borrowings."),
    _r("operating_expense_ratio", "Operating expense ratio", ["OPERATING_EXPENSES"], "period", ["TOTAL_ASSETS"],
       "average", annualise=True, absolute=True, better=False, group="efficiency",
       definition="Operating expenses, annualised, divided by average total assets."),
    _r("cost_to_income", "Cost to income", ["OPERATING_EXPENSES"], "period", ["TOTAL_OPERATING_INCOME"], "period",
       absolute=True, better=False, group="efficiency",
       definition="Operating expenses divided by total operating income for the period."),
    _r("loan_to_deposit", "Loan to deposit ratio", GROSS_LOANS, "closing", ["TOTAL_MEMBER_DEPOSITS"], "closing",
       group="liquidity",
       definition="Gross loans to members divided by members' deposits and savings at the period end."),
    _r("liquidity", "Liquidity ratio", ["CASH", "INVESTMENTS_CURRENT"], "closing",
       ["MEMBER_SAVINGS", "TOTAL_CURRENT_LIABILITIES"], "closing", better=True, status="unverified", group="liquidity",
       definition="Cash and short-term investments divided by withdrawable savings and current liabilities at the "
                  "period end. " + UNVERIFIED),
    _r("institutional_capital_to_assets", "Institutional capital to total assets",
       ["TOTAL_INSTITUTIONAL_CAPITAL", "TOTAL_RETAINED_RESERVES"], "closing", ["TOTAL_ASSETS"], "closing", better=True,
       status="unverified", group="capital",
       definition="Institutional capital (statutory reserve, grants, retained earnings and reserves) divided by total "
                  "assets at the period end. " + UNVERIFIED),
    _p("par30", "Portfolio at risk over 30 days (PAR 30)", "par", days=30,
       definition="Outstanding balance of loans more than 30 days in arrears divided by the gross loan portfolio "
                  "(loan-level data). " + UNVERIFIED),
    _p("par90", "Portfolio at risk over 90 days (PAR 90)", "par", days=90,
       definition="Outstanding balance of loans more than 90 days in arrears divided by the gross loan portfolio "
                  "(loan-level data). " + UNVERIFIED),
    _p("npl_ratio", "Non-performing loans ratio", "npl_ratio",
       definition="Loans in the non-performing classes of the reporting template's loan classification divided by "
                  "the gross loan portfolio. " + UNVERIFIED),
    _p("provision_coverage", "Provision coverage of non-performing loans", "provision_coverage", better=True,
       definition="Allowance for loan impairment in the ledger divided by non-performing loans. " + UNVERIFIED),
]


def default_kpis() -> list[dict]:
    return copy.deepcopy(DEFAULT_KPIS)


def kpi_problems(defs, line_codes: set[str]) -> list[str]:
    """Problems in KPI definitions; definitions are saved only when this returns nothing."""
    p: list[str] = []
    if not isinstance(defs, list) or not defs:
        return ["Give at least one indicator definition"]
    seen = set()
    for i, k in enumerate(defs):
        if not isinstance(k, dict):
            p.append(f"Indicator {i + 1} must be an object")
            continue
        code = k.get("code")
        if not isinstance(code, str) or not code.strip() or len(code) > 50:
            p.append(f"Indicator {i + 1} needs a code of 1 to 50 characters")
        elif code in seen:
            p.append(f"Indicator code {code} is used more than once")
        seen.add(code)
        if not isinstance(k.get("label"), str) or not k["label"].strip():
            p.append(f"Indicator {code} needs a label")
        kind = k.get("kind")
        if kind == "ratio":
            for side in ("numerator", "denominator"):
                codes = k.get(side)
                if not isinstance(codes, list) or not codes or not all(isinstance(c, str) for c in codes):
                    p.append(f"Indicator {code}: {side} must list report line codes")
                    continue
                unknown = [c for c in codes if c not in line_codes]
                if unknown:
                    p.append(f"Indicator {code}: unknown line code(s) in the {side}: {', '.join(unknown)}")
                if k.get(f"{side}_basis") not in BASES:
                    p.append(f"Indicator {code}: {side}_basis must be one of {sorted(BASES)}")
        elif kind == "portfolio":
            if k.get("metric") not in PORTFOLIO_METRICS:
                p.append(f"Indicator {code}: metric must be one of {sorted(PORTFOLIO_METRICS)}")
            if k.get("metric") == "par" and not (isinstance(k.get("days"), int) and 0 < k["days"] <= 1000):
                p.append(f"Indicator {code}: days must be a whole number from 1 to 1000")
        else:
            p.append(f"Indicator {code}: kind must be 'ratio' or 'portfolio'")
        if k.get("status", "standard") not in ("standard", "unverified"):
            p.append(f"Indicator {code}: status must be 'standard' or 'unverified'")
    return p


# --- calculation ---------------------------------------------------------------------------------------------
class LineValues:
    """Line amounts of one reporting run in presentation signs, by basis."""

    def __init__(self, results: dict, column: str = "current"):
        self.results = results
        self.column = column
        self.sfp = {ln["code"]: ln for ln in results["statements"]["sfp"]["lines"]}
        self.sci = {ln["code"]: ln for ln in results["statements"]["sci"]["lines"]}

    def has(self, code: str) -> bool:
        return code in self.sfp or code in self.sci

    def value(self, code: str, basis: str) -> tuple[Decimal | None, str | None]:
        """(amount, note). note explains a fallback (closing used for an average)."""
        if code in self.sci:
            ln = self.sci[code]
            return d(ln.get(self.column)), None
        ln = self.sfp.get(code)
        if ln is None:
            return None, None
        close = d(ln.get(self.column))
        if basis != "average":
            return close, None
        opening = d(ln.get("opening")) if self.column == "current" else None
        if close is None:
            return None, None
        if opening is None:
            return close, "closing balance used (no opening balance)"
        return (opening + close) / 2, None


def _side(lv: LineValues, codes: list[str], basis: str) -> tuple[Decimal | None, list[str], list[str]]:
    total, notes, missing = ZERO, [], []
    for c in codes:
        if not lv.has(c):
            missing.append(c)
            continue
        v, note = lv.value(c, basis)
        if v is None:
            missing.append(c)
            continue
        total += v
        if note and note not in notes:
            notes.append(note)
    return (None if missing else total), notes, missing


def ratio(defn: dict, lv: LineValues, months: Decimal | None) -> dict:
    num, n_notes, n_missing = _side(lv, defn["numerator"], defn["numerator_basis"])
    den, d_notes, d_missing = _side(lv, defn["denominator"], defn["denominator_basis"])
    out = {"numerator": m(num), "denominator": m(den), "notes": n_notes + [x for x in d_notes if x not in n_notes]}
    if n_missing or d_missing:
        out["value"] = None
        out["unavailable"] = "Missing line(s) in the run: " + ", ".join(n_missing + d_missing)
        return out
    if defn.get("absolute"):
        num, den = abs(num), abs(den)
    factor = None
    if defn.get("annualise"):
        if not months:
            out["value"] = None
            out["unavailable"] = "The period length is unknown, so the figure cannot be annualised"
            return out
        factor = Decimal(12) / months
        num = num * factor
        out["annualised_numerator"] = m(num)
        out["annualisation_factor"] = str(factor.quantize(Decimal("0.0001")))
    v = pct2(num, den)
    out["value"] = v
    if v is None:
        out["unavailable"] = "The denominator is zero"
    return out


def portfolio_metric(defn: dict, loans: list[dict] | None, portfolio_summary: dict | None,
                     allowance: Decimal | None) -> dict:
    metric = defn["metric"]
    if metric == "par":
        if not loans:
            return {"value": None, "unavailable": "Needs a loan portfolio import with days in arrears"}
        days = defn["days"]
        gross = sum((d(x["balance"]) for x in loans), ZERO)
        unknown = [x for x in loans if x.get("days_in_arrears") is None]
        at_risk = sum((d(x["balance"]) for x in loans if (x.get("days_in_arrears") or 0) > days), ZERO)
        out = {"numerator": m(at_risk), "denominator": m(gross), "value": pct2(at_risk, gross),
               "loan_count": len(loans), "loans_at_risk": sum(1 for x in loans if (x.get("days_in_arrears") or 0) > days),
               "notes": []}
        if unknown:
            out["notes"].append(f"{len(unknown)} loan(s) without days in arrears are treated as not at risk")
        return out
    if not portfolio_summary:
        return {"value": None, "unavailable": "Needs a loan portfolio in the reporting run"}
    if metric == "npl_ratio":
        return {"numerator": portfolio_summary.get("non_performing"), "denominator": portfolio_summary.get("gross"),
                "value": pct2(d(portfolio_summary["non_performing"]), d(portfolio_summary["gross"]))
                if d(portfolio_summary.get("gross")) else None, "notes": []}
    # provision coverage
    npl = d(portfolio_summary.get("non_performing"))
    if allowance is None:
        return {"value": None, "unavailable": "No allowance for loan impairment line in the run"}
    if not npl:
        return {"value": None, "unavailable": "There are no non-performing loans", "numerator": m(allowance)}
    return {"numerator": m(allowance), "denominator": m(npl), "value": pct2(allowance, npl), "notes": []}


def compute(defs: list[dict], results: dict, loans: list[dict] | None = None,
            comparative_loans: list[dict] | None = None) -> list[dict]:
    """Every indicator for the run's current period and, where the run has one, its comparative period."""
    from datetime import date

    period = results["period"]
    months = period_months(date.fromisoformat(period["start"]), date.fromisoformat(period["end"]))
    cp = results.get("comparative_period")
    comp_months = period_months(date.fromisoformat(cp["start"]), date.fromisoformat(cp["end"])) if cp else None
    cur, comp = LineValues(results, "current"), LineValues(results, "comparative") if cp else None
    portfolio = next((s.get("portfolio") for s in results.get("schedules") or [] if s.get("portfolio")), None)
    prov = cur.sfp.get("LOAN_PROVISION")
    allowance = abs(d(prov["current"])) if prov and prov.get("current") is not None else None
    out = []
    for k in defs:
        base = {"code": k["code"], "label": k["label"], "group": k.get("group", "performance"),
                "status": k.get("status", "standard"), "definition": k.get("definition", ""),
                "higher_is_better": k.get("higher_is_better"), "unit": "%"}
        if k["kind"] == "ratio":
            now = ratio(k, cur, months)
            before = ratio(k, comp, comp_months) if comp else None
        else:
            now = portfolio_metric(k, loans, portfolio, allowance)
            before = (portfolio_metric(k, comparative_loans, None, None)
                      if comparative_loans and k["metric"] == "par" else None)
        row = {**base, **now, "comparative": before.get("value") if before else None}
        if row.get("value") is not None and row["comparative"] is not None:
            row["change_points"] = str(d(row["value"]) - d(row["comparative"]))
        out.append(row)
    return out


def by_code(rows: list[dict]) -> dict[str, dict]:
    return {r["code"]: r for r in rows}


__all__ = ["DEFAULT_KPIS", "HUNDRED", "compute", "default_kpis", "kpi_problems"]
