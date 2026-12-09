"""Light integrity checks on Claude's result (D-116).

They do not redo the analysis. They test what can be tested mechanically:

- traceability: actual key metrics and actual model lines equal the sum of the accounts they cite;
- arithmetic: ratios, budget variances, cash forecast roll-forwards, model totals;
- statement links: balance sheet equality, cash flow identities, closing cash = balance sheet cash, opening cash
  continuity, retained earnings roll-forward, no balancing figures;
- completeness: the parts the loaded skills require are present; executive summary; limitations when data is
  missing.

Each finding: {code, severity: error|warning, message, where}. Errors go back to Claude once for revision; any
that remain mark the run "completed with issues" and are shown with the result.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

MONEY_TOL = Decimal("1.00")
PCT_TOL = Decimal("0.05")          # percentage points
PLUG = re.compile(r"\b(plug|balancing (figure|item|amount)|suspense|other \(balancing\)|rounding difference)\b", re.IGNORECASE)

OUTPUT_PARTS = {
    "key_metrics": lambda r: bool(r.get("key_metrics")),
    "ratios": lambda r: bool(r.get("ratios")),
    "budget_variances": lambda r: bool(r.get("budget_variances")),
    "cash_forecast": lambda r: bool((r.get("cash_forecast") or {}).get("scenarios")),
    "model": lambda r: bool((r.get("model") or {}).get("periods")),
    "recommendations": lambda r: bool(r.get("recommendations")),
    "risks": lambda r: bool(r.get("risks")),
    "assumptions": lambda r: bool(r.get("assumptions")),
}
_OUTPUT_DATA_NEEDS = {"budget_variances": "budget", "model": "trial_balance", "cash_forecast": "trial_balance"}


def D(v) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _fmt(d: Decimal | None) -> str:
    return "n/a" if d is None else f"{d:,.2f}"


class Checker:
    def __init__(self, facts: dict, required_outputs: set[str]):
        self.facts = facts
        self.required = required_outputs
        self.findings: list[dict] = []
        tb = facts.get("trial_balance") or {}
        self.tb = {r[0]: r for r in tb.get("rows", [])}
        self.available = set(facts.get("data_available") or [])

    def add(self, code: str, message: str, where: str, severity: str = "error") -> None:
        self.findings.append({"code": code, "severity": severity, "message": message, "where": where})

    # -- traceability ---------------------------------------------------------------------------------------------
    def account_sum(self, accounts: list[str], measure: str) -> tuple[Decimal | None, list[str]]:
        total, unknown = Decimal(0), []
        col = {"opening": 1, "closing": 4}.get(measure)
        for a in accounts:
            row = self.tb.get(str(a))
            if row is None:
                unknown.append(str(a))
                continue
            if measure == "movement":
                v = (D(row[2]) or 0) - (D(row[3]) or 0)
            else:
                v = D(row[col])
                if v is None:
                    return None, unknown
            total += v
        return total, unknown

    def traceable(self, value, accounts: list[str], measure: str, where: str) -> None:
        v = D(value)
        if v is None or not accounts or measure not in ("opening", "closing", "movement") or not self.tb:
            return
        total, unknown = self.account_sum(accounts, measure)
        if unknown:
            self.add("unknown_account", f"Account(s) {', '.join(unknown[:5])} are not in the trial balance.", where)
            return
        if total is None:
            self.add("missing_balance", f"The {measure} balance of a cited account is missing in the data.", where,
                     "warning")
            return
        if abs(abs(v) - abs(total)) > MONEY_TOL:
            self.add("not_traceable", f"Value {_fmt(v)} differs from the {measure} sum of the cited accounts "
                                      f"({_fmt(total)}).", where)

    # -- checks --------------------------------------------------------------------------------------------------
    def run(self, r: dict) -> list[dict]:
        self.findings = []
        for i, m in enumerate(r.get("key_metrics") or []):
            if m.get("basis") == "actual":
                self.traceable(m.get("value"), m.get("source_accounts") or [], m.get("measure") or "",
                               f"key metric '{m.get('name')}'")
        for x in r.get("ratios") or []:
            self.ratio(x)
        for x in r.get("budget_variances") or []:
            self.variance(x)
        if r.get("cash_forecast"):
            self.cash(r["cash_forecast"])
        if r.get("model"):
            self.model(r["model"])
        self.completeness(r)
        return self.findings

    def ratio(self, x: dict) -> None:
        where = f"ratio '{x.get('name')}'"
        v, n, d = D(x.get("value")), D(x.get("numerator")), D(x.get("denominator"))
        if not x.get("available", True) or v is None:
            return
        if n is None or d is None:
            self.add("ratio_inputs", "Numerator and denominator are needed to check the ratio.", where, "warning")
            return
        if d == 0:
            self.add("ratio_zero", "The denominator is zero.", where)
            return
        expected = n / d * (100 if x.get("unit", "%") == "%" else 1)
        tol = PCT_TOL if x.get("unit", "%") == "%" else Decimal("0.005")
        if abs(expected - v) > max(tol, abs(expected) * Decimal("0.001")):
            self.add("ratio_arithmetic", f"{_fmt(n)} / {_fmt(d)} gives {expected:.2f}, not {v}.", where)

    def variance(self, x: dict) -> None:
        where = f"budget variance '{x.get('line')}'"
        a, b, v, p = D(x.get("actual")), D(x.get("budget")), D(x.get("variance")), D(x.get("variance_pct"))
        if a is None or b is None or v is None:
            return
        if abs((a - b) - v) > MONEY_TOL:
            self.add("variance_arithmetic", f"actual - budget = {_fmt(a - b)}, not {_fmt(v)}.", where)
        if p is not None and b != 0:
            exp = (a - b) / abs(b) * 100
            if abs(exp - p) > Decimal("0.1"):
                self.add("variance_pct", f"variance % should be {exp:.2f}, not {p}.", where)

    def cash(self, cf: dict) -> None:
        for sc in cf.get("scenarios") or []:
            prev = None
            name = sc.get("scenario") or "base"
            for p in sc.get("periods") or []:
                where = f"cash forecast {name} {p.get('label')}"
                o, i, out, c = (D(p.get(k)) for k in ("opening", "inflows", "outflows", "closing"))
                if None not in (o, i, out, c) and abs(o + i - out - c) > MONEY_TOL:
                    self.add("cash_rollforward", f"opening {_fmt(o)} + inflows {_fmt(i)} - outflows {_fmt(out)} = "
                                                 f"{_fmt(o + i - out)}, not closing {_fmt(c)}.", where)
                for k, total in (("inflow_lines", i), ("outflow_lines", out)):
                    lines = [D(v) for v in (p.get(k) or {}).values()]
                    if lines and None not in lines and total is not None and abs(sum(lines) - total) > MONEY_TOL:
                        self.add("cash_lines", f"{k.replace('_', ' ')} add up to {_fmt(sum(lines))}, not "
                                               f"{_fmt(total)}.", where)
                if prev is not None and o is not None and abs(prev - o) > MONEY_TOL:
                    self.add("cash_continuity", f"opens at {_fmt(o)} but the previous period closed at {_fmt(prev)}.",
                             where)
                prev = c

    def _series(self, vals, n: int, where: str) -> list[Decimal | None] | None:
        vals = list(vals or [])
        if len(vals) != n:
            if vals:
                self.add("model_shape", f"has {len(vals)} values for {n} periods.", where)
            return None
        return [D(v) for v in vals]

    def _block(self, lines: list[dict], n: int, block: str, periods: list[dict]) -> list[Decimal | None] | None:
        """Checks totals inside a block; returns the sum of its `line` items per period."""
        running = [Decimal(0)] * n
        ok = [True] * n
        for ln in lines:
            where = f"{block} line '{ln.get('label')}'"
            if PLUG.search(ln.get("label") or ""):
                self.add("balancing_figure", "Balancing figures are not allowed; find and fix the cause.", where)
            vals = self._series(ln.get("values"), n, where)
            if vals is None:
                ok = [False] * n
                continue
            if ln.get("kind") == "total":
                for t in range(n):
                    if ok[t] and vals[t] is not None and abs(vals[t] - running[t]) > MONEY_TOL:
                        self.add("model_total", f"{periods[t].get('label')}: total {_fmt(vals[t])} differs from the "
                                                f"sum of the lines above ({_fmt(running[t])}).", where)
            else:
                for t in range(n):
                    if vals[t] is None:
                        ok[t] = False
                    else:
                        running[t] += vals[t]
                # actual lines trace to the trial balance (latest actual period = the current dataset)
                if ln.get("source_accounts") and periods:
                    last_actual = max((t for t, p in enumerate(periods) if p.get("kind") == "actual"), default=None)
                    period_end = (self.facts.get("period") or {}).get("end")
                    if last_actual is not None and period_end and periods[last_actual].get("end") == period_end:
                        measure = "movement" if block == "income statement" else "closing"
                        self.traceable(vals[last_actual], ln["source_accounts"], measure,
                                       f"{where} ({periods[last_actual].get('label')})")
        return [running[t] if ok[t] else None for t in range(n)]

    def model(self, m: dict) -> None:
        periods = m.get("periods") or []
        n = len(periods)
        if not n:
            self.add("model_shape", "The model has no periods.", "model")
            return
        self._block(m.get("income_statement") or [], n, "income statement", periods)
        fp = m.get("financial_position") or {}
        sums = {}
        for part in ("assets", "liabilities", "equity"):
            sums[part] = self._block(fp.get(part) or [], n, part, periods)
        totals = {k: self._series(fp.get(f"total_{k}"), n, f"total {k}") for k in ("assets", "liabilities", "equity")}
        for k, tot in totals.items():
            if tot and sums[k]:
                for t in range(n):
                    if None not in (tot[t], sums[k][t]) and abs(tot[t] - sums[k][t]) > MONEY_TOL:
                        self.add("model_total", f"{periods[t].get('label')}: total {k} {_fmt(tot[t])} is not the "
                                                f"sum of its lines ({_fmt(sums[k][t])}).", f"financial position {k}")
        ta, tl, te = totals["assets"], totals["liabilities"], totals["equity"]
        if ta and tl and te:
            for t in range(n):
                if None not in (ta[t], tl[t], te[t]) and abs(ta[t] - tl[t] - te[t]) > MONEY_TOL:
                    self.add("balance_sheet", f"{periods[t].get('label')}: total assets {_fmt(ta[t])} differ from "
                                              f"liabilities + equity {_fmt(tl[t] + te[t])} by {_fmt(ta[t] - tl[t] - te[t])}.",
                             "statement of financial position")
        cf = m.get("cash_flow") or {}
        has_cf = any(cf.get(k) for k in ("operating", "investing", "financing", "closing_cash"))
        if has_cf:
            nets = {}
            for part in ("operating", "investing", "financing"):
                s = self._block(cf.get(part) or [], n, f"{part} cash flows", periods)
                nets[part] = self._series(cf.get(f"net_{part}"), n, f"net {part} cash flow")
                if nets[part] and s:
                    for t in range(n):
                        if None not in (nets[part][t], s[t]) and abs(nets[part][t] - s[t]) > MONEY_TOL and cf.get(part):
                            self.add("cash_flow_total", f"{periods[t].get('label')}: net {part} {_fmt(nets[part][t])} is "
                                                        f"not the sum of its lines ({_fmt(s[t])}).", f"{part} cash flows")
            nc = self._series(cf.get("net_change"), n, "net change in cash")
            oc = self._series(cf.get("opening_cash"), n, "opening cash")
            cc = self._series(cf.get("closing_cash"), n, "closing cash")
            for t in range(n):
                label = periods[t].get("label")
                if nc and all(nets.get(p) for p in nets):
                    parts = [nets[p][t] for p in nets]
                    if None not in parts and nc[t] is not None and abs(sum(parts) - nc[t]) > MONEY_TOL:
                        self.add("cash_flow_identity", f"{label}: operating + investing + financing = "
                                                       f"{_fmt(sum(parts))}, not the net change {_fmt(nc[t])}.",
                                 "cash flow statement")
                if nc and oc and cc and None not in (nc[t], oc[t], cc[t]) and abs(oc[t] + nc[t] - cc[t]) > MONEY_TOL:
                    self.add("cash_flow_identity", f"{label}: opening {_fmt(oc[t])} + net change {_fmt(nc[t])} is not "
                                                   f"closing {_fmt(cc[t])}.", "cash flow statement")
                if t and oc and cc and None not in (oc[t], cc[t - 1]) and abs(oc[t] - cc[t - 1]) > MONEY_TOL:
                    self.add("cash_continuity", f"{label}: opening cash {_fmt(oc[t])} differs from the previous "
                                                f"closing cash {_fmt(cc[t - 1])}.", "cash flow statement")
            bs_cash = self._series((m.get("links") or {}).get("cash_balance_sheet"), n, "links cash_balance_sheet")
            if cc and bs_cash:
                for t in range(n):
                    if None not in (cc[t], bs_cash[t]) and abs(cc[t] - bs_cash[t]) > MONEY_TOL:
                        self.add("cash_link", f"{periods[t].get('label')}: cash flow closing cash {_fmt(cc[t])} differs "
                                              f"from cash in the financial position {_fmt(bs_cash[t])}.", "statement links")
            elif cc and not bs_cash:
                self.add("cash_link", "links.cash_balance_sheet is missing, so closing cash cannot be linked.",
                         "statement links")
        links = m.get("links") or {}
        re_, ns, dv = (self._series(links.get(k), n, f"links {k}")
                       for k in ("retained_earnings", "net_surplus", "dividends"))
        if re_ and ns:
            for t in range(1, n):
                if periods[t].get("kind") != "projected":
                    continue
                div = dv[t] if dv and dv[t] is not None else Decimal(0)
                if None not in (re_[t], re_[t - 1], ns[t]) and abs(re_[t - 1] + ns[t] - div - re_[t]) > MONEY_TOL:
                    self.add("retained_earnings", f"{periods[t].get('label')}: retained earnings should be "
                                                  f"{_fmt(re_[t - 1] + ns[t] - div)} (previous + net surplus - dividends), "
                                                  f"not {_fmt(re_[t])}. Explain any transfer in a schedule and the links.",
                             "statement links", "warning")

    def completeness(self, r: dict) -> None:
        if not (r.get("executive_summary") or "").strip():
            self.add("incomplete", "The executive summary is empty.", "executive summary")
        for part in sorted(self.required):
            check = OUTPUT_PARTS.get(part)
            if check is None or check(r):
                continue
            need = _OUTPUT_DATA_NEEDS.get(part)
            if need and need not in self.available:
                continue  # cannot be produced without its data; limitations must say so
            self.add("incomplete", f"The loaded skills require '{part}', which is empty.", part)
        if self.facts.get("data_missing") and not r.get("limitations"):
            self.add("incomplete", "Some data is missing (" + ", ".join(self.facts["data_missing"]) +
                     ") but no limitations are stated.", "limitations")


def check_result(result: dict, facts: dict, required_outputs: set[str]) -> list[dict]:
    return Checker(facts, required_outputs).run(result)
