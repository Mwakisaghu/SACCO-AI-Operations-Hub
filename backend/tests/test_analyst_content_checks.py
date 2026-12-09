"""Financial Analyst: instructions and skills loading, skill selection, and the integrity checks (no AI)."""

from __future__ import annotations

import shutil

import pytest

from app.agents.financial_analyst import content as c
from app.agents.financial_analyst.checks import check_result
from app.core.errors import ServiceUnavailable, ValidationFailed
from tests.analyst_helpers import balanced_model

SKILLS = ["financial-performance-analysis", "budget-vs-actual", "cash-flow-forecasting", "three-statement-model",
          "sacco-financial-health", "financial-risk-analysis", "management-reporting"]


# --- loading -------------------------------------------------------------------------------------------------
def test_instructions_and_seven_skills_load():
    content = c.load_content()
    assert "Missing is not zero" in content.instructions and len(content.instructions_sha256) == 64
    assert [s.name for s in content.ordered()] == SKILLS
    for s in content.ordered():
        assert s.title and s.description and s.body and s.outputs, s.name
        assert s.quick_action in c.QUICK_ACTIONS, s.name
    assert {s.quick_action for s in content.ordered()} == set(c.QUICK_ACTIONS)


def test_front_matter_parsing():
    meta, body = c.parse_front_matter("---\nname: x-y\nkeywords: [a, b c]  # note\norder: 5\n---\n# Body\n")
    assert meta == {"name": "x-y", "keywords": ("a", "b c"), "order": 5} and body == "# Body\n"
    assert c.parse_front_matter("no front matter") == ({}, "no front matter")


def test_edited_skill_is_used_on_next_load(tmp_path):
    shutil.copytree(c.content_dir(), tmp_path / "fa")
    before = c.load_content(tmp_path / "fa").skills["budget-vs-actual"].sha256
    p = tmp_path / "fa/skills/budget-vs-actual/SKILL.md"
    p.write_text(p.read_text() + "\nExtra step.\n")
    after = c.load_content(tmp_path / "fa").skills["budget-vs-actual"]
    assert after.sha256 != before and "Extra step." in after.body


def test_missing_instructions_file_is_reported(tmp_path):
    with pytest.raises(ServiceUnavailable, match="instructions file is missing"):
        c.load_content(tmp_path)


def test_duplicate_skill_names_are_rejected(tmp_path):
    shutil.copytree(c.content_dir(), tmp_path / "fa")
    shutil.copytree(tmp_path / "fa/skills/budget-vs-actual", tmp_path / "fa/skills/copy")
    with pytest.raises(ValidationFailed, match="Two skills"):
        c.load_content(tmp_path / "fa")


# --- selection -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("quick", "expected"), [
    ("performance", ["financial-performance-analysis"]),
    ("budget", ["budget-vs-actual"]),
    ("cash_flow", ["cash-flow-forecasting"]),
    ("three_statement", ["three-statement-model"]),
    ("health", ["sacco-financial-health"]),
    ("risk", ["financial-risk-analysis"]),
    ("management_report", ["financial-performance-analysis", "budget-vs-actual", "financial-risk-analysis",
                           "management-reporting"]),
])
def test_quick_actions_select_skills(quick, expected):
    skills, reason = c.select_skills(c.load_content(), c.QUICK_ACTIONS[quick], quick)
    assert [s.name for s in skills][:len(expected)] == expected or set(expected) <= {s.name for s in skills}
    assert expected[-1] in {s.name for s in skills} and "quick action" in reason


@pytest.mark.parametrize(("request_text", "expected"), [
    ("Compare actual results with the budget and explain variances", "budget-vs-actual"),
    ("Forecast our cash and liquidity for the next six months", "cash-flow-forecasting"),
    ("Build a three-statement model for 2027", "three-statement-model"),
    ("What are our capital adequacy and liquidity ratios against SASRA?", "sacco-financial-health"),
    ("What are the main risks in our loan arrears?", "financial-risk-analysis"),
    ("Prepare the board pack for November", "management-reporting"),
])
def test_keywords_select_skills(request_text, expected):
    skills, _ = c.select_skills(c.load_content(), request_text)
    assert expected in [s.name for s in skills]


def test_quick_action_with_its_own_wording_loads_only_its_skill():
    content = c.load_content()
    skills, _ = c.select_skills(content, c.QUICK_ACTIONS["budget"], "budget")
    assert [s.name for s in skills] == ["budget-vs-actual"]
    skills, _ = c.select_skills(content, "Budget variances and the cash forecast", "budget")
    assert {"budget-vs-actual", "cash-flow-forecasting"} <= {s.name for s in skills}


def test_default_and_explicit_selection():
    content = c.load_content()
    skills, reason = c.select_skills(content, "Hello")
    assert [s.name for s in skills] == ["financial-performance-analysis"] and "default" in reason
    skills, _ = c.select_skills(content, "anything", requested=["sacco-financial-health", "budget-vs-actual"])
    assert [s.name for s in skills] == ["budget-vs-actual", "sacco-financial-health"]
    with pytest.raises(ValidationFailed):
        c.select_skills(content, "x", requested=["no-such-skill"])
    with pytest.raises(ValidationFailed):
        c.select_skills(content, "x", "no_such_action")


def test_system_prompt_holds_instructions_selected_skills_and_contract():
    content = c.load_content()
    skills, _ = c.select_skills(content, "", "budget")
    prompt = c.system_prompt(content, skills, "CONTRACT")
    assert prompt.startswith("# Financial Analyst: global instructions")
    assert '<skill name="budget-vs-actual"' in prompt and "Three-Statement" not in prompt
    assert prompt.rstrip().endswith("CONTRACT")


# --- checks --------------------------------------------------------------------------------------------------
FACTS = {"period": {"end": "2026-03-31"}, "data_available": ["trial_balance", "chart_of_accounts"], "data_missing": [],
         "trial_balance": {"rows": [["1010", "100.00", "50.00", "20.00", "130.00"],
                                    ["1020", "200.00", "0.00", "0.00", "200.00"],
                                    ["4010", "0.00", "0.00", "500.00", "-500.00"]]}}


def base(**kw):
    r = {"title": "t", "executive_summary": "s", "limitations": []}
    r.update(kw)
    return r


def codes(result, required=frozenset(), facts=FACTS):
    return [f["code"] for f in check_result(result, facts, set(required)) if f["severity"] == "error"]


def test_traceability():
    m = {"name": "Cash", "value": 330.0, "basis": "actual", "measure": "closing", "source_accounts": ["1010", "1020"]}
    assert codes(base(key_metrics=[m])) == []
    assert codes(base(key_metrics=[{**m, "value": 331.5}])) == ["not_traceable"]
    assert codes(base(key_metrics=[{**m, "source_accounts": ["9999"]}])) == ["unknown_account"]
    income = {"name": "Income", "value": 500.0, "basis": "actual", "measure": "movement", "source_accounts": ["4010"]}
    assert codes(base(key_metrics=[income])) == []  # credit movement, presented positive
    assert codes(base(key_metrics=[{**m, "basis": "projected", "value": 1}])) == []  # projections are not traced


def test_ratio_and_variance_arithmetic():
    ok = {"name": "ROA", "value": 2.5, "unit": "%", "numerator": 25.0, "denominator": 1000.0}
    assert codes(base(ratios=[ok])) == []
    assert codes(base(ratios=[{**ok, "value": 3.5}])) == ["ratio_arithmetic"]
    assert codes(base(ratios=[{**ok, "denominator": 0.0}])) == ["ratio_zero"]
    assert codes(base(ratios=[{**ok, "unit": "x", "value": 0.025}])) == []
    v = {"line": "Income", "actual": 110.0, "budget": 100.0, "variance": 10.0, "variance_pct": 10.0}
    assert codes(base(budget_variances=[v])) == []
    assert codes(base(budget_variances=[{**v, "variance": 12.0}])) == ["variance_arithmetic"]
    assert codes(base(budget_variances=[{**v, "budget": -100.0, "actual": -110.0, "variance": -10.0,
                                         "variance_pct": -10.0}])) == []


def test_cash_forecast_rollforward_and_continuity():
    periods = [{"label": "Apr", "opening": 100.0, "inflows": 50.0, "outflows": 30.0, "closing": 120.0,
                "inflow_lines": {"repayments": 50.0}},
               {"label": "May", "opening": 120.0, "inflows": 10.0, "outflows": 40.0, "closing": 90.0}]
    cf = {"scenarios": [{"scenario": "base", "periods": periods}]}
    assert codes(base(cash_forecast=cf)) == []
    periods[1]["opening"] = 125.0
    periods[1]["closing"] = 95.0
    assert codes(base(cash_forecast=cf)) == ["cash_continuity"]
    periods[0]["closing"] = 130.0
    assert "cash_rollforward" in codes(base(cash_forecast=cf))


def test_model_links_and_balancing():
    assert codes(base(model=balanced_model())) == []
    assert codes(base(model=balanced_model(imbalance=10.0))) == ["balance_sheet"]
    m = balanced_model()
    m["cash_flow"]["closing_cash"] = [560.0, 630.0]
    found = codes(base(model=m))
    assert "cash_link" in found and "cash_flow_identity" in found
    m = balanced_model()
    m["cash_flow"]["opening_cash"][1] = 570.0
    assert "cash_continuity" in codes(base(model=m))
    m = balanced_model()
    m["financial_position"]["equity"].append({"label": "Balancing figure", "values": [0.0, 0.0]})
    assert "balancing_figure" in codes(base(model=m))
    m = balanced_model()
    m["income_statement"][2]["values"] = [70.0, 66.0]
    assert "model_total" in codes(base(model=m))
    m = balanced_model()
    m["income_statement"][0]["values"] = [100.0]
    assert "model_shape" in codes(base(model=m))
    m = balanced_model()
    m["links"]["retained_earnings"][1] = 700.0
    warnings = [f["code"] for f in check_result(base(model=m), FACTS, set()) if f["severity"] == "warning"]
    assert "retained_earnings" in warnings


def test_actual_model_lines_trace_to_trial_balance():
    m = balanced_model()
    m["periods"][0] = {"label": "Mar 2026", "end": "2026-03-31", "kind": "actual"}
    m["financial_position"]["assets"][0]["source_accounts"] = ["1010", "1020"]
    m["financial_position"]["assets"][0]["values"][0] = 330.0
    m["financial_position"]["total_assets"][0] = 1330.0
    m["financial_position"]["liabilities"][0]["values"][0] = 670.0
    m["financial_position"]["total_liabilities"][0] = 670.0
    m["links"]["cash_balance_sheet"][0] = 330.0
    m["cash_flow"].update(opening_cash=[270.0, 330.0], closing_cash=[330.0, 626.0], net_change=[60.0, 296.0],
                          net_operating=[60.0, 296.0])
    m["cash_flow"]["operating"][0]["values"] = [60.0, 296.0]
    assert "not_traceable" not in codes(base(model=m))
    m["financial_position"]["assets"][0]["source_accounts"] = ["1010"]
    assert "not_traceable" in codes(base(model=m))


def test_completeness():
    assert codes({"title": "t", "executive_summary": ""}) == ["incomplete"]
    assert codes(base(), required={"ratios"}) == ["incomplete"]
    # A budget analysis without a budget cannot fill budget_variances; limitations must explain it instead.
    assert codes(base(limitations=["No budget"]), required={"budget_variances"}) == []
    missing = {**FACTS, "data_missing": ["budget"]}
    assert codes(base(limitations=[]), facts=missing) == ["incomplete"]
