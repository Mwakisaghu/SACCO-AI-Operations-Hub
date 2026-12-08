"""Financial Reporting engine: statements, cash flow, equity, schedules and checks against figures worked out
by hand from the synthetic journal (tests/fr_fixtures.py). No database, no API: the engine alone."""

from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal

import pytest

from app.agents.financial_reporting.domain import checks as ck
from app.agents.financial_reporting.domain import engine as en
from app.agents.financial_reporting.domain.template import default_template, template_problems
from tests import fr_fixtures as fx

D = Decimal
Q1 = (date(2026, 1, 1), date(2026, 3, 31))
Q4 = (date(2025, 10, 1), date(2025, 12, 31))


def q1_dataset(dims: bool = True) -> en.DatasetInput:
    """Q1 balances by account and branch, as a G/L entries import would build them."""
    groups: dict[tuple, list] = {}
    for no, v in fx.OPENING.items():
        groups[(no, "")] = [D(v), D(0), D(0)]
    for e in fx.ENTRIES:
        for acct, dr, cr, branch in e["lines"]:
            g = groups.setdefault((acct, branch if dims else ""), [D(0), D(0), D(0)])
            g[1] += dr
            g[2] += cr
    bals = tuple(en.Balance(id=f"b{i}", account_no=no, account_name=fx.NAMES[no], opening=o, debit=d, credit=c,
                            closing=o + d - c, dims={"dimension_1": br} if br else {}, row=i)
                 for i, ((no, br), (o, d, c)) in enumerate(sorted(groups.items())))
    return en.DatasetInput("q1", "Q1 2026", "actual", "gl_entries", *Q1, True, True, True, bals,
                           ("dimension_1",) if dims else ())


def q4_dataset() -> en.DatasetInput:
    close = fx.q4_closing()
    bals = []
    for i, no in enumerate(fx.POSTING):
        net = D(fx.Q4_NET.get(no, 0))
        c = D(close.get(no, 0))
        bals.append(en.Balance(f"c{i}", no, fx.NAMES[no], c - net, net if net > 0 else D(0), -net if net < 0 else D(0),
                               c, {}, i))
    return en.DatasetInput("q4", "Q4 2025", "actual", "trial_balance", *Q4, True, True, True, tuple(bals))


def budget_dataset() -> en.DatasetInput:
    bals = tuple(en.Balance(f"g{i}", no, fx.NAMES[no], None, D(v) if v > 0 else D(0), D(-v) if v < 0 else D(0), None,
                            {}, i) for i, (no, v) in enumerate(fx.BUDGET.items()))
    return en.DatasetInput("bud", "Budget Q1", "budget", "trial_balance", *Q1, False, True, False, bals)


def assets() -> en.AssetInput:
    rows = []
    for no, desc, cls, cb, add, dis, db, ch, dd, pr in fx.ASSETS:
        rows.append({"asset_no": no, "asset_class": cls, "cost_opening": str(cb), "additions": str(add),
                     "disposals": str(dis), "cost_closing": str(cb + add - dis), "depreciation_opening": str(db),
                     "depreciation_charge": str(ch), "depreciation_disposals": str(dd),
                     "depreciation_closing": str(db + ch - dd), "disposal_proceeds": str(pr)})
    return en.AssetInput("fa", "Register Q1", *Q1, tuple(rows))


def portfolio() -> en.PortfolioInput:
    return en.PortfolioInput("lp", "Loans 31 Mar", Q1[1], tuple(
        {"loan_no": n, "product": p, "balance": str(b), "days_in_arrears": d, "classification": c or None,
         "provision": str(pv)} for n, _, p, b, d, c, pv in fx.LOANS))


def chart() -> dict[str, en.AccountInfo]:
    nat = {"Assets": "asset", "Liabilities": "liability", "Equity": "equity", "Income": "income", "Expense": "expense"}
    return {no: en.AccountInfo(no, name, nat[cat], "balance_sheet" if ib == "Balance Sheet" else "income_statement",
                               "posting" if t == "Posting" else t.lower().replace("-", "_"))
            for no, name, t, ib, cat, _ in fx.CHART}


def mapping(**override) -> dict[str, en.MapEntry]:
    m = {no: en.MapEntry(code) for no, code in fx.MAPPING.items()}
    for k, v in override.items():
        if v is None:
            m.pop(k, None)
        else:
            m[k] = v
    return m


def build(**kw):
    args = {"template": default_template(), "currency": "KES", "current": q1_dataset(), "mapping": mapping(),
            "accounts": chart(), "comparative": q4_dataset(), "budget": budget_dataset()}
    args.update(kw)
    return en.build(en.EngineInput(**args))


def lines(results, st: str) -> dict[str, dict]:
    return {ln["code"]: ln for ln in results["statements"][st]["lines"]}


def cats(exceptions) -> dict[str, list[dict]]:
    out: dict[str, list] = {}
    for e in exceptions:
        out.setdefault(e["category"], []).append(e)
    return out


# --- statements ----------------------------------------------------------------------------------------------------
def test_statement_of_financial_position_matches_hand_calculation():
    r, exc = build()
    sfp = lines(r, "sfp")
    for code, v in fx.EXPECTED["sfp"].items():
        assert sfp[code]["current"] == v, code
    for code, v in fx.EXPECTED["sfp_opening"].items():
        assert sfp[code]["opening"] == v, code
    for code, v in fx.EXPECTED["sfp_comparative"].items():
        assert sfp[code]["comparative"] == v, code
    assert r["summary"]["sfp_balanced"] is True and r["summary"]["sfp_difference"] == "0.00"
    assert not cats(exc).get(ck.SFP_OUT_OF_BALANCE)


def test_statement_of_comprehensive_income_matches_hand_calculation():
    r, _ = build()
    sci = lines(r, "sci")
    for code, v in fx.EXPECTED["sci"].items():
        assert sci[code]["current"] == v, code
    for code, v in fx.EXPECTED["sci_comparative"].items():
        assert sci[code]["comparative"] == v, code
    for code, v in fx.EXPECTED["sci_budget"].items():
        assert sci[code]["budget"] == v, code
    # Year to date = closing balances of income statement accounts (closed at the 2025 year end)
    assert sci["NET_SURPLUS"]["ytd"] == "161700.00"


def test_variance_and_percentages():
    r, _ = build()
    sci = lines(r, "sci")
    net = sci["NET_SURPLUS"]
    assert net["change"] == "-34300.00" and net["change_pct"] == "-17.5"
    assert net["variance"] == "1700.00" and net["favourable"] is True
    pers = sci["PERSONNEL"]
    assert pers["change"] == "-35000.00" and pers["change_pct"] == "2.7"   # expenses grew 2.7%
    other = sci["OTHER_OPERATING_EXPENSES"]
    assert other["change_pct"] is None and other["change_note"] == "comparative is zero"
    assert other["variance"] == "-110000.00" and other["favourable"] is False and other["variance_pct"] == "36.7"


def test_percentage_rules():
    assert en.change_pct(D(150), D(100)) == ("50.0", None)
    assert en.change_pct(D(-150), D(-100)) == ("50.0", None)
    assert en.change_pct(D(50), D(0)) == (None, "comparative is zero")
    assert en.change_pct(D(0), D(0)) == (None, None)
    assert en.change_pct(D(-50), D(100)) == (None, "sign changed")
    assert en.change_pct(D(10), None) == (None, "no comparative figure")


def test_account_breakdown_and_traceability():
    r, _ = build()
    cash = lines(r, "sfp")["CASH"]
    by = {a["account_no"]: a for a in cash["accounts"]}
    assert set(by) == {"1010", "1020", "1030", "1040"}
    assert by["1020"]["current"] == "3231000.00" and by["1020"]["opening"] == "12800000.00"
    assert by["1020"]["refs"] and by["1020"]["refs"][0]["dataset_id"] == "q1"
    assert sum(D(a["current"]) for a in cash["accounts"]) == D(cash["current"])
    top = r["top_movements"][0]
    assert top["account_no"] == "1020" and top["change"] == "-9569000.00"  # NCBA fell most (vs the Q4 close)


# --- trial balance ------------------------------------------------------------------------------------------------
def test_trial_balance_totals():
    r, exc = build()
    tb = r["trial_balance"]
    assert tb["totals"]["debit"] == fx.EXPECTED["tb_gross"]["debit"] == tb["totals"]["credit"]
    assert tb["totals"]["opening_debit"] == fx.EXPECTED["tb_net"]["opening_debit"] == tb["totals"]["opening_credit"]
    assert tb["totals"]["closing_debit"] == fx.EXPECTED["tb_net"]["closing_debit"] == tb["totals"]["closing_credit"]
    assert all(v == "0.00" for v in tb["differences"].values())
    assert not cats(exc).get(ck.TB_OUT_OF_BALANCE)
    assert tb["account_count"] == len(fx.POSTING) - 0


def test_trial_balance_imbalance_is_reported_not_corrected():
    ds = q1_dataset()
    extra = en.Balance("x", "1010", "Cash on hand", D("0"), D("1000.00"), D("0"), D("1000.00"), {}, 999)
    ds = en.DatasetInput(**{**ds.__dict__, "balances": ds.balances + (extra,)})
    r, exc = build(current=ds)
    assert r["trial_balance"]["differences"]["movement"] == "1000.00"
    c = cats(exc)
    assert {e["amount"] for e in c[ck.TB_OUT_OF_BALANCE]} == {"1000.00"}
    assert c[ck.SFP_OUT_OF_BALANCE][0]["amount"] == "1000.00"
    assert lines(r, "sfp")["CASH"]["current"] == "7665000.00"  # the figure stays as imported


# --- cash flow -----------------------------------------------------------------------------------------------------
def test_cash_flow_indirect_method_reconciles():
    r, exc = build()
    cf = r["cash_flow"]
    assert cf["prepared"] and cf["reconciled"]
    for k, v in fx.EXPECTED["cash_flow_without_register"].items():
        assert cf[k] == v, k
    items = {i["label"]: i["amount"] for i in cf["operating"]}
    assert items["Surplus before tax"] == "231000.00"
    assert items["Add back: impairment and provision expenses"] == "310000.00"
    assert items["Add back: depreciation and amortisation"] == "225000.00"
    assert items["Income tax paid"] == "-420000.00"
    assert items["Movement in allowance for loan impairment (excluding impairment and provision expenses)"] == \
        "-120000.00"  # the write-offs
    fin = {i["label"]: i["amount"] for i in cf["financing"]}
    assert fin["Dividends, interest on shares and other movements in reserves"] == "-680000.00"
    assert not cats(exc).get(ck.CASH_FLOW_UNRECONCILED)
    assert cf["notes"]  # says purchases and disposals are shown net without a register


def test_cash_flow_uses_the_fixed_asset_register():
    r, exc = build(assets=assets())
    cf = r["cash_flow"]
    for k, v in fx.EXPECTED["cash_flow_with_register"].items():
        assert cf[k] == v, k
    inv = {i["label"]: i["amount"] for i in cf["investing"]}
    assert inv["Purchase of property and equipment (fixed asset register)"] == "-420000.00"
    assert inv["Proceeds from disposal of property and equipment (fixed asset register)"] == "35000.00"
    ops = {i["label"]: i["amount"] for i in cf["operating"]}
    assert ops["Less: (gain)/loss on disposal of property and equipment"] == "-15000.00"
    assert cf["reconciled"] and not cats(exc).get(ck.SCHEDULE_MISMATCH)


def test_cash_flow_needs_opening_balances():
    ds = q1_dataset()
    ds = en.DatasetInput(**{**ds.__dict__, "has_opening": False, "has_closing": False})
    r, exc = build(current=ds)
    assert r["cash_flow"]["prepared"] is False
    assert any("cash flows" in e["title"].lower() for e in cats(exc)[ck.MISSING_DATA])


# --- changes in equity -----------------------------------------------------------------------------------------------
def test_changes_in_equity():
    r, _ = build()
    soce = r["changes_in_equity"]
    rows = {x["key"]: x for x in soce["rows"]}
    assert rows["opening"]["total"] == "12900000.00" and rows["closing"]["total"] == "12761700.00"
    assert rows["surplus"]["values"]["retained_earnings"] == "161700.00"
    assert rows["increases"]["values"]["share_capital"] == "380000.00"
    assert rows["other"]["values"]["retained_earnings"] == "-680000.00"
    assert rows["closing"]["values"] == {"share_capital": "7180000.00", "statutory_reserve": "2600000.00",
                                         "other_reserves": "0.00", "retained_earnings": "2981700.00"}
    assert soce["total_equity_closing"] == rows["closing"]["total"]


# --- schedules, indicators, segments ----------------------------------------------------------------------------------
def test_supporting_schedules_portfolio_and_register():
    r, exc = build(assets=assets(), portfolio=portfolio())
    s = {x["code"]: x for x in r["schedules"]}
    assert s["cash"]["totals"]["amount"] == "7664000.00"
    assert s["deposits"]["totals"]["amount"] == "86300000.00"
    assert s["admin_expenses"]["totals"]["amount"] == "-288500.00"
    p = s["loans"]["portfolio"]
    assert p["gross"] == "78580000.00" and p["difference"] == "0.00" and p["npl_ratio"] == "12.6"
    by = {c["class"]: c for c in p["by_class"]}
    assert (by["Performing"]["count"], by["Performing"]["balance"]) == (11, "57180000.00")
    assert (by["Watch"]["count"], by["Watch"]["balance"]) == (3, "11500000.00")   # S003 classified as supplied
    assert by["Substandard"]["balance"] == "5500000.00" and by["Loss"]["balance"] == "1400000.00"
    assert by["Watch"]["required_provision"] is None  # no rates configured: no comparison invented
    assert s["provisions"]["totals"]["amount"] == "-2380000.00"          # the allowance only
    assert s["provisions"]["income_statement_totals"]["amount"] == "-310000.00"  # the charge, kept separate
    roll = s["provisions"]["rollforward"]
    assert roll == {"opening": "2190000.00", "charge": "310000.00", "written_off_and_other": "120000.00",
                    "closing": "2380000.00", "portfolio_provision": "2380000.00", "portfolio_difference": "0.00"}
    reg = s["ppe"]["register"]
    assert reg["totals"]["nbv_closing"] == "12475000.00" and reg["difference"] == "0.00"
    assert not cats(exc).get(ck.SCHEDULE_MISMATCH)


def test_provision_rates_when_configured():
    t = default_template()
    t["loan_classification"]["provision_rates"] = {"Performing": "0.01", "Watch": "0.05", "Loss": "1"}
    r, _ = build(template=t, portfolio=portfolio())
    by = {c["class"]: c for c in next(x for x in r["schedules"] if x["code"] == "loans")["portfolio"]["by_class"]}
    assert by["Performing"]["required_provision"] == "571800.00"
    assert by["Watch"]["required_provision"] == "575000.00"
    assert by["Loss"]["required_provision"] == "1400000.00"


def test_portfolio_disagreeing_with_ledger_is_flagged():
    p = portfolio()
    p = en.PortfolioInput(p.id, p.label, p.as_at, p.loans[:-1])
    _, exc = build(portfolio=p)
    mism = cats(exc)[ck.SCHEDULE_MISMATCH]
    assert any(e["amount"] == "-2000000.00" for e in mism)


def test_indicators():
    r, _ = build(portfolio=portfolio())
    ind = {i["code"]: i["value"] for i in r["indicators"]}
    assert ind == fx.EXPECTED["indicators"]


def test_segments_by_branch_and_filters():
    r, _ = build()
    seg = r["segments"]
    assert seg["dimension"] == "dimension_1"
    rows = {x["value"]: x for x in seg["rows"]}
    for branch, exp in fx.EXPECTED["segments_branch"].items():
        for k, v in exp.items():
            assert rows[branch][k] == v, (branch, k)
    r2, _ = build(filters={"dimension_1": "NKR"})
    assert lines(r2, "sci")["NET_SURPLUS"]["current"] == "523000.00"


# --- checks ------------------------------------------------------------------------------------------------------
def test_unmapped_account_is_reported_and_left_out():
    r, exc = build(mapping=mapping(**{"1040": None}))
    assert lines(r, "sfp")["CASH"]["current"] == "7056000.00"
    c = cats(exc)
    assert [e["account_no"] for e in c[ck.UNMAPPED_ACCOUNT] if e["severity"] == "high"] == ["1040"]
    assert c[ck.SFP_OUT_OF_BALANCE][0]["amount"] == "-608000.00"
    assert c[ck.CASH_FLOW_UNRECONCILED]


def test_suggested_mapping_flagged_until_confirmed():
    _, exc = build(mapping=mapping(**{"5330": en.MapEntry("OTHER_OPERATING_EXPENSES", "suggested", "low")}))
    unrev = cats(exc)[ck.UNREVIEWED_MAPPING]
    assert unrev[0]["account_no"] == "5330" and unrev[0]["severity"] == "high"


def test_inconsistent_classification_and_invalid_mapping():
    _, exc = build(mapping=mapping(**{"4210": en.MapEntry("RECEIVABLES"), "4310": en.MapEntry("TOTAL_ASSETS")}))
    c = cats(exc)
    assert c[ck.INCONSISTENT_CLASSIFICATION][0]["account_no"] == "4210"
    assert c[ck.INVALID_MAPPING][0]["account_no"] == "4310"


def test_unexpected_balances():
    ds = q1_dataset()
    extra = en.Balance("x", "1030", "Bank", D(0), D(0), D("6000000.00"), D("-6000000.00"), {}, 1)
    contra = en.Balance("y", "2010", "Deposits", D(0), D("6000000.00"), D(0), D("6000000.00"), {}, 2)
    ds = en.DatasetInput(**{**ds.__dict__, "balances": ds.balances + (extra, contra)})
    _, exc = build(current=ds)
    accts = {e["account_no"] for e in cats(exc).get(ck.UNEXPECTED_BALANCE, [])}
    assert "1030" in accts          # an overdrawn bank account mapped to cash
    assert "1290" not in accts      # the loan loss allowance is a contra asset: a credit balance is expected
    assert "1590" not in accts      # so is accumulated depreciation inside property and equipment


def test_opening_balances_checked_against_prior_closing():
    q4 = q4_dataset()
    bals = tuple(en.Balance(**{**b.__dict__, "closing": b.closing + D("500.00")}) if b.account_no == "1020" else b
                 for b in q4.balances)
    _, exc = build(comparative=en.DatasetInput(**{**q4.__dict__, "balances": bals}))
    om = cats(exc)[ck.OPENING_MISMATCH]
    assert [(e["account_no"], e["amount"]) for e in om] == [("1020", "-500.00")]
    # Retained earnings differ by the 2025 surplus closed at year end; that is not reported.
    _, exc2 = build()
    assert not cats(exc2).get(ck.OPENING_MISMATCH)


def test_closing_entries_detected():
    ds = q1_dataset(dims=False)
    is_accts = {no for no, code in fx.MAPPING.items() if no.startswith(("4", "5"))}
    bals = []
    for b in ds.balances:
        if b.account_no in is_accts:  # the year-end close posts the opposite of each income statement balance
            net = b.debit - b.credit
            b = en.Balance(**{**b.__dict__, "debit": b.debit + (-net if net < 0 else 0),
                              "credit": b.credit + (max(0, net)), "closing": D(0)})
        bals.append(b)
    ds = en.DatasetInput(**{**ds.__dict__, "balances": tuple(bals)})
    _, exc = build(current=ds, comparative=None)
    assert cats(exc)[ck.CLOSING_ENTRIES]


def test_comparative_and_budget_period_checks():
    q4 = q4_dataset()
    overlapping = en.DatasetInput(**{**q4.__dict__, "period_end": date(2026, 1, 15)})
    _, exc = build(comparative=overlapping)
    assert any("overlaps" in e["title"] for e in cats(exc)[ck.INVALID_PERIOD])
    bud = budget_dataset()
    _, exc = build(budget=en.DatasetInput(**{**bud.__dict__, "period_end": date(2026, 2, 28)}))
    assert any("Budget" in e["title"] for e in cats(exc)[ck.INVALID_PERIOD])
    _, exc = build(comparative=None)
    assert cats(exc)[ck.MISSING_COMPARATIVE]


def test_decimal_precision():
    bals = (en.Balance("a", "1010", "Cash", D("0.10"), D("0.20"), D("0"), D("0.30"), {}, 1),
            en.Balance("b", "3210", "RE", D("-0.10"), D("0"), D("0.20"), D("-0.30"), {}, 2),
            en.Balance("c", "1020", "Bank", D("123456789012.34"), D("0.01"), D(0), D("123456789012.35"), {}, 3),
            en.Balance("d", "2010", "Deposits", D("-123456789012.34"), D(0), D("0.01"), D("-123456789012.35"), {}, 4))
    ds = en.DatasetInput("p", "P", "actual", "trial_balance", *Q1, True, True, True, bals)
    r, _ = build(current=ds, comparative=None, budget=None)
    sfp = lines(r, "sfp")
    assert sfp["CASH"]["current"] == "123456789012.65"
    assert sfp["TOTAL_ASSETS"]["current"] == sfp["TOTAL_LIABILITIES_AND_EQUITY"]["current"]
    assert r["summary"]["sfp_difference"] == "0.00"


def test_engine_is_deterministic():
    a, ea = build(assets=assets(), portfolio=portfolio())
    b, eb = build(assets=assets(), portfolio=portfolio())
    assert a == b and ea == eb


# --- template ------------------------------------------------------------------------------------------------------
def test_default_template_is_valid():
    assert template_problems(default_template()) == []


@pytest.mark.parametrize("mutate,expected", [
    (lambda t: t["statements"]["sfp"]["lines"].pop(), "TOTAL_LIABILITIES_AND_EQUITY"),
    (lambda t: next(ln for ln in t["statements"]["sci"]["lines"] if ln["code"] == "OPERATING_EXPENSES")
     ["sum_of"].append("PERSONNEL"), "more than once"),
    (lambda t: next(ln for ln in t["statements"]["sfp"]["lines"] if ln["code"] == "PPE").pop("noncash_offset"),
     "DEPRECIATION"),
    (lambda t: next(ln for ln in t["statements"]["sfp"]["lines"] if ln["code"] == "TOTAL_CURRENT_ASSETS")
     ["sum_of"].append("TOTAL_ASSETS"), "itself"),
    (lambda t: t["loan_classification"]["bands"].reverse(), "bands"),
    (lambda t: t["statements"]["sfp"]["lines"].append({"code": "CASH", "label": "Dup", "kind": "line",
                                                         "nature": "asset"}), "more than once"),
])
def test_template_problems_are_found(mutate, expected):
    t = copy.deepcopy(default_template())
    mutate(t)
    problems = template_problems(t)
    assert any(expected in p for p in problems), problems
