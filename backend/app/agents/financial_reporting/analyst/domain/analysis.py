"""Deterministic financial analysis of one reporting run (D-123): key figures, budget performance and
observations. Every figure comes from the run's stored results (the reporting engine) or from the imported
data passed in; every observation carries the evidence it rests on. No database, no AI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.agents.financial_reporting.analyst.domain.common import (
    HUNDRED,
    ZERO,
    d,
    m,
    money,
    pct1,
    period_kind,
    period_months,
)

# Report lines the analysis reads (codes of the default template). A customised template that renames them
# simply leaves those figures unavailable; nothing is guessed.
KEY_SFP = {"total_assets": "TOTAL_ASSETS", "total_liabilities": "TOTAL_LIABILITIES", "total_equity": "TOTAL_EQUITY",
           "member_deposits": "TOTAL_MEMBER_DEPOSITS", "institutional_capital": "TOTAL_INSTITUTIONAL_CAPITAL",
           "retained_earnings_reserves": "TOTAL_RETAINED_RESERVES", "share_capital": "SHARE_CAPITAL",
           "cash": "CASH", "receivables": "RECEIVABLES", "payables": "PAYABLES",
           "loan_provision": "LOAN_PROVISION", "borrowings": None}
KEY_SCI = {"interest_income": "INTEREST_INCOME", "interest_expense": "INTEREST_EXPENSE",
           "net_interest_income": "NET_INTEREST_INCOME", "total_operating_income": "TOTAL_OPERATING_INCOME",
           "fee_income": "FEE_INCOME", "impairment": "IMPAIRMENT", "personnel": "PERSONNEL",
           "administrative": "ADMINISTRATIVE", "operating_expenses": "OPERATING_EXPENSES",
           "operating_surplus": "OPERATING_SURPLUS", "net_surplus": "NET_SURPLUS"}
GROSS_LOANS = ("LOANS_CURRENT", "LOANS_NONCURRENT")
BORROWINGS = ("BORROWINGS_CURRENT", "BORROWINGS_NONCURRENT")
METRIC_LABELS = {
    "total_assets": "Total assets", "total_liabilities": "Total liabilities", "total_equity": "Total equity",
    "member_deposits": "Members' deposits and savings", "institutional_capital": "Institutional capital",
    "retained_earnings_reserves": "Retained earnings and reserves", "share_capital": "Share capital",
    "cash": "Cash and cash equivalents", "receivables": "Receivables", "payables": "Payables",
    "gross_loans": "Gross loans to members", "loan_provision": "Allowance for loan impairment",
    "borrowings": "Borrowings", "interest_income": "Interest income", "interest_expense": "Interest expense",
    "net_interest_income": "Net interest income", "total_operating_income": "Total operating income",
    "fee_income": "Fee and commission income", "impairment": "Impairment charge", "personnel": "Personnel costs",
    "administrative": "Administrative expenses", "operating_expenses": "Operating expenses",
    "operating_surplus": "Operating surplus", "net_surplus": "Net surplus", "total_income": "Total income",
    "total_expenditure": "Total expenditure", "net_operating_cash_flow": "Net cash from operating activities",
    "net_investing_cash_flow": "Net cash from investing activities",
    "net_financing_cash_flow": "Net cash from financing activities", "net_change_in_cash": "Net change in cash",
}


def _lines(results: dict, st: str) -> dict[str, dict]:
    return {ln["code"]: ln for ln in results["statements"][st]["lines"]}


def _sum(lines: dict, codes, col: str) -> Decimal | None:
    present = [lines[c] for c in codes if c in lines]
    if not present or any(ln.get(col) is None for ln in present):
        return None
    return sum((d(ln[col]) for ln in present), ZERO)


def key_figures(results: dict) -> dict:
    """Key figures for the current period (and comparative/opening where the run has them).
    Values are presentation-signed money strings: expenses are negative, as in the statement."""
    sfp, sci = _lines(results, "sfp"), _lines(results, "sci")
    out: dict[str, dict] = {}

    def put(key, cur, comp=None, opening=None, source=None):
        out[key] = {"label": METRIC_LABELS[key], "current": m(cur), "comparative": m(comp), "opening": m(opening),
                    "source": source}

    for key, code in KEY_SFP.items():
        if code and code in sfp:
            ln = sfp[code]
            put(key, d(ln.get("current")), d(ln.get("comparative")), d(ln.get("opening")), f"line:{code}")
    put("gross_loans", _sum(sfp, GROSS_LOANS, "current"), _sum(sfp, GROSS_LOANS, "comparative"),
        _sum(sfp, GROSS_LOANS, "opening"), "lines:" + "+".join(GROSS_LOANS))
    if any(c in sfp for c in BORROWINGS):
        put("borrowings", _sum(sfp, BORROWINGS, "current"), _sum(sfp, BORROWINGS, "comparative"),
            _sum(sfp, BORROWINGS, "opening"), "lines:" + "+".join(BORROWINGS))
    for key, code in KEY_SCI.items():
        if code in sci:
            ln = sci[code]
            put(key, d(ln.get("current")), d(ln.get("comparative")), source=f"line:{code}")
    # Total income and expenditure: income statement leaf lines by nature (mixed lines by sign).
    for col in ("current", "comparative"):
        inc = exp = ZERO
        seen = False
        for ln in results["statements"]["sci"]["lines"]:
            if ln["kind"] != "line" or ln.get(col) is None:
                continue
            seen = True
            v = d(ln[col])
            if ln.get("nature") == "income" or (ln.get("nature") == "mixed" and v > 0):
                inc += v
            else:
                exp += -v
        if seen:
            out.setdefault("total_income", {"label": "Total income", "source": "income statement lines (income)"})
            out.setdefault("total_expenditure", {"label": "Total expenditure",
                                                 "source": "income statement lines (expenses), as positive amounts"})
            out["total_income"][col] = m(inc)
            out["total_expenditure"][col] = m(exp)
    cf = results.get("cash_flow") or {}
    if cf.get("prepared"):
        for key, k in (("net_operating_cash_flow", "net_operating"), ("net_investing_cash_flow", "net_investing"),
                       ("net_financing_cash_flow", "net_financing"), ("net_change_in_cash", "net_change")):
            out[key] = {"label": METRIC_LABELS[key], "current": cf.get(k), "comparative": None, "opening": None,
                        "source": "statement of cash flows"}
    return out


def headline(results: dict) -> dict:
    """The run's period and data coverage, used in every analysis and report."""
    p = results["period"]
    start, end = date.fromisoformat(p["start"]), date.fromisoformat(p["end"])
    return {"period_start": p["start"], "period_end": p["end"], "period_kind": period_kind(start, end),
            "months": str(period_months(start, end)), "comparative_period": results.get("comparative_period"),
            "budget_period": results.get("budget_period"), "currency": results.get("currency")}


# --- budget ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Thresholds:
    movement_pct: Decimal = Decimal(10)
    budget_variance_pct: Decimal = Decimal(10)
    materiality: Decimal = ZERO
    cash_decline_pct: Decimal = Decimal(20)
    liquidity_min: Decimal = Decimal(15)
    capital_min: Decimal = Decimal(8)
    loan_to_deposit_max: Decimal = Decimal(100)
    par30_max: Decimal = Decimal(10)
    npl_max: Decimal = Decimal(5)
    cost_to_income_max: Decimal = Decimal(80)


def _material(v: Decimal, t: Thresholds) -> bool:
    return abs(v) >= t.materiality and v != 0


def budget_analysis(results: dict, t: Thresholds, annual: dict | None = None,
                    sfp_budget: dict | None = None) -> dict:
    """Budget against actual for the run's period, plus year-to-date and full-year figures when an annual
    budget is supplied (`annual`: {"period": {...}, "lines": {code: amount}, "months_elapsed": n,
    "fiscal_year_start": iso}) and balance-sheet budget movements when the budget has them (`sfp_budget`:
    {code: {"budget": movement, "actual": movement}}). Presentation signs throughout: a higher figure is
    favourable for income and expense lines alike (expenses are negative)."""
    if not results.get("budget_period"):
        return {"available": False, "reason": "The reporting run has no budget. Import a budget for the period and "
                                              "include it in the run."}
    lines = []
    for ln in results["statements"]["sci"]["lines"]:
        if ln["kind"] == "header" or ln.get("budget") is None or ln.get("current") is None:
            continue
        act, bud = d(ln["current"]), d(ln["budget"])
        var = act - bud
        vp = pct1(var, abs(bud)) if bud else None
        significant = _material(var, t) and (vp is None or abs(Decimal(vp)) >= t.budget_variance_pct)
        accounts = []
        for a in ln.get("accounts") or []:
            if a.get("budget") is None and a.get("current") is None:
                continue
            av, bv = d(a.get("current")) or ZERO, d(a.get("budget")) or ZERO
            accounts.append({"account_no": a["account_no"], "name": a.get("name"), "actual": m(av), "budget": m(bv),
                             "variance": m(av - bv)})
        accounts.sort(key=lambda x: -abs(d(x["variance"])))
        lines.append({"code": ln["code"], "label": ln["label"], "kind": ln["kind"], "nature": ln.get("nature"),
                      "actual": m(act), "budget": m(bud), "variance": m(var), "variance_pct": vp,
                      "favourable": var >= 0, "significant": significant, "accounts": accounts[:8]})
    leaf = [x for x in lines if x["kind"] == "line"]
    unfav = sorted([x for x in leaf if not x["favourable"] and x["significant"]], key=lambda x: d(x["variance"]))
    fav = sorted([x for x in leaf if x["favourable"] and x["significant"]], key=lambda x: -d(x["variance"]))
    by = {x["code"]: x for x in lines}
    totals = {k: by.get(c) for k, c in (("income", "TOTAL_OPERATING_INCOME"), ("expenses", "OPERATING_EXPENSES"),
                                         ("operating_surplus", "OPERATING_SURPLUS"), ("net_surplus", "NET_SURPLUS"))}
    out = {"available": True, "period": results["budget_period"], "lines": lines, "totals": totals,
           "unfavourable": [x["code"] for x in unfav], "favourable": [x["code"] for x in fav],
           "threshold_pct": str(t.budget_variance_pct), "full_year": None, "balance_sheet": None}
    if annual:
        out["full_year"] = full_year(results, annual)
    if sfp_budget:
        rows = []
        for code, v in sfp_budget.items():
            b, a = d(v.get("budget")), d(v.get("actual"))
            rows.append({"code": code, "label": v.get("label", code), "budget_movement": m(b), "actual_movement": m(a),
                         "difference": m(a - b) if a is not None and b is not None else None})
        out["balance_sheet"] = rows
    return out


def full_year(results: dict, annual: dict) -> dict:
    """Year to date against the full-year budget, with a straight-line projection to the year end.
    Year to date is the run's ytd column: closing balances of income and expense accounts, which equal the
    year's activity when the accounting system closes them at the year end."""
    sci = _lines(results, "sci")
    months = Decimal(str(annual["months_elapsed"]))
    rows = []
    for code, bud in annual["lines"].items():
        ln = sci.get(code)
        if ln is None or ln.get("ytd") is None:
            continue
        ytd, b = d(ln["ytd"]), d(bud)
        projected = ytd / months * 12 if months else None
        rows.append({"code": code, "label": ln["label"], "kind": ln["kind"], "ytd_actual": m(ytd),
                     "annual_budget": m(b), "utilisation_pct": pct1(abs(ytd), abs(b)) if b else None,
                     "projected_year_end": m(projected),
                     "projected_variance": m(projected - b) if projected is not None else None,
                     "on_track": (projected - b) >= 0 if projected is not None else None})
    surplus = next((r for r in rows if r["code"] == "NET_SURPLUS"), None)
    return {"budget_period": annual["period"], "fiscal_year_start": annual["fiscal_year_start"],
            "months_elapsed": str(months), "lines": rows,
            "method": "Straight-line projection: year-to-date actual divided by months elapsed, times 12. It is a "
                      "projection, not a forecast with assumptions.",
            "surplus_target": surplus}


# --- observations ------------------------------------------------------------------------------------------------
@dataclass
class Obs:
    key: str
    category: str          # performance | liquidity | budget | portfolio | capital | data_quality | forecast
    direction: str         # risk | positive | info
    severity: str          # high | medium | low
    title: str
    detail: str
    evidence: list = field(default_factory=list)
    refs: list = field(default_factory=list)
    actions: list = field(default_factory=list)

    def out(self) -> dict:
        return {"key": self.key, "category": self.category, "direction": self.direction, "severity": self.severity,
                "title": self.title, "detail": self.detail, "evidence": self.evidence, "refs": self.refs,
                "actions": self.actions}


def _ev(label: str, value, source: str, unit: str = "money") -> dict:
    return {"label": label, "value": value, "source": source, "unit": unit}


def _change(cur: Decimal | None, base: Decimal | None) -> tuple[Decimal | None, Decimal | None]:
    if cur is None or base is None:
        return None, None
    ch = cur - base
    return ch, (ch / abs(base) * HUNDRED).quantize(Decimal("0.1")) if base else None


def observations(results: dict, figures: dict, kpis: list[dict], budget: dict, t: Thresholds,
                 exception_counts: dict | None = None, forecast: dict | None = None) -> list[dict]:
    """Rule-based observations. Comparisons use the run's comparative period; balance movements within the
    period use opening and closing balances. Rules only fire on figures that exist."""
    cur = results.get("currency") or ""
    obs: list[Obs] = []
    comp = results.get("comparative_period")
    cmp_label = f"the comparative period ({comp['start']} to {comp['end']})" if comp else None
    k = {r["code"]: r for r in kpis}

    def fig(key):
        f = figures.get(key) or {}
        return d(f.get("current")), d(f.get("comparative")), d(f.get("opening"))

    # Income and surplus against the comparative period.
    if comp:
        for key, label, code in (("total_operating_income", "Total operating income", "TOTAL_OPERATING_INCOME"),
                                 ("interest_income", "Interest income", "INTEREST_INCOME"),
                                 ("net_interest_income", "Net interest income", "NET_INTEREST_INCOME")):
            c, p, _ = fig(key)
            ch, cp = _change(c, p)
            if ch is None or cp is None or not _material(ch, t):
                continue
            if cp <= -t.movement_pct:
                obs.append(Obs(f"income_decline:{code}", "performance", "risk",
                               "high" if cp <= -2 * t.movement_pct else "medium", f"{label} declined",
                               f"{label} was {money(c, cur)}, {abs(cp)}% lower than {money(p, cur)} in {cmp_label}.",
                               [_ev(label, m(c), f"line:{code}"), _ev("Comparative", m(p), f"line:{code}:comparative"),
                                _ev("Change %", str(cp), "calculated", "percent")], [code],
                               ["Review the accounts that drive the decline (loan book, rates, fee volumes)"]))
            elif cp >= t.movement_pct:
                obs.append(Obs(f"income_growth:{code}", "performance", "positive", "low", f"{label} grew",
                               f"{label} was {money(c, cur)}, {cp}% higher than {money(p, cur)} in {cmp_label}.",
                               [_ev(label, m(c), f"line:{code}"), _ev("Comparative", m(p), f"line:{code}:comparative"),
                                _ev("Change %", str(cp), "calculated", "percent")], [code]))
        for key, label, code in (("operating_expenses", "Operating expenses", "OPERATING_EXPENSES"),
                                 ("personnel", "Personnel costs", "PERSONNEL"),
                                 ("administrative", "Administrative expenses", "ADMINISTRATIVE"),
                                 ("interest_expense", "Interest expense", "INTEREST_EXPENSE"),
                                 ("impairment", "Impairment charge", "IMPAIRMENT")):
            c, p, _ = fig(key)
            if c is None or p is None:
                continue
            ch, cp = _change(abs(c), abs(p))  # expenses compared by size
            if ch is None or cp is None or not _material(ch, t):
                continue
            if cp >= t.movement_pct:
                obs.append(Obs(f"expense_increase:{code}", "performance", "risk",
                               "high" if cp >= 2 * t.movement_pct else "medium", f"{label} increased",
                               f"{label} amounted to {money(abs(c), cur)}, {cp}% more than {money(abs(p), cur)} in "
                               f"{cmp_label}.",
                               [_ev(label, m(abs(c)), f"line:{code}"),
                                _ev("Comparative", m(abs(p)), f"line:{code}:comparative"),
                                _ev("Change %", str(cp), "calculated", "percent")], [code],
                               ["Identify the accounts behind the increase and whether it is recurring"]))
            elif cp <= -t.movement_pct:
                obs.append(Obs(f"expense_decrease:{code}", "performance", "positive", "low", f"{label} decreased",
                               f"{label} amounted to {money(abs(c), cur)}, {abs(cp)}% less than {money(abs(p), cur)} in "
                               f"{cmp_label}.", [_ev(label, m(abs(c)), f"line:{code}"),
                                                 _ev("Comparative", m(abs(p)), f"line:{code}:comparative")], [code]))
        c, p, _ = fig("net_surplus")
        ch, cp = _change(c, p)
        if ch is not None and _material(ch, t) and p is not None and p > 0 and cp is not None \
                and cp <= -t.movement_pct and c is not None and c >= 0:
            obs.append(Obs("surplus_decline", "performance", "risk", "medium", "Net surplus fell",
                           f"Net surplus was {money(c, cur)} against {money(p, cur)} in {cmp_label} ({cp}%).",
                           [_ev("Net surplus", m(c), "line:NET_SURPLUS"),
                            _ev("Comparative", m(p), "line:NET_SURPLUS:comparative")], ["NET_SURPLUS"]))
    c, _, _ = fig("net_surplus")
    if c is not None and c < 0:
        obs.append(Obs("deficit", "performance", "risk", "high", "The period shows a deficit",
                       f"The net result for the period is a deficit of {money(c, cur)}.",
                       [_ev("Net surplus/(deficit)", m(c), "line:NET_SURPLUS")], ["NET_SURPLUS"],
                       ["Review income shortfalls and cost overruns against the budget"]))

    # Balance movements within the period.
    for key, label, code, up_good in (("member_deposits", "Members' deposits and savings", "TOTAL_MEMBER_DEPOSITS", True),
                                      ("gross_loans", "Gross loans to members", "LOANS", True)):
        c, _, o = fig(key)
        ch, cp = _change(c, o)
        if ch is None or cp is None or not _material(ch, t) or abs(cp) < Decimal("1.0"):
            continue
        grew = ch > 0
        obs.append(Obs(f"{'growth' if grew else 'decline'}:{key}", "liquidity" if key == "member_deposits" else
                       "performance", "positive" if grew == up_good else "risk",
                       "low" if grew == up_good else "medium", f"{label} {'grew' if grew else 'declined'}",
                       f"{label} moved from {money(o, cur)} to {money(c, cur)} during the period ({cp:+}%).",
                       [_ev(label, m(c), figures[key]["source"]), _ev("At the start of the period", m(o),
                                                                      figures[key]["source"] + ":opening")],
                       [code] if code != "LOANS" else list(GROSS_LOANS)))
    c, _, o = fig("cash")
    ch, cp = _change(c, o)
    if ch is not None and cp is not None and cp <= -t.cash_decline_pct and _material(ch, t):
        cf = results.get("cash_flow") or {}
        drivers = []
        if cf.get("prepared"):
            items = [i for s in ("operating", "investing", "financing") for i in cf.get(s) or []
                     if i.get("kind") != "start" and d(i.get("amount")) and d(i["amount"]) < 0]
            items.sort(key=lambda i: d(i["amount"]))
            drivers = [f"{i['label']} ({money(i['amount'], cur)})" for i in items[:3]]
        obs.append(Obs("cash_decline", "liquidity", "risk", "high" if cp <= -2 * t.cash_decline_pct else "medium",
                       "Cash balances declined",
                       f"Cash and cash equivalents fell from {money(o, cur)} to {money(c, cur)} ({cp}%)."
                       + (f" Largest outflows: {'; '.join(drivers)}." if drivers else ""),
                       [_ev("Cash at the end of the period", m(c), "line:CASH"),
                        _ev("Cash at the start of the period", m(o), "line:CASH:opening"),
                        _ev("Change %", str(cp), "calculated", "percent")], ["CASH"],
                       ["Check that planned disbursements and payments can be funded"]))
    cfo = d((results.get("cash_flow") or {}).get("net_operating"))
    if cfo is not None and cfo < 0 and _material(cfo, t):
        obs.append(Obs("negative_operating_cash_flow", "liquidity", "risk", "medium",
                       "Operating activities used cash",
                       f"Net cash from operating activities was {money(cfo, cur)} for the period.",
                       [_ev("Net cash from operating activities", m(cfo), "statement of cash flows")], [],
                       ["Look at loan disbursements against repayments and deposit inflows"]))

    # Indicators against thresholds (configurable; regulatory ones are unverified).
    def kpi(code):
        r = k.get(code) or {}
        return d(r.get("value")), d(r.get("comparative")), r

    v, _, r = kpi("liquidity")
    if v is not None and v < t.liquidity_min:
        obs.append(Obs("liquidity_below_minimum", "liquidity", "risk", "high", "Liquidity below the configured minimum",
                       f"The liquidity ratio is {v}%, below the configured minimum of {t.liquidity_min}%.",
                       [_ev(r["label"], str(v), "kpi:liquidity", "percent"),
                        _ev("Configured minimum", str(t.liquidity_min), "setting", "percent")], ["liquidity"],
                       ["Confirm the definition against the current SASRA requirement",
                        "Plan funding for upcoming disbursements and withdrawals"]))
    v, _, r = kpi("institutional_capital_to_assets")
    if v is not None and v < t.capital_min:
        obs.append(Obs("capital_below_minimum", "capital", "risk", "high",
                       "Institutional capital below the configured minimum",
                       f"Institutional capital is {v}% of total assets, below the configured minimum of {t.capital_min}%.",
                       [_ev(r["label"], str(v), "kpi:institutional_capital_to_assets", "percent"),
                        _ev("Configured minimum", str(t.capital_min), "setting", "percent")],
                       ["institutional_capital_to_assets"],
                       ["Confirm the definition against the current SASRA requirement",
                        "Consider transfers to the statutory reserve and retention of surpluses"]))
    v, _, r = kpi("loan_to_deposit")
    if v is not None and v > t.loan_to_deposit_max:
        obs.append(Obs("loan_to_deposit_high", "liquidity", "risk", "medium", "Loans exceed the deposit base",
                       f"Gross loans are {v}% of members' deposits and savings (configured maximum "
                       f"{t.loan_to_deposit_max}%).", [_ev(r["label"], str(v), "kpi:loan_to_deposit", "percent")],
                       ["loan_to_deposit"]))
    v, _, r = kpi("cost_to_income")
    if v is not None and v > t.cost_to_income_max:
        obs.append(Obs("cost_to_income_high", "performance", "risk", "medium", "Operating costs absorb most income",
                       f"Operating expenses are {v}% of total operating income (configured maximum "
                       f"{t.cost_to_income_max}%).", [_ev(r["label"], str(v), "kpi:cost_to_income", "percent")],
                       ["cost_to_income"], ["Review the largest cost lines against the budget"]))
    for code, limit, label in (("par30", t.par30_max, "PAR 30"), ("npl_ratio", t.npl_max, "Non-performing loans")):
        v, pv, r = kpi(code)
        if v is not None and v > limit:
            obs.append(Obs(f"portfolio_quality:{code}", "portfolio", "risk", "high" if v > 2 * limit else "medium",
                           f"{label} above the configured limit",
                           f"{r['label']} is {v}% (configured limit {limit}%)."
                           + (f" It was {pv}% in the comparative period." if pv is not None else ""),
                           [_ev(r["label"], str(v), f"kpi:{code}", "percent"),
                            _ev("Configured limit", str(limit), "setting", "percent")], [code],
                           ["Review the largest loans in arrears and the collection plan",
                            "Check that provisioning reflects the arrears"]))

    # Budget.
    if budget.get("available"):
        by = {x["code"]: x for x in budget["lines"]}
        for code in budget["unfavourable"][:6]:
            x = by[code]
            top = ", ".join(f"{a['account_no']} {a['name'] or ''}".strip() for a in x["accounts"][:2]
                            if d(a["variance"]) < 0)
            worse = "above" if x["nature"] == "expense" else "below"
            obs.append(Obs(f"budget_unfavourable:{code}", "budget", "risk",
                           "high" if x["variance_pct"] and abs(Decimal(x["variance_pct"])) >= 2 * t.budget_variance_pct
                           else "medium", f"{x['label']} {worse} budget",
                           f"{x['label']}: actual {money(x['actual'], cur)} against a budget of {money(x['budget'], cur)} "
                           f"(variance {money(x['variance'], cur)}"
                           + (f", {x['variance_pct']}%" if x["variance_pct"] else "") + ")."
                           + (f" Largest contributing accounts: {top}." if top else ""),
                           [_ev("Actual", x["actual"], f"line:{code}"), _ev("Budget", x["budget"], f"line:{code}:budget"),
                            _ev("Variance", x["variance"], "calculated")], [code] + [a["account_no"] for a in
                                                                                    x["accounts"][:2]],
                           ["Ask the budget holder to explain the variance and whether it will continue"]))
        s = budget["totals"].get("net_surplus")
        if s and not s["favourable"] and _material(d(s["variance"]), t):
            obs.append(Obs("budget_surplus_shortfall", "budget", "risk", "medium", "Net surplus below budget",
                           f"Net surplus of {money(s['actual'], cur)} is below the budget of {money(s['budget'], cur)}.",
                           [_ev("Actual", s["actual"], "line:NET_SURPLUS"), _ev("Budget", s["budget"],
                                                                                "line:NET_SURPLUS:budget")],
                           ["NET_SURPLUS"]))
        elif s and s["favourable"] and _material(d(s["variance"]), t):
            obs.append(Obs("budget_surplus_ahead", "budget", "positive", "low", "Net surplus ahead of budget",
                           f"Net surplus of {money(s['actual'], cur)} is ahead of the budget of "
                           f"{money(s['budget'], cur)}.", [_ev("Actual", s["actual"], "line:NET_SURPLUS"),
                                                           _ev("Budget", s["budget"], "line:NET_SURPLUS:budget")],
                           ["NET_SURPLUS"]))
        fy = budget.get("full_year") or {}
        tgt = fy.get("surplus_target")
        if tgt and tgt.get("on_track") is False:
            obs.append(Obs("annual_surplus_at_risk", "budget", "risk", "medium", "Annual surplus target at risk",
                           f"At the year-to-date rate, net surplus for the year would be about "
                           f"{money(tgt['projected_year_end'], cur)} against an annual budget of "
                           f"{money(tgt['annual_budget'], cur)} (straight-line projection).",
                           [_ev("Year to date", tgt["ytd_actual"], "line:NET_SURPLUS:ytd"),
                            _ev("Annual budget", tgt["annual_budget"], "annual budget"),
                            _ev("Projected year end", tgt["projected_year_end"], "straight-line projection")],
                           ["NET_SURPLUS"]))

    # Data quality.
    ec = exception_counts or {}
    if ec.get("high"):
        obs.append(Obs("data_quality:high_exceptions", "data_quality", "info", "high",
                       "Figures are preliminary",
                       f"The reporting run has {ec['high']} high-severity validation exception(s). Analysis based on "
                       "these figures should be treated as preliminary.",
                       [_ev("High-severity exceptions", ec["high"], "reporting run", "count")], [],
                       ["Resolve the exceptions in the Validation Centre and generate a new run"]))

    # Forecast (base scenario of the forecast attached to monitoring).
    if forecast and forecast.get("min_cash") is not None:
        mc = d(forecast["min_cash"])
        if mc < 0:
            obs.append(Obs("forecast_cash_shortfall", "forecast", "risk", "high", "Projected cash shortfall",
                           f"In the {forecast['scenario']} scenario of forecast {forecast['name']}, projected cash "
                           f"falls to {money(mc, cur)} by {forecast['min_cash_period']}. This is a projection based "
                           "on the forecast's assumptions.",
                           [_ev("Lowest projected cash", m(mc), f"forecast:{forecast['id']}")], [],
                           ["Review the forecast assumptions and plan funding"]))
    order = {"high": 0, "medium": 1, "low": 2}
    obs.sort(key=lambda o: (o.direction == "positive", order[o.severity], o.key))
    return [o.out() for o in obs]


__all__ = ["Thresholds", "budget_analysis", "headline", "key_figures", "observations"]
