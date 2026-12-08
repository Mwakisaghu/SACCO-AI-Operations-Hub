"""Financial analyst domain tests (no database): indicators, the three-statement forecast, scenarios, budget
analysis, observations and schedules. Expected values were worked out by hand from tests/fr_fixtures.py and are
written out in the comments, independently of the code under test."""

from __future__ import annotations

import copy
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.agents.financial_reporting.analyst.domain import analysis as an
from app.agents.financial_reporting.analyst.domain import forecast as fc
from app.agents.financial_reporting.analyst.domain import kpis as kp
from app.agents.financial_reporting.analyst.models import FaSchedule
from app.agents.financial_reporting.analyst.services.monitoring import next_run
from app.agents.financial_reporting.domain.template import default_template
from tests import fr_fixtures as fx
from tests.test_fr_engine import assets, budget_dataset, build, portfolio

D = Decimal
LOANS = [{"balance": str(x[3]), "days_in_arrears": x[4]} for x in fx.LOANS]


@pytest.fixture(scope="module")
def results():
    res, _ = build(budget=budget_dataset(), assets=assets(), portfolio=portfolio())
    return res


def kpi(rows, code):
    return next(r for r in rows if r["code"] == code)


# --- indicators -------------------------------------------------------------------------------------------------
def test_indicators_match_hand_calculation(results):
    rows = kp.compute(kp.default_kpis(), results, loans=LOANS)
    # ROA: 161,700 x 12/3 = 646,800 / ((105,910,000 + 104,204,000) / 2 = 105,057,000) = 0.6157% -> 0.62
    assert kpi(rows, "roa")["value"] == "0.62"
    assert kpi(rows, "roa")["annualised_numerator"] == "646800.00"
    # ROE: 646,800 / ((12,900,000 + 12,761,700) / 2 = 12,830,850) = 5.04%
    assert kpi(rows, "roe")["value"] == "5.04"
    # NIM: 2,426,500 x 4 = 9,706,000 / ((79,500,000 + 85,080,000) / 2 = 82,290,000) = 11.79%
    assert kpi(rows, "net_interest_margin")["value"] == "11.79"
    # Loan yield: 3,712,500 x 4 = 14,850,000 / ((73,000,000 + 78,580,000) / 2 = 75,790,000) = 19.59%
    assert kpi(rows, "loan_yield")["value"] == "19.59"
    # Cost of funds: 1,286,000 x 4 = 5,144,000 / ((86,200,000 + 89,800,000) / 2 = 88,000,000) = 5.85%
    assert kpi(rows, "cost_of_funds")["value"] == "5.85"
    # Operating expense ratio: 2,273,500 x 4 = 9,094,000 / 105,057,000 = 8.66%
    assert kpi(rows, "operating_expense_ratio")["value"] == "8.66"
    # Cost to income: 2,273,500 / 2,799,500 = 81.21%
    assert kpi(rows, "cost_to_income")["value"] == "81.21"
    # Loan to deposit: 78,580,000 / 86,300,000 = 91.05%
    assert kpi(rows, "loan_to_deposit")["value"] == "91.05"
    # Liquidity: (7,664,000 + 5,000,000) / (6,650,000 + 1,642,300) = 152.72%
    assert kpi(rows, "liquidity")["value"] == "152.72"
    # Institutional capital: (2,600,000 + 2,981,700) / 104,204,000 = 5.36%
    assert kpi(rows, "institutional_capital_to_assets")["value"] == "5.36"
    # PAR 30: loans > 30 days: 7.5m + 5.5m + 3.0m + 1.4m + 2.0m = 19,400,000 / 78,580,000 = 24.69%
    assert kpi(rows, "par30")["value"] == "24.69" and kpi(rows, "par30")["loans_at_risk"] == 5
    # PAR 90: 5.5m + 3.0m + 1.4m = 9,900,000 / 78,580,000 = 12.60%
    assert kpi(rows, "par90")["value"] == "12.60"
    assert kpi(rows, "npl_ratio")["value"] == "12.60"
    # Provision coverage: 2,380,000 / 9,900,000 = 24.04%
    assert kpi(rows, "provision_coverage")["value"] == "24.04"
    # Comparative period uses closing balances (no opening) and says so for averages.
    assert kpi(rows, "cost_to_income")["comparative"] == "75.76"  # 1,800,000 / 2,376,000
    assert kpi(rows, "liquidity")["status"] == "unverified" and "SASRA" in kpi(rows, "liquidity")["definition"]


def test_indicators_report_missing_data_instead_of_guessing(results):
    r = copy.deepcopy(results)
    r["schedules"] = [s for s in r["schedules"] if not s.get("portfolio")]
    rows = kp.compute(kp.default_kpis(), r, loans=None)
    assert kpi(rows, "par30")["value"] is None and "loan portfolio" in kpi(rows, "par30")["unavailable"]
    assert kpi(rows, "npl_ratio")["value"] is None
    custom = [{"code": "x", "label": "X", "kind": "ratio", "numerator": ["NOPE"], "numerator_basis": "period",
               "denominator": ["TOTAL_ASSETS"], "denominator_basis": "closing"}]
    out = kp.compute(custom, results)
    assert out[0]["value"] is None and "NOPE" in out[0]["unavailable"]


def test_indicator_definitions_are_validated():
    codes = {"TOTAL_ASSETS", "NET_SURPLUS"}
    assert kp.kpi_problems([], codes)
    bad = [{"code": "a", "label": "A", "kind": "ratio", "numerator": ["NET_SURPLUS"], "numerator_basis": "sometimes",
            "denominator": ["MISSING"], "denominator_basis": "closing"},
           {"code": "a", "label": "", "kind": "portfolio", "metric": "par", "days": 0}]
    p = kp.kpi_problems(bad, codes)
    assert any("numerator_basis" in x for x in p) and any("MISSING" in x for x in p)
    assert any("used more than once" in x for x in p) and any("days" in x for x in p)
    good = [{"code": "roa2", "label": "ROA", "kind": "ratio", "numerator": ["NET_SURPLUS"], "numerator_basis": "period",
             "denominator": ["TOTAL_ASSETS"], "denominator_basis": "average", "annualise": True}]
    assert kp.kpi_problems(good, codes) == []


# --- forecast ---------------------------------------------------------------------------------------------------
HAND = {"loan_yield_pct": 18, "fee_income_monthly": 100000, "fee_income_growth_pct": 0, "other_income_monthly": 0,
        "non_operating_monthly": 0, "cost_of_funds_pct": 6, "personnel_monthly": 450000,
        "administrative_monthly": 100000, "other_opex_monthly": 50000, "opex_growth_pct": 0,
        "impairment_rate_pct": "1.2", "loan_disbursements_monthly": 2000000, "loan_repayment_rate_pct": 24,
        "loan_repayment_change_pct": 0, "deposit_growth_pct": 12, "savings_growth_pct": 6,
        "savings_withdrawal_shock_pct": 0, "share_capital_growth_pct": 0, "borrowings_repayment_monthly": 200000,
        "depreciation_rate_pct": 12, "capex_monthly": 100000, "tax_rate_pct": 30, "dividends_amount": 50000}


def base(results, **kw):
    return fc.base_from_run(default_template(), results, **kw)


def hand_assumptions(results, **changes):
    derived, _ = fc.derive_assumptions(base(results))
    return fc.apply_scenario(derived, [], {**HAND, **changes}, "Test")


def lines(period, st):
    return {ln["code"]: ln["amount"] for ln in period[st]}


def test_one_month_projection_matches_hand_calculation(results):
    out = fc.project(base(results), hand_assumptions(results), "monthly", 1)
    p = out["periods"][0]
    assert (p["label"], p["start"], p["end"], p["kind"]) == ("Apr 2026", "2026-04-01", "2026-04-30", "projection")
    sci, sfp = lines(p, "sci"), lines(p, "sfp")
    # Interest income 18% x 78,580,000 / 12; interest expense 6% x 89,800,000 / 12
    assert sci["INTEREST_INCOME"] == "1178700.00" and sci["INTEREST_EXPENSE"] == "-449000.00"
    assert sci["IMPAIRMENT"] == "-78580.00"            # 1.2% x 78,580,000 / 12
    assert sci["DEPRECIATION"] == "-115750.00"         # 12% x 11,575,000 / 12
    assert sci["SURPLUS_BEFORE_TAX"] == "35370.00"
    assert sci["TAX_EXPENSE"] == "-10611.00"           # 30% x 35,370
    assert sci["NET_SURPLUS"] == "24759.00"
    assert sfp["CASH"] == "7934439.00"                 # 7,664,000 + 270,439
    assert D(sfp["LOANS_CURRENT"]) + D(sfp["LOANS_NONCURRENT"]) == D("79008400.00")  # +2,000,000 - 1,571,600
    assert sfp["LOAN_PROVISION"] == "-2458580.00"      # 2,380,000 + 78,580
    assert sfp["PPE"] == "11559250.00"                 # 11,575,000 + 100,000 - 115,750
    assert sfp["MEMBER_DEPOSITS"] == "80446500.00" and sfp["MEMBER_SAVINGS"] == "6683250.00"
    assert sfp["BORROWINGS_NONCURRENT"] == "3300000.00"
    assert sfp["RETAINED_EARNINGS"] == "2931700.00"    # 2,820,000 + 161,700 closed - 50,000 dividends
    assert sfp["CURRENT_SURPLUS"] == "24759.00"
    assert sfp["TOTAL_ASSETS"] == sfp["TOTAL_LIABILITIES_AND_EQUITY"] == "104808509.00"
    cf = p["cash_flow"]
    assert cf["net_operating"] == "620439.00" and cf["net_investing"] == "-100000.00"
    assert cf["net_financing"] == "-250000.00" and cf["net_change"] == "270439.00"
    labels = {i["label"]: i["amount"] for i in cf["operating"]}
    assert labels["Add back: depreciation and amortisation"] == "115750.00"
    assert labels["Add back: impairment and provision expenses"] == "78580.00"
    assert any(i["amount"] == "-50000.00" for i in cf["financing"])  # dividends
    c = p["checks"]
    assert c["tb_balanced"] and c["sfp_balanced"] and c["cash_flow_reconciled"] and c["cash_matches_balance_sheet"]
    assert out["summary"]["all_checks_passed"] is True
    # Every posting is balanced and traceable to its driver.
    drivers = {x["driver"] for x in p["postings"]}
    assert {"loan_yield_pct", "loan_disbursements_monthly", "dividends_amount", "capex_monthly"} <= drivers


def test_statements_stay_integrated_over_many_periods(results):
    a = hand_assumptions(results)
    out = fc.project(base(results), a, "quarterly", 8)
    prev_equity = D("12761700.00")
    prev_cash = D("7664000.00")
    for i, p in enumerate(out["periods"]):
        sfp, sci, cf = lines(p, "sfp"), lines(p, "sci"), p["cash_flow"]
        assert p["checks"]["sfp_balanced"] and p["checks"]["cash_flow_reconciled"], p["label"]
        assert D(cf["opening_cash"]) == prev_cash and D(cf["closing_cash_reported"]) == D(sfp["CASH"])
        # Equity moves by the surplus, share capital movement and dividends only.
        div = D("50000") if i == 0 else 0
        assert D(sfp["TOTAL_EQUITY"]) == prev_equity + D(sci["NET_SURPLUS"]) - div
        prev_equity, prev_cash = D(sfp["TOTAL_EQUITY"]), D(sfp["CASH"])
    assert [p["label"] for p in out["periods"]][:2] == ["Apr-Jun 2026", "Jul-Sep 2026"]
    assert out["periods"][-1]["end"] == "2028-03-31"


def test_derived_assumptions_state_their_basis(results):
    derived, limits = fc.derive_assumptions(base(results))
    by = {a["code"]: a for a in derived}
    assert by["loan_yield_pct"]["value"] == "19.59" and by["loan_yield_pct"]["source"] == "derived"
    assert by["cost_of_funds_pct"]["value"] == "5.85"
    assert by["fee_income_monthly"]["value"] == "117333.33"          # 352,000 / 3
    assert by["tax_rate_pct"]["value"] == "30.00"                    # 69,300 / 231,000
    assert by["borrowings_repayment_monthly"]["value"] == "166666.67"
    assert by["opex_growth_pct"]["source"] == "default" and "No growth" in by["opex_growth_pct"]["basis"]
    # Net-only loan movements: repayments cannot be derived and the limitation is stated.
    assert by["loan_repayment_rate_pct"]["value"] == "0.00"
    assert any("Gross loan disbursements and repayments are not in the data" in x for x in limits)
    # With gross flows (G/L entries), disbursements and repayments come from debits and credits.
    gross = base(results, loan_flows={"debits": "14700000.00", "credits": "9120000.00", "gross": True},
                 capex=D("420000"))
    d2 = {a["code"]: a for a in fc.derive_assumptions(gross)[0]}
    assert d2["loan_disbursements_monthly"]["value"] == "4900000.00"  # 14,700,000 / 3
    assert d2["loan_repayment_rate_pct"]["value"] == "49.97"          # 9,120,000 x 4 / 73,000,000
    assert d2["capex_monthly"]["value"] == "140000.00"                # register additions 420,000 / 3


def test_budget_basis_uses_budget_run_rate(results):
    b = base(results, budget={ln["code"]: ln["budget"] for ln in results["statements"]["sci"]["lines"]
                              if ln.get("budget") is not None})
    d = {a["code"]: a for a in fc.derive_assumptions(b, "budget")[0]}
    assert d["other_opex_monthly"]["value"] == "100000.00"           # budget 300,000 / 3
    assert "budget 2026-01-01" in d["other_opex_monthly"]["basis"]
    _, limits = fc.derive_assumptions(base(results), "budget")
    assert any("no budget" in x for x in limits)


def test_scenarios_change_outcomes_in_the_expected_direction(results):
    derived = hand_assumptions(results)
    b = base(results)
    res = {}
    for code, p in fc.PRESETS.items():
        a = fc.apply_scenario(derived, p["adjustments"], {}, p["name"])
        res[code] = fc.project(b, a, "monthly", 12)["summary"]
    assert D(res["optimistic"]["total_net_surplus"]) > D(res["base"]["total_net_surplus"]) \
        > D(res["pessimistic"]["total_net_surplus"])
    assert all(r["all_checks_passed"] for r in res.values())
    # A 10% fall in repayments: more loans outstanding, less cash.
    lower = fc.project(b, fc.apply_scenario(derived, [], {"loan_repayment_change_pct": -10}, "x"), "monthly", 3)
    same = fc.project(b, derived, "monthly", 3)
    assert D(lower["summary"]["closing_cash"]) < D(same["summary"]["closing_cash"])
    assert D(lower["summary"]["closing_gross_loans"]) > D(same["summary"]["closing_gross_loans"])
    # Scenario inputs are recorded with what they changed.
    opt = fc.apply_scenario(derived, fc.PRESETS["optimistic"]["adjustments"], {}, "Optimistic case")
    dep = next(a for a in opt if a["code"] == "deposit_growth_pct")
    assert dep["value"] == "14.00" and dep["source"] == "scenario" and "illustrative" in dep["basis"]


def test_projected_cash_can_go_negative_and_is_reported(results):
    a = hand_assumptions(results, loan_disbursements_monthly=9000000, loan_repayment_rate_pct=0)
    out = fc.project(base(results), a, "monthly", 3)
    assert out["summary"]["cash_shortfall"] is True and D(out["summary"]["min_cash"]) < 0
    assert out["summary"]["all_checks_passed"] is True  # cash is a result, never a plug


def test_forecast_needs_balanced_base_and_valid_assumptions(results):
    r = copy.deepcopy(results)
    r["summary"]["sfp_balanced"] = False
    with pytest.raises(fc.ForecastError, match="does not balance"):
        fc.project(fc.base_from_run(default_template(), r), hand_assumptions(results), "monthly", 1)
    with pytest.raises(fc.ForecastError, match="at most 100"):
        fc.apply_scenario(hand_assumptions(results), [], {"tax_rate_pct": 150}, "x")
    with pytest.raises(fc.ForecastError, match="Unknown assumption"):
        fc.apply_scenario(hand_assumptions(results), [], {"made_up": 1}, "x")
    with pytest.raises(fc.ForecastError, match="periods"):
        fc.project(base(results), hand_assumptions(results), "monthly", 61)


def test_actuals_and_projections_are_kept_apart(results):
    act = fc.actual_block(base(results))
    assert act["kind"] == "actual" and act["label"].startswith("Actual")
    assert {ln["code"]: ln["amount"] for ln in act["sfp"]}["TOTAL_ASSETS"] == "104204000.00"
    out = fc.project(base(results), hand_assumptions(results), "monthly", 2)
    assert all(p["kind"] == "projection" for p in out["periods"])


# --- budget analysis and observations ------------------------------------------------------------------------------
def test_budget_analysis_and_full_year(results):
    t = an.Thresholds()
    b = an.budget_analysis(results, t)
    by = {x["code"]: x for x in b["lines"]}
    # Other operating expenses: actual (410,000) against budget (300,000): variance (110,000), -36.7%, unfavourable.
    o = by["OTHER_OPERATING_EXPENSES"]
    assert (o["variance"], o["variance_pct"], o["favourable"], o["significant"]) == ("-110000.00", "-36.7", False, True)
    assert "OTHER_OPERATING_EXPENSES" in b["unfavourable"]
    assert by["NET_SURPLUS"]["variance"] == "1700.00" and by["NET_SURPLUS"]["favourable"]
    annual = {"period": {"start": "2026-01-01", "end": "2026-12-31", "label": "FY2026"}, "fiscal_year_start":
              "2026-01-01", "months_elapsed": 3, "lines": {"NET_SURPLUS": "800000.00", "OPERATING_EXPENSES":
                                                           "-9000000.00"}}
    fy = an.budget_analysis(results, t, annual=annual)["full_year"]
    ns = next(x for x in fy["lines"] if x["code"] == "NET_SURPLUS")
    # Year to date 161,700 / 3 x 12 = 646,800 projected against 800,000: not on track; utilisation 20.2%.
    assert (ns["ytd_actual"], ns["projected_year_end"], ns["utilisation_pct"], ns["on_track"]) == (
        "161700.00", "646800.00", "20.2", False)
    assert an.budget_analysis({**results, "budget_period": None}, t)["available"] is False


def test_observations_rest_on_evidence(results):
    t = an.Thresholds()
    figs = an.key_figures(results)
    assert figs["total_income"]["current"] == "4100500.00" and figs["total_expenditure"]["current"] == "3938800.00"
    k = kp.compute(kp.default_kpis(), results, loans=LOANS)
    obs = {o["key"]: o for o in an.observations(results, figs, k, an.budget_analysis(results, t), t,
                                                {"high": 0})}
    e = obs["expense_increase:OPERATING_EXPENSES"]
    assert e["direction"] == "risk" and "26.3%" in e["detail"] and e["refs"] == ["OPERATING_EXPENSES"]
    assert any(ev["value"] == "2273500.00" for ev in e["evidence"])
    assert obs["cash_decline"]["severity"] == "high"          # 15,300,000 -> 7,664,000 (-49.9%)
    assert obs["portfolio_quality:par30"]["severity"] == "high"
    assert obs["growth:member_deposits"]["direction"] == "positive"
    assert "budget_unfavourable:OTHER_OPERATING_EXPENSES" in obs and "budget_surplus_ahead" in obs
    assert "data_quality:high_exceptions" not in obs
    # Same inputs, same observations (deterministic).
    again = an.observations(results, figs, k, an.budget_analysis(results, t), t, {"high": 0})
    assert [o["key"] for o in again] == list(obs)
    # Raising the thresholds removes threshold-based observations.
    loose = an.Thresholds(movement_pct=D(50), cash_decline_pct=D(60), par30_max=D(50), npl_max=D(50),
                          capital_min=D(1), cost_to_income_max=D(90))
    keys = {o["key"] for o in an.observations(results, figs, k, an.budget_analysis(results, loose), loose)}
    assert not keys & {"expense_increase:OPERATING_EXPENSES", "cash_decline", "portfolio_quality:par30"}


# --- schedules ----------------------------------------------------------------------------------------------------
def test_next_run_times():
    nbo = ZoneInfo("Africa/Nairobi")
    after = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)  # Tuesday 09:00 in Nairobi
    s = FaSchedule(frequency="daily", time_of_day="07:00", weekday=0, day_of_month=1)
    assert next_run(s, after, nbo) == datetime(2026, 12, 9, 4, 0, tzinfo=UTC)
    s.time_of_day = "10:30"
    assert next_run(s, after, nbo) == datetime(2026, 12, 8, 7, 30, tzinfo=UTC)
    s.frequency, s.time_of_day = "weekly", "07:00"  # Mondays
    assert next_run(s, after, nbo) == datetime(2026, 12, 14, 4, 0, tzinfo=UTC)
    s.frequency, s.day_of_month = "monthly", 1
    assert next_run(s, after, nbo).date() == date(2027, 1, 1)
