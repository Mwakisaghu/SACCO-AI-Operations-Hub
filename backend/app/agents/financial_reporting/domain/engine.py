"""Financial statements engine: deterministic, Decimal only, no database and no AI.

Input: account balances (signed debit-positive) for the current period and optionally a comparative
period and a budget, the account mappings in force at each period end, the chart of accounts, the
reporting template, and optionally a fixed asset register and a loan portfolio. Output: the trial
balance, the four statements, supporting schedules, variance analysis, indicators, segment analysis
and the validation exceptions. Nothing is ever adjusted to make a statement balance: differences are
reported (D-102).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.agents.financial_reporting.domain import checks as ck
from app.agents.financial_reporting.domain.template import (
    EQUITY_COLUMN_LABELS,
    SCI,
    SFP,
    all_lines,
    leaves,
)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
DIMENSIONS = ("branch", "department", "cost_centre", "dimension_1", "dimension_2")
DIMENSION_LABELS = {"branch": "Branch", "department": "Department", "cost_centre": "Cost centre",
                    "dimension_1": "Global dimension 1", "dimension_2": "Global dimension 2"}
SEGMENT_TOTALS = ("TOTAL_OPERATING_INCOME", "OPERATING_EXPENSES", "OPERATING_SURPLUS", "NET_SURPLUS")
MAX_SEGMENTS = 30
MAX_TOP_MOVEMENTS = 15


# --- inputs ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Balance:
    id: str
    account_no: str
    account_name: str | None
    opening: Decimal | None
    debit: Decimal
    credit: Decimal
    closing: Decimal | None
    dims: dict = field(default_factory=dict)
    row: int | None = None


@dataclass(frozen=True)
class DatasetInput:
    id: str
    label: str
    kind: str
    source: str
    period_start: date
    period_end: date
    has_opening: bool
    has_movements: bool
    has_closing: bool
    balances: tuple[Balance, ...]
    dimensions: tuple[str, ...] = ()


@dataclass(frozen=True)
class AccountInfo:
    account_no: str
    name: str
    nature: str | None = None
    income_balance: str | None = None
    account_type: str = "posting"
    blocked: bool = False


@dataclass(frozen=True)
class MapEntry:
    line_code: str
    status: str = "confirmed"
    confidence: str | None = None


@dataclass(frozen=True)
class AssetInput:
    id: str
    label: str
    period_start: date
    period_end: date
    assets: tuple[dict, ...]


@dataclass(frozen=True)
class PortfolioInput:
    id: str
    label: str
    as_at: date
    loans: tuple[dict, ...]


@dataclass(frozen=True)
class Settings:
    tolerance: Decimal = ZERO
    materiality: Decimal = ZERO
    significant_percent: Decimal = Decimal(20)


@dataclass(frozen=True)
class EngineInput:
    template: dict
    currency: str
    current: DatasetInput
    mapping: dict[str, MapEntry]
    accounts: dict[str, AccountInfo] = field(default_factory=dict)
    comparative: DatasetInput | None = None
    comparative_mapping: dict[str, MapEntry] | None = None
    budget: DatasetInput | None = None
    assets: AssetInput | None = None
    portfolio: PortfolioInput | None = None
    filters: dict = field(default_factory=dict)
    settings: Settings = field(default_factory=Settings)


# --- small helpers ------------------------------------------------------------------------------------------
def m(v: Decimal | None) -> str | None:
    return None if v is None else str(v.quantize(CENT, ROUND_HALF_UP))


def pct(num: Decimal, den: Decimal) -> Decimal:
    return (num / den * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)


def change_pct(cur: Decimal | None, base: Decimal | None) -> tuple[str | None, str | None]:
    """Percentage change in size. None with a reason when it would mislead (D-108)."""
    if cur is None or base is None:
        return None, "no comparative figure"
    if base == 0:
        return None, "comparative is zero" if cur != 0 else None
    if cur != 0 and (cur > 0) != (base > 0):
        return None, "sign changed"
    return str(pct(abs(cur) - abs(base), abs(base))), None


def _sum(values) -> Decimal:
    return sum((v for v in values if v is not None), ZERO)


@dataclass
class Acct:
    account_no: str
    name: str | None
    opening: Decimal | None
    debit: Decimal
    credit: Decimal
    closing: Decimal | None
    refs: list

    @property
    def movement(self) -> Decimal:
        return self.debit - self.credit


def aggregate(ds: DatasetInput | None, filters: dict, blank: str | None = None) -> dict[str, Acct]:
    """Per-account totals of the balances that match the dimension filters (and, with `blank`, that have
    no value for that dimension)."""
    out: dict[str, Acct] = {}
    if ds is None:
        return out
    for b in ds.balances:
        if any(v and (b.dims.get(k) or "") != v for k, v in filters.items()):
            continue
        if blank and b.dims.get(blank):
            continue
        a = out.get(b.account_no)
        if a is None:
            a = out[b.account_no] = Acct(b.account_no, b.account_name, ZERO if ds.has_opening else None, ZERO, ZERO,
                                         ZERO if ds.has_closing else None, [])
        a.name = a.name or b.account_name
        if ds.has_opening:
            a.opening += b.opening or ZERO
        if ds.has_closing:
            a.closing += b.closing or ZERO
        a.debit += b.debit
        a.credit += b.credit
        a.refs.append({"dataset_id": ds.id, "balance_id": b.id, "row": b.row})
    return out


# --- statements ---------------------------------------------------------------------------------------------
class Statements:
    """Line amounts for one basis (closing, opening, comparative, budget...)."""

    def __init__(self, template: dict, mapping: dict[str, MapEntry], accts: dict[str, Acct], basis: str):
        self.t = template
        self.codes = {ln["code"]: ln for ln in all_lines(template)}
        self.mapping = mapping
        self.accts = accts
        self.basis = basis  # closing | opening | movement
        self.by_line: dict[str, list[tuple[str, Decimal]]] = defaultdict(list)
        self.sci_raw = ZERO  # sum of the basis values of accounts mapped to income statement lines
        for no, a in accts.items():
            me = mapping.get(no)
            ln = self.codes.get(me.line_code) if me else None
            if ln is None or ln["kind"] != "line":
                continue
            raw = self.raw(a)
            if raw is None:
                continue
            self.by_line[ln["code"]].append((no, raw))
            if ln["statement"] == SCI:
                self.sci_raw += raw
        self._cache: dict[str, Decimal] = {}

    def raw(self, a: Acct) -> Decimal | None:
        return a.closing if self.basis == "closing" else a.opening if self.basis == "opening" else a.movement

    @staticmethod
    def sign(ln: dict) -> int:
        return 1 if ln["statement"] == SFP and ln.get("nature") == "asset" else -1

    def amount(self, code: str) -> Decimal:
        if code in self._cache:
            return self._cache[code]
        ln = self.codes[code]
        if ln["kind"] == "line":
            v = self.sign(ln) * _sum(r for _, r in self.by_line.get(code, ()))
        elif ln["kind"] == "computed":
            v = -self.sci_raw
        elif ln["kind"] == "total":
            v = _sum(self.amount(r) for r in ln["sum_of"])
        else:
            v = ZERO
        self._cache[code] = v
        return v

    def account_amounts(self, code: str) -> dict[str, Decimal]:
        ln = self.codes[code]
        return {no: self.sign(ln) * raw for no, raw in self.by_line.get(code, ())}


def _statement_lines(st: str, inp: EngineInput, cols: dict[str, Statements | None], accts: dict[str, Acct],
                     names: dict[str, str]) -> list[dict]:
    sett = inp.settings
    out = []
    for ln in inp.template["statements"][st]["lines"]:
        code = ln["code"]
        row = {"code": code, "label": ln["label"], "kind": ln["kind"], "level": ln.get("level", 1),
               "strong": bool(ln.get("strong")), "nature": ln.get("nature")}
        if ln["kind"] == "header":
            out.append(row)
            continue
        vals = {k: (s.amount(code) if s is not None else None) for k, s in cols.items()}
        for k, v in vals.items():
            row[k] = m(v)
        cur, comp, bud = vals.get("current"), vals.get("comparative"), vals.get("budget")
        if comp is not None and cur is not None:
            row["change"] = m(cur - comp)
            row["change_pct"], row["change_note"] = change_pct(cur, comp)
            row["significant"] = _significant(cur - comp, row["change_pct"], sett)
        if bud is not None and cur is not None:
            row["variance"] = m(cur - bud)
            row["variance_pct"], row["variance_note"] = change_pct(cur, bud) if bud else (None, "budget is zero")
            # Credit-positive presentation: a higher figure is favourable for income and expense lines alike.
            row["favourable"] = (cur - bud) >= 0
        if ln["kind"] == "line":
            per = {k: (s.account_amounts(code) if s is not None else {}) for k, s in cols.items()}
            nos = sorted(set().union(*[set(p) for p in per.values()])) if per else []
            row["accounts"] = []
            for no in nos:
                a = {"account_no": no, "name": names.get(no) or (accts[no].name if no in accts else None)}
                for k, col in cols.items():
                    a[k] = m(per[k].get(no)) if col is not None else None
                if a.get("current") is not None and a.get("comparative") is not None:
                    a["change"] = m(Decimal(a["current"]) - Decimal(a["comparative"]))
                a["refs"] = accts[no].refs if no in accts else []
                row["accounts"].append(a)
        out.append(row)
    return out


def _significant(change: Decimal, change_pct_s: str | None, s: Settings) -> bool:
    if abs(change) < s.materiality or change == 0:
        return False
    if change_pct_s is None:
        return s.materiality > 0
    return abs(Decimal(change_pct_s)) >= s.significant_percent


# --- trial balance --------------------------------------------------------------------------------------------
def _dr_cr(v: Decimal | None) -> tuple[str | None, str | None]:
    if v is None:
        return None, None
    return (m(v), m(ZERO)) if v >= 0 else (m(ZERO), m(-v))


def trial_balance(ds: DatasetInput, accts: dict[str, Acct], mapping: dict[str, MapEntry], codes: dict,
                  names: dict[str, str]) -> dict:
    rows = []
    tot = defaultdict(lambda: ZERO)
    for no in sorted(accts):
        a = accts[no]
        od, oc = _dr_cr(a.opening)
        cd, cc = _dr_cr(a.closing)
        me = mapping.get(no)
        rows.append({"account_no": no, "name": names.get(no) or a.name,
                     "line_code": me.line_code if me else None,
                     "line_label": codes[me.line_code]["label"] if me and me.line_code in codes else None,
                     "opening_debit": od, "opening_credit": oc, "debit": m(a.debit), "credit": m(a.credit),
                     "closing_debit": cd, "closing_credit": cc, "refs": a.refs})
        for k, v in (("opening_debit", od), ("opening_credit", oc), ("debit", m(a.debit)),
                     ("credit", m(a.credit)), ("closing_debit", cd), ("closing_credit", cc)):
            if v is not None:
                tot[k] += Decimal(v)
    totals = {k: m(tot[k]) if (k.startswith("opening") and ds.has_opening) or (k.startswith("closing")
                                                                            and ds.has_closing)
              or k in ("debit", "credit") else None
              for k in ("opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit")}
    diff = {}
    for g, (d, c), present in (("opening", ("opening_debit", "opening_credit"), ds.has_opening),
                               ("movement", ("debit", "credit"), ds.has_movements),
                               ("closing", ("closing_debit", "closing_credit"), ds.has_closing)):
        diff[g] = m(tot[d] - tot[c]) if present else None
    return {"rows": rows, "totals": totals, "differences": diff, "account_count": len(rows),
            "has_opening": ds.has_opening, "has_movements": ds.has_movements, "has_closing": ds.has_closing}


# --- cash flow (indirect method) ----------------------------------------------------------------------------------
def cash_flow(inp: EngineInput, closing: Statements, opening: Statements | None, movement: Statements,
              exc: ck.Collector) -> dict:
    t = inp.template
    codes = {ln["code"]: ln for ln in all_lines(t)}
    ds = inp.current
    missing = []
    if not ds.has_opening:
        missing.append("opening balances for the period (a trial balance with opening balances or net change "
                       "columns, or a G/L export that includes history or an opening trial balance)")
    if not ds.has_movements:
        missing.append("movements for the period")
    if not ds.has_closing:
        missing.append("closing balances")
    if missing or opening is None:
        exc.add(ck.MISSING_DATA, "medium", "Statement of cash flows not prepared",
                "The statement of cash flows needs " + "; ".join(missing) + ".",
                steps=["Import a trial balance with opening and closing balances (or net change) for the period"])
        return {"prepared": False, "missing": missing}

    sfp_lines = [ln for ln in t["statements"][SFP]["lines"] if ln["kind"] in ("line", "computed")]
    sbt = movement.amount("SURPLUS_BEFORE_TAX")
    net_surplus = movement.amount("NET_SURPLUS")
    tax_lines = [c for c, ln in codes.items() if ln["statement"] == SCI and ln.get("tax")]
    tax_expense = _sum(movement.amount(c) for c in tax_lines)

    def effect(ln: dict) -> Decimal:
        d = closing.amount(ln["code"]) - opening.amount(ln["code"])
        e = -d if ln.get("nature") == "asset" else d
        if ln.get("noncash_offset"):
            e += movement.amount(ln["noncash_offset"])
        return e

    operating = [{"label": "Surplus before tax", "amount": sbt, "kind": "start"}]
    for c, ln in codes.items():
        if ln["statement"] == SCI and ln.get("non_cash"):
            operating.append({"label": f"Add back: {ln['label'].lower()}", "amount": -movement.amount(c),
                              "kind": "non_cash", "line_code": c})
    investing, financing = [], []
    tax_paid = tax_expense
    reserves_effect = ZERO
    fa_lines = set()
    if inp.assets is not None:
        for s in t.get("schedules") or []:
            if s.get("extra") == "fixed_assets":
                fa_lines |= {c for c in s["lines"] if codes.get(c, {}).get("cash_flow") == "investing"}
    fa_effect = ZERO
    for ln in sfp_lines:
        cf = ln.get("cash_flow", "none")
        if cf in ("cash", "none"):
            continue
        e = effect(ln)
        if cf == "tax":
            tax_paid += e
            continue
        if cf == "equity_reserve":
            reserves_effect += e
            continue
        if ln["code"] in fa_lines:
            fa_effect += e
            continue
        asset = ln.get("nature") == "asset"
        name = ln["label"].removeprefix("Less: ").removeprefix("less: ").lower()
        if ln.get("noncash_offset") and cf == "operating":
            off = codes[ln["noncash_offset"]]["label"].lower()
            label = f"Movement in {name} (excluding {off})"
        else:
            label = None
        label = label or (f"(Increase)/decrease in {name}" if asset and cf == "operating"
                 else f"Increase/(decrease) in {name}" if cf == "operating"
                 else f"Net (purchase)/disposal of {name}" if asset
                 else f"Net movement in {name}")
        if e == 0:
            continue
        item = {"label": label, "amount": e, "kind": "working_capital" if cf == "operating" else cf,
                "line_code": ln["code"]}
        {"operating": operating, "investing": investing, "financing": financing}[cf].append(item)
    if tax_lines or tax_paid:
        operating.append({"label": "Income tax paid", "amount": tax_paid, "kind": "tax"})
    if fa_lines:
        tot = _fa_totals(inp.assets)
        # Register-based: purchases and proceeds in investing; the gain or loss on disposal (in the surplus)
        # is taken out of operating activities so it is not counted twice.
        gain = tot["disposal_proceeds"] - (tot["disposals"] - tot["depreciation_disposals"])
        if gain != 0:
            operating.insert(1 + sum(1 for i in operating if i["kind"] == "non_cash"),
                             {"label": "Less: (gain)/loss on disposal of property and equipment", "amount": -gain,
                              "kind": "non_cash", "source": "fixed_asset_register"})
        investing.append({"label": "Purchase of property and equipment (fixed asset register)",
                          "amount": -tot["additions"], "kind": "investing", "source": "fixed_asset_register"})
        investing.append({"label": "Proceeds from disposal of property and equipment (fixed asset register)",
                          "amount": tot["disposal_proceeds"], "kind": "investing", "source": "fixed_asset_register"})
        other = fa_effect - (tot["disposal_proceeds"] - tot["additions"]) + gain
        if other != 0:
            investing.append({"label": "Other movements in property and equipment not explained by the register",
                              "amount": other, "kind": "investing"})
            exc.add(ck.SCHEDULE_MISMATCH, "medium", "Property and equipment movement not explained by the register",
                    f"The movement in property and equipment in the ledger, after depreciation and the gain or loss on "
                    f"disposal, differs from the register's additions less disposal proceeds by {m(other)}. Possible "
                    "causes: assets missing from the register, revaluations, or postings to the wrong account.",
                    amount=other, steps=["Compare the register's additions and disposals with the G/L postings",
                                         "Check for assets missing from the register"])
    dividends = reserves_effect - net_surplus
    if dividends != 0:
        financing.append({"label": "Dividends, interest on shares and other movements in reserves",
                          "amount": dividends, "kind": "financing"})

    tot_op, tot_inv, tot_fin = (_sum(i["amount"] for i in sec) for sec in (operating, investing, financing))
    net = tot_op + tot_inv + tot_fin
    cash_codes = [ln["code"] for ln in sfp_lines if ln.get("cash_flow") == "cash"]
    open_cash = _sum(opening.amount(c) for c in cash_codes)
    close_cash = _sum(closing.amount(c) for c in cash_codes)
    diff = open_cash + net - close_cash
    notes = []
    if not fa_lines:
        notes.append("No fixed asset register was used: purchases and disposals of property and equipment are shown "
                     "net, derived from the movement in net book value plus depreciation.")
    if abs(diff) > inp.settings.tolerance:
        exc.add(ck.CASH_FLOW_UNRECONCILED, "high", "Cash flow does not reconcile to cash and cash equivalents",
                f"Opening cash {m(open_cash)} plus the net cash flow {m(net)} gives {m(open_cash + net)}, but the "
                f"closing cash and cash equivalents are {m(close_cash)} (difference {m(diff)}). This happens when the "
                "statement of financial position does not balance at the start or end of the period, or accounts "
                "are unmapped.", amount=diff,
                steps=["Resolve the statement of financial position and trial balance differences first",
                       "Map every account with a balance"])

    def out(sec):
        return [{**i, "amount": m(i["amount"])} for i in sec]

    return {"prepared": True, "operating": out(operating), "investing": out(investing), "financing": out(financing),
            "net_operating": m(tot_op), "net_investing": m(tot_inv), "net_financing": m(tot_fin),
            "net_change": m(net), "opening_cash": m(open_cash), "closing_cash_calculated": m(open_cash + net),
            "closing_cash_reported": m(close_cash), "difference": m(diff), "reconciled": abs(diff) <= inp.settings
            .tolerance, "notes": notes}


def _fa_totals(a: AssetInput) -> dict[str, Decimal]:
    keys = ("cost_opening", "additions", "disposals", "cost_closing", "depreciation_opening", "depreciation_charge",
            "depreciation_disposals", "depreciation_closing", "disposal_proceeds")
    return {k: _sum(Decimal(x[k]) for x in a.assets) for k in keys}


# --- changes in equity -------------------------------------------------------------------------------------------
def changes_in_equity(inp: EngineInput, closing: Statements, opening: Statements | None, movement: Statements,
                      accts: dict[str, Acct]) -> dict:
    t = inp.template
    lines = [ln for ln in t["statements"][SFP]["lines"]
             if ln["kind"] in ("line", "computed") and ln.get("nature") == "equity"]
    cols = []
    for ln in lines:
        if ln["equity_column"] not in cols:
            cols.append(ln["equity_column"])
    if opening is None or not inp.current.has_closing:
        return {"prepared": False, "missing": ["opening and closing balances"]}
    surplus = movement.amount("NET_SURPLUS")
    rows: dict[str, dict[str, Decimal]] = {k: {c: ZERO for c in cols} for k in ("opening", "surplus", "increases",
                                                                               "decreases", "other", "closing")}
    for ln in lines:
        c = ln["equity_column"]
        o, cl = opening.amount(ln["code"]), closing.amount(ln["code"])
        rows["opening"][c] += o
        rows["closing"][c] += cl
        if ln["kind"] == "line" and c != "retained_earnings":
            debits = _sum(accts[no].debit for no, _ in closing.by_line.get(ln["code"], ()) if no in accts)
            credits = _sum(accts[no].credit for no, _ in closing.by_line.get(ln["code"], ()) if no in accts)
            rows["increases"][c] += credits
            rows["decreases"][c] -= debits
    if "retained_earnings" in cols:
        rows["surplus"]["retained_earnings"] = surplus
    for c in cols:
        explained = rows["opening"][c] + rows["surplus"][c] + rows["increases"][c] + rows["decreases"][c]
        rows["other"][c] = rows["closing"][c] - explained
    labels = {"opening": "Balance at the start of the period", "surplus": "Surplus for the period",
              "increases": "Contributions and transfers in (credits posted)",
              "decreases": "Withdrawals and transfers out (debits posted)",
              "other": "Dividends, appropriations and other movements", "closing": "Balance at the end of the period"}
    table = []
    for k in ("opening", "surplus", "increases", "decreases", "other", "closing"):
        vals = {c: rows[k][c] for c in cols}
        if k not in ("opening", "closing") and all(v == 0 for v in vals.values()):
            continue
        table.append({"key": k, "label": labels[k], "values": {c: m(v) for c, v in vals.items()},
                      "total": m(_sum(vals.values()))})
    return {"prepared": True, "columns": [{"code": c, "label": EQUITY_COLUMN_LABELS[c]} for c in cols],
            "rows": table, "total_equity_closing": m(closing.amount("TOTAL_EQUITY")),
            "total_equity_opening": m(opening.amount("TOTAL_EQUITY"))}


# --- schedules ---------------------------------------------------------------------------------------------------
def schedules(inp: EngineInput, cols: dict, accts: dict[str, Acct], comp_accts: dict[str, Acct],
              names: dict[str, str], exc: ck.Collector) -> list[dict]:
    t = inp.template
    codes = {ln["code"]: ln for ln in all_lines(t)}
    out = []
    closing, opening, movement = cols["closing"], cols["opening"], cols["movement"]
    for s in t.get("schedules") or []:
        rows = []
        totals = defaultdict(lambda: ZERO)
        sci_totals: dict = defaultdict(lambda: ZERO)
        has_sfp = any(codes[c]["statement"] == SFP for c in s["lines"])
        for code in s["lines"]:
            ln = codes[code]
            sign = Statements.sign(ln)
            st = closing if ln["statement"] == SFP else movement
            for no, _ in sorted(st.by_line.get(code, ())) if st else []:
                a = accts[no]
                if ln["statement"] == SFP:
                    amount = sign * a.closing if a.closing is not None else None
                    open_ = sign * a.opening if a.opening is not None else None
                    comp = comp_accts.get(no)
                    comp_v = sign * comp.closing if comp and comp.closing is not None else None
                else:
                    amount, open_ = sign * a.movement, None
                    comp = comp_accts.get(no)
                    comp_v = sign * comp.movement if comp else None
                r = {"account_no": no, "name": names.get(no) or a.name, "line_code": code, "line_label": ln["label"],
                     "statement": ln["statement"], "opening": m(open_), "debit": m(a.debit), "credit": m(a.credit),
                     "amount": m(amount), "comparative": m(comp_v) if inp.comparative else None,
                     "change": m(amount - comp_v) if amount is not None and comp_v is not None else None,
                     "refs": a.refs}
                rows.append(r)
                # Balance sheet and income statement amounts are never added together.
                tgt = totals if ln["statement"] == SFP or not has_sfp else sci_totals
                for k, v in (("opening", open_), ("debit", a.debit), ("credit", a.credit), ("amount", amount),
                             ("comparative", comp_v)):
                    if v is not None:
                        tgt[k] += v
        sched = {"code": s["code"], "title": s["title"], "lines": s["lines"], "rows": rows,
                 "totals": {k: m(v) for k, v in totals.items()},
                 "income_statement_totals": ({k: m(v) for k, v in sci_totals.items()} if sci_totals else None)}
        extra = s.get("extra")
        if extra == "loan_portfolio":
            sched["portfolio"] = loan_portfolio(inp, s, closing, exc)
        elif extra == "provision_rollforward":
            sched["rollforward"] = provision_rollforward(inp, s, codes, closing, opening, movement, exc)
        elif extra == "fixed_assets":
            sched["register"] = fixed_assets(inp, s, codes, closing, exc)
        out.append(sched)
    return out


def classify_loan(loan: dict, lc: dict) -> str:
    supplied = loan.get("classification")
    bands = lc.get("bands") or []
    if supplied and any(b["class"].lower() == supplied.lower() for b in bands):
        return next(b["class"] for b in bands if b["class"].lower() == supplied.lower())
    days = loan.get("days_in_arrears")
    if days is None:
        return "Unclassified"
    cls = "Unclassified"
    for b in bands:
        if days >= b["min_days"]:
            cls = b["class"]
    return cls


def loan_portfolio(inp: EngineInput, s: dict, closing: Statements | None, exc: ck.Collector) -> dict | None:
    p = inp.portfolio
    if p is None:
        return None
    lc = inp.template.get("loan_classification") or {}
    rates = {k: Decimal(str(v)) for k, v in (lc.get("provision_rates") or {}).items()}
    npl_classes = set(lc.get("non_performing") or [])
    by_class: dict[str, dict] = {}
    by_product: dict[str, dict] = {}
    gross = npl = held = ZERO
    held_known = False
    for loan in p.loans:
        bal = Decimal(loan["balance"])
        cls = classify_loan(loan, lc)
        c = by_class.setdefault(cls, {"class": cls, "count": 0, "balance": ZERO, "provision_held": ZERO})
        c["count"] += 1
        c["balance"] += bal
        if loan.get("provision") is not None:
            c["provision_held"] += Decimal(loan["provision"])
            held += Decimal(loan["provision"])
            held_known = True
        prod = loan.get("product") or "Not stated"
        pr = by_product.setdefault(prod, {"product": prod, "count": 0, "balance": ZERO})
        pr["count"] += 1
        pr["balance"] += bal
        gross += bal
        if cls in npl_classes:
            npl += bal
    order = [b["class"] for b in lc.get("bands") or []] + ["Unclassified"]
    classes = []
    for cls in sorted(by_class, key=lambda x: order.index(x) if x in order else 99):
        c = by_class[cls]
        rate = rates.get(cls)
        classes.append({"class": cls, "count": c["count"], "balance": m(c["balance"]),
                        "share_pct": str(pct(c["balance"], gross)) if gross else None,
                        "non_performing": cls in npl_classes, "provision_held": m(c["provision_held"]),
                        "rate": str(rate) if rate is not None else None,
                        "required_provision": m(c["balance"] * rate) if rate is not None else None})
    ledger = _sum(closing.amount(c) for c in s["lines"]) if closing else None
    diff = gross - ledger if ledger is not None else None
    if diff is not None and abs(diff) > inp.settings.tolerance:
        exc.add(ck.SCHEDULE_MISMATCH, "medium", "Loan portfolio does not agree with the ledger",
                f"The loan portfolio totals {m(gross)} but the loan lines in the statement of financial position total "
                f"{m(ledger)} (difference {m(diff)}).", amount=diff, line_code=s["lines"][0],
                steps=["Check that the portfolio report and the trial balance are at the same date",
                       "Look for loans disbursed or repaid but not posted, or postings to the wrong loan account"])
    if p.as_at != inp.current.period_end:
        exc.add(ck.INVALID_PERIOD, "medium", "Loan portfolio date differs from the period end",
                f"The loan portfolio is dated {p.as_at.isoformat()} but the period ends "
                f"{inp.current.period_end.isoformat()}.", steps=["Import the portfolio as at the period end"])
    if any(c["class"] == "Unclassified" for c in classes):
        exc.add(ck.MISSING_DATA, "low", "Some loans could not be classified",
                "Loans without a recognised classification or days in arrears are shown as Unclassified.",
                steps=["Include the days in arrears or the classification in the portfolio export"])
    return {"portfolio_id": p.id, "label": p.label, "as_at": p.as_at.isoformat(), "loan_count": len(p.loans),
            "gross": m(gross), "non_performing": m(npl), "npl_ratio": str(pct(npl, gross)) if gross else None,
            "provision_held": m(held) if held_known else None, "by_class": classes,
            "by_product": [{**v, "balance": m(v["balance"])} for v in sorted(by_product.values(),
                                                                          key=lambda x: -x["balance"])],
            "ledger_total": m(ledger), "difference": m(diff),
            "classification_status": lc.get("validation_status", "unverified"), "note": lc.get("note")}


def provision_rollforward(inp: EngineInput, s: dict, codes: dict, closing, opening, movement,
                          exc: ck.Collector) -> dict | None:
    sfp = [c for c in s["lines"] if codes[c]["statement"] == SFP]
    sci = [c for c in s["lines"] if codes[c]["statement"] == SCI]
    if opening is None or not sfp:
        return None
    # The allowance is a credit balance shown as a negative asset: work in positive amounts.
    open_ = -_sum(opening.amount(c) for c in sfp)
    close = -_sum(closing.amount(c) for c in sfp)
    charge = -_sum(movement.amount(c) for c in sci)
    other = open_ + charge - close
    out = {"opening": m(open_), "charge": m(charge), "written_off_and_other": m(other), "closing": m(close)}
    p = inp.portfolio
    if p is not None and any(x.get("provision") is not None for x in p.loans):
        held = _sum(Decimal(x["provision"]) for x in p.loans if x.get("provision") is not None)
        out["portfolio_provision"] = m(held)
        out["portfolio_difference"] = m(held - close)
        if abs(held - close) > inp.settings.tolerance:
            exc.add(ck.SCHEDULE_MISMATCH, "medium", "Loan portfolio provisions do not agree with the ledger",
                    f"The loan portfolio shows provisions of {m(held)}; the allowance in the ledger is {m(close)} "
                    f"(difference {m(held - close)}).", amount=held - close, line_code=sfp[0],
                    steps=["Compare the provisioning workings with the impairment postings",
                           "Check whether this period's impairment charge has been posted"])
    return out


def fixed_assets(inp: EngineInput, s: dict, codes: dict, closing, exc: ck.Collector) -> dict | None:
    a = inp.assets
    if a is None:
        return None
    classes: dict[str, dict] = {}
    keys = ("cost_opening", "additions", "disposals", "cost_closing", "depreciation_opening", "depreciation_charge",
            "depreciation_disposals", "depreciation_closing", "disposal_proceeds")
    for x in a.assets:
        c = classes.setdefault(x.get("asset_class") or "Not stated", {k: ZERO for k in keys} | {"count": 0})
        c["count"] += 1
        for k in keys:
            c[k] += Decimal(x[k])
    rows = []
    for name in sorted(classes):
        c = classes[name]
        rows.append({"asset_class": name, "count": c["count"], **{k: m(c[k]) for k in keys},
                     "nbv_opening": m(c["cost_opening"] - c["depreciation_opening"]),
                     "nbv_closing": m(c["cost_closing"] - c["depreciation_closing"])})
    tot = _fa_totals(a)
    nbv = tot["cost_closing"] - tot["depreciation_closing"]
    sfp = [c for c in s["lines"] if codes[c]["statement"] == SFP]
    ledger = _sum(closing.amount(c) for c in sfp) if closing else None
    diff = nbv - ledger if ledger is not None else None
    if diff is not None and abs(diff) > inp.settings.tolerance:
        exc.add(ck.SCHEDULE_MISMATCH, "medium", "Fixed asset register does not agree with the ledger",
                f"The register's net book value is {m(nbv)}; the ledger shows {m(ledger)} for "
                f"{', '.join(codes[c]['label'] for c in sfp)} (difference {m(diff)}).", amount=diff,
                line_code=sfp[0] if sfp else None,
                steps=["Reconcile the register's cost and accumulated depreciation with the G/L accounts",
                       "Check depreciation for the period has been posted"])
    if (a.period_start, a.period_end) != (inp.current.period_start, inp.current.period_end):
        exc.add(ck.INVALID_PERIOD, "medium", "Fixed asset register period differs from the reporting period",
                f"The register covers {a.period_start.isoformat()} to {a.period_end.isoformat()}.",
                steps=["Import the register for the same period as the trial balance"])
    return {"register_id": a.id, "label": a.label, "by_class": rows,
            "totals": {k: m(v) for k, v in tot.items()} | {"nbv_closing": m(nbv)},
            "ledger_total": m(ledger), "difference": m(diff)}


# --- indicators, segments, top movements ---------------------------------------------------------------------------
def indicators(inp: EngineInput, cur: dict[str, Statements | None], comp: dict[str, Statements | None],
               schedules_out: list[dict]) -> list[dict]:
    t = inp.template
    codes = {ln["code"]: ln for ln in all_lines(t)}
    out = []
    portfolio = next((s.get("portfolio") for s in schedules_out if s.get("portfolio")), None)
    for i in t.get("indicators") or []:
        row = {"code": i["code"], "label": i["label"], "note": i.get("note")}
        if i.get("source") == "loan_portfolio":
            row["value"] = portfolio["npl_ratio"] if portfolio else None
            row["comparative"] = None
            row["unavailable"] = None if portfolio else "Needs a loan portfolio import"
            out.append(row)
            continue
        for key, sts in (("value", cur), ("comparative", comp)):
            def amt(c, sts=sts):
                s = sts["sfp"] if codes[c]["statement"] == SFP else sts["sci"]
                return s.amount(c) if s is not None else None
            nums = [amt(c) for c in i["numerator"]]
            dens = [amt(c) for c in i["denominator"]]
            if any(v is None for v in nums + dens):
                row[key] = None
                continue
            n, d = _sum(nums), _sum(dens)
            if i.get("absolute"):
                n, d = abs(n), abs(d)
            row[key] = str(pct(n, d)) if d != 0 else None
        out.append(row)
    return out


def segments(inp: EngineInput) -> dict | None:
    ds = inp.current
    dims = [d for d in DIMENSIONS if d in ds.dimensions and not inp.filters.get(d)]
    for d in dims:
        values = sorted({b.dims.get(d) or "" for b in ds.balances})
        if len(values) < 2:
            continue
        rows = []
        for v in values[:MAX_SEGMENTS]:
            accts = aggregate(ds, {**inp.filters, d: v}) if v else aggregate(ds, inp.filters, blank=d)
            st = Statements(inp.template, inp.mapping, accts, "movement")
            vals = {c: st.amount(c) for c in SEGMENT_TOTALS}
            if any(vals.values()):
                rows.append({"value": v or "(none)", **{c: m(x) for c, x in vals.items()}})
        if len(rows) < 2:
            continue
        return {"dimension": d, "label": DIMENSION_LABELS[d], "totals": list(SEGMENT_TOTALS), "rows": rows,
                "truncated": len(values) > MAX_SEGMENTS}
    return None


def top_movements(sfp_lines: list[dict], sci_lines: list[dict]) -> list[dict]:
    items = []
    for st, lines in ((SFP, sfp_lines), (SCI, sci_lines)):
        for ln in lines:
            for a in ln.get("accounts") or []:
                if a.get("change") is not None and Decimal(a["change"]) != 0:
                    items.append({"statement": st, "line_code": ln["code"], "line_label": ln["label"],
                                  "account_no": a["account_no"], "name": a["name"], "current": a.get("current"),
                                  "comparative": a.get("comparative"), "change": a["change"]})
    items.sort(key=lambda x: -abs(Decimal(x["change"])))
    return items[:MAX_TOP_MOVEMENTS]


# --- entry point ----------------------------------------------------------------------------------------------------
def build(inp: EngineInput) -> tuple[dict, list[dict]]:
    t = inp.template
    codes = {ln["code"]: ln for ln in all_lines(t)}
    exc = ck.Collector()
    names = {no: a.name for no, a in inp.accounts.items()}
    cur = inp.current
    accts = aggregate(cur, inp.filters)
    comp_accts = aggregate(inp.comparative, inp.filters)
    bud_accts = aggregate(inp.budget, inp.filters)
    comp_map = inp.comparative_mapping if inp.comparative_mapping is not None else inp.mapping

    closing = Statements(t, inp.mapping, accts, "closing") if cur.has_closing else None
    opening = Statements(t, inp.mapping, accts, "opening") if cur.has_opening else None
    movement = Statements(t, inp.mapping, accts, "movement") if cur.has_movements else None
    comp_closing = (Statements(t, comp_map, comp_accts, "closing")
                    if inp.comparative is not None and inp.comparative.has_closing else None)
    comp_movement = (Statements(t, comp_map, comp_accts, "movement")
                     if inp.comparative is not None and inp.comparative.has_movements else None)
    budget = (Statements(t, inp.mapping, bud_accts, "movement")
              if inp.budget is not None and inp.budget.has_movements else None)
    ytd = Statements(t, inp.mapping, accts, "closing") if cur.has_closing else None

    sfp_cols = {"current": closing, "opening": opening, "comparative": comp_closing}
    sci_cols = {"current": movement, "comparative": comp_movement, "budget": budget, "ytd": ytd}
    sfp = _statement_lines(SFP, inp, sfp_cols, accts, names)
    sci = _statement_lines(SCI, inp, sci_cols, accts, names)

    ck.run_checks(inp, accts, comp_accts, codes, closing, opening, movement, exc)

    sfp_diff = (closing.amount("TOTAL_ASSETS") - closing.amount("TOTAL_LIABILITIES_AND_EQUITY")) if closing else None
    open_diff = (opening.amount("TOTAL_ASSETS") - opening.amount("TOTAL_LIABILITIES_AND_EQUITY")) if opening else None
    comp_diff = (comp_closing.amount("TOTAL_ASSETS") - comp_closing.amount("TOTAL_LIABILITIES_AND_EQUITY")
                 if comp_closing else None)
    for label, d in (("at the period end", sfp_diff), ("at the start of the period", open_diff),
                     ("at the comparative date", comp_diff)):
        if d is not None and abs(d) > inp.settings.tolerance:
            exc.add(ck.SFP_OUT_OF_BALANCE, "high", f"Statement of financial position does not balance {label}",
                    f"Total assets less total liabilities and equity is {m(d)} {label}. The figures have not been "
                    "adjusted. Usual causes: unmapped accounts, an unbalanced trial balance, or an income statement "
                    "account mapped to a balance sheet line (or the reverse).", amount=d, line_code="TOTAL_ASSETS",
                    steps=["Clear the trial balance and unmapped account exceptions first",
                           "Check accounts whose classification is flagged as inconsistent"])

    tb = trial_balance(cur, accts, inp.mapping, codes, names)
    for g, d in tb["differences"].items():
        if d is not None and abs(Decimal(d)) > inp.settings.tolerance:
            exc.add(ck.TB_OUT_OF_BALANCE, "high", f"Trial balance does not balance ({g})",
                    f"Total debits less total credits for the {g} {'balances' if g != 'movement' else 'movements'} "
                    f"is {d}.", amount=Decimal(d),
                    steps=["Check the export includes every account (posting accounts, all dimensions)",
                           "Check for rows excluded as totals or headings in the import report",
                           "Re-export the trial balance from the accounting system"])

    cf = (cash_flow(inp, closing, opening, movement, exc) if closing and movement
          else {"prepared": False, "missing": ["closing balances and movements"]})
    if not cf["prepared"] and not (closing and movement):
        exc.add(ck.MISSING_DATA, "medium", "Statement of cash flows not prepared",
                "The dataset does not contain both closing balances and movements for the period.")
    soce = (changes_in_equity(inp, closing, opening, movement, accts) if closing and movement
            else {"prepared": False, "missing": ["closing balances and movements"]})
    st_cols = {"closing": closing, "opening": opening, "movement": movement}
    scheds = schedules(inp, st_cols, accts, comp_accts, names, exc)
    inds = indicators(inp, {"sfp": closing, "sci": movement}, {"sfp": comp_closing, "sci": comp_movement}, scheds)

    def amt(st, code):
        return m(st.amount(code)) if st is not None else None

    summary = {
        "total_assets": amt(closing, "TOTAL_ASSETS"), "total_liabilities": amt(closing, "TOTAL_LIABILITIES"),
        "total_equity": amt(closing, "TOTAL_EQUITY"), "net_surplus": amt(movement, "NET_SURPLUS"),
        "total_operating_income": amt(movement, "TOTAL_OPERATING_INCOME"),
        "operating_expenses": amt(movement, "OPERATING_EXPENSES"),
        "comparative": {"total_assets": amt(comp_closing, "TOTAL_ASSETS"),
                        "total_liabilities": amt(comp_closing, "TOTAL_LIABILITIES"),
                        "total_equity": amt(comp_closing, "TOTAL_EQUITY"),
                        "net_surplus": amt(comp_movement, "NET_SURPLUS")},
        "sfp_difference": m(sfp_diff), "sfp_balanced": sfp_diff is not None and abs(sfp_diff) <= inp.settings.tolerance,
        "tb_balanced": all(d is None or abs(Decimal(d)) <= inp.settings.tolerance for d in tb["differences"].values()),
        "cash_flow_prepared": cf["prepared"], "cash_flow_reconciled": cf.get("reconciled"),
        "cash": m(_sum(closing.amount(ln["code"]) for ln in t["statements"][SFP]["lines"]
                       if ln.get("cash_flow") == "cash" and ln["kind"] == "line")) if closing else None,
    }
    results = {
        "period": {"start": cur.period_start.isoformat(), "end": cur.period_end.isoformat()},
        "comparative_period": ({"start": inp.comparative.period_start.isoformat(),
                                "end": inp.comparative.period_end.isoformat(), "label": inp.comparative.label}
                               if inp.comparative else None),
        "budget_period": ({"start": inp.budget.period_start.isoformat(), "end": inp.budget.period_end.isoformat(),
                           "label": inp.budget.label} if inp.budget else None),
        "currency": inp.currency, "filters": inp.filters,
        "columns": {"sfp": [k for k, v in sfp_cols.items() if v is not None],
                    "sci": [k for k, v in sci_cols.items() if v is not None]},
        "statements": {SFP: {"title": t["statements"][SFP]["title"], "lines": sfp},
                       SCI: {"title": t["statements"][SCI]["title"], "lines": sci}},
        "cash_flow": cf, "changes_in_equity": soce, "trial_balance": tb, "schedules": scheds, "indicators": inds,
        "segments": segments(inp) if movement else None,
        "top_movements": top_movements(sfp, sci), "summary": summary,
        "settings": {"tolerance": m(inp.settings.tolerance), "materiality": m(inp.settings.materiality),
                     "significant_percent": str(inp.settings.significant_percent)},
    }
    return results, exc.items


def previous_day(d: date) -> date:
    return d - timedelta(days=1)


__all__ = ["build", "leaves"]
