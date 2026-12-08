"""Financial analyst through the API: monitoring and observation tracking, automatic analysis of new data,
schedules on the job runner, forecasts and versions, indicator definitions, reports, missing data and
organisation isolation. Data: tests/fr_fixtures.py (synthetic)."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pdfplumber
import pytest
from openpyxl import load_workbook
from sqlalchemy import select, text

from app.agents.financial_reporting.analyst.models import FaAnalysis, FaObservation, FaSchedule
from app.agents.financial_reporting.analyst.reports.workbook import ANALYSIS_SHEETS
from app.agents.financial_reporting.analyst.services.monitoring import periodic, run_for_organisation_code
from app.agents.financial_reporting.models import FrRun
from tests import fr_fixtures as fx
from tests.fr_helpers import BASE, Q1, full_run, upload

A = BASE + "/analyst"


def analyse(client, h):
    r = client.post(f"{A}/analyses", headers=h)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "completed", r.json()
    return r.json()["summary"]


def setting(client, h_admin, key, value):
    r = client.put("/api/v1/settings", headers=h_admin, json={"key": key, "value": value, "reason": "test"})
    assert r.status_code == 200, r.text


def pdf_text(content: bytes) -> str:
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def report(client, h, analysis_id, kind, **extra):
    r = client.post(f"{A}/analyses/{analysis_id}/reports", headers=h, json={"kind": kind, **extra})
    assert r.status_code == 201, r.text
    meta = r.json()
    d = client.get(f"{BASE}/reports/{meta['id']}/download", headers=h)
    assert d.status_code == 200
    return meta, d.content


def test_monitoring_tracks_observations_and_never_invents_movements(client, fr, db):
    h = fr["h"]
    full_run(client, fr)
    first = analyse(client, h)
    assert first["status"] == "completed"
    obs = client.get(f"{A}/observations?status=open", headers=h).json()
    keys = {o["key"] for o in obs}
    assert {"portfolio_quality:par30", "cash_decline", "expense_increase:OPERATING_EXPENSES"} <= keys
    a1 = client.get(f"{A}/analyses/{first['analysis_id']}", headers=h).json()
    assert a1["summary"]["new"] == len(a1["results"]["observations"]) == len(obs)
    assert a1["results"]["sources"]["run"]["number"] == 1  # reused the identical run, did not create another
    assert db.scalar(select(text("count(*)")).select_from(FrRun)) == 1

    # Repeating without new data: recorded as a check, nothing re-analysed, no observation changes.
    before = {o["key"]: o["occurrences"] for o in obs}
    again = analyse(client, h)
    assert again["status"] == "no_new_data" and "No new data" in again["message"]
    after = {o["key"]: o["occurrences"] for o in client.get(f"{A}/observations?status=open", headers=h).json()}
    assert after == before
    st = client.get(f"{A}/monitoring", headers=h).json()
    assert st["last_successful"]["number"] == 1 and st["last_check"]["number"] == 2
    assert st["last_successful"]["period_end"] == "2026-03-31"

    # A changed threshold is a changed analysis: PAR 30 is resolved, the others continue.
    setting(client, fr["admin"], "financial_reporting.analyst.par30_maximum_percent", "50")
    third = analyse(client, h)
    assert third["status"] == "completed"
    a3 = client.get(f"{A}/analyses/{third['analysis_id']}", headers=h).json()
    assert "portfolio_quality:par30" in a3["results"]["changes"]["resolved"]
    assert any(c["key"] == "cash_decline" for c in a3["results"]["changes"]["continuing"])
    resolved = {o["key"]: o for o in client.get(f"{A}/observations?status=resolved", headers=h).json()}
    assert resolved["portfolio_quality:par30"]["resolved_analysis"] == 3
    cash = next(o for o in client.get(f"{A}/observations?status=open", headers=h).json() if o["key"] == "cash_decline")
    assert cash["occurrences"] == 2 and [x["change"] for x in cash["history"]] == ["new", "unchanged"]

    # History is preserved: analyses cannot be changed or deleted.
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE fa_analyses SET message = 'x'"))
    db.rollback()
    assert [a["number"] for a in client.get(f"{A}/analyses", headers=h).json()] == [3, 2, 1]


def test_new_data_is_analysed_automatically_once_reporting_is_set_up(client, fr, db):
    h, org = fr["h"], fr["org"]
    # The first imports of an organisation are not analysed (no reporting run yet).
    assert db.scalar(select(text("count(*)")).select_from(FaAnalysis).where(FaAnalysis.organisation_id == org.id)) == 0
    full_run(client, fr)
    gl = upload(client, h, "gl_entries", "gl.csv", fx.gl_csv(include_history=True), **Q1, includes_history="true")
    assert gl["analysis_queued"] is True
    a = db.scalars(select(FaAnalysis).where(FaAnalysis.organisation_id == org.id)).all()
    assert len(a) == 1 and a[0].trigger == "new_data" and a[0].status == "completed"
    run = db.get(FrRun, a[0].run_id)
    assert run.name.endswith("(financial analyst)") and run.dataset_id.hex == gl["result"]["dataset_id"].replace("-", "")
    # Same figures from G/L entries as from the trial balance.
    assert a[0].results["figures"]["total_assets"]["current"] == "104204000.00"

    # New data with an unmapped account: the analysis says what to do and creates no run.
    m = client.get(f"{BASE}/mappings", headers=h).json()
    mapping_id = next(x for x in m["items"] if x["account_no"] == "5360")["current"]["id"]
    assert client.delete(f"{BASE}/mappings/{mapping_id}", headers=fr["h"]).status_code == 204
    runs_before = db.scalar(select(text("count(*)")).select_from(FrRun).where(FrRun.organisation_id == org.id))
    upload(client, h, "trial_balance", "tb_q1.xlsx", fx.q1_tb_xlsx(), **Q1, dataset_kind="actual")
    db.expire_all()
    last = db.scalars(select(FaAnalysis).where(FaAnalysis.organisation_id == org.id)
                      .order_by(FaAnalysis.analysis_number.desc())).first()
    assert last.status == "not_possible" and "5360" in last.message
    assert db.scalar(select(text("count(*)")).select_from(FrRun).where(FrRun.organisation_id == org.id)) == runs_before


def test_automatic_analysis_can_be_switched_off(client, fr, db):
    full_run(client, fr)
    setting(client, fr["admin"], "financial_reporting.analyst.auto_analyse_on_import", False)
    gl = upload(client, fr["h"], "gl_entries", "gl.csv", fx.gl_csv(include_history=True), **Q1,
                includes_history="true")
    assert gl["analysis_queued"] is False
    assert periodic(datetime.now(UTC)) == 0


def test_scheduled_monitoring_uses_the_job_runner(client, fr, db):
    h, org = fr["h"], fr["org"]
    full_run(client, fr)
    bad = client.put(f"{A}/monitoring/schedule", headers=fr["admin"],
                     json={"enabled": True, "frequency": "hourly", "time_of_day": "07:00"})
    assert bad.status_code == 422
    r = client.put(f"{A}/monitoring/schedule", headers=fr["admin"],
                   json={"enabled": True, "frequency": "weekly", "time_of_day": "07:00", "weekday": 0})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["enabled"] and s["next_run_at"] and s["run_as"] == "administrator ORG-A"
    assert s["time_zone"] == "Africa/Nairobi"
    db.execute(text("UPDATE fa_schedules SET next_run_at = now() - interval '1 minute' WHERE organisation_id = :o"),
               {"o": org.id})
    db.commit()
    now = datetime.now(UTC)
    assert periodic(now) == 1
    db.expire_all()
    a = db.scalars(select(FaAnalysis).where(FaAnalysis.organisation_id == org.id)).all()
    assert [x.trigger for x in a] == ["scheduled"] and a[0].status == "completed" and a[0].operation_run_id
    sch = db.scalars(select(FaSchedule).where(FaSchedule.organisation_id == org.id)).first()
    assert sch.next_run_at > now and sch.next_run_at - now <= timedelta(days=7)
    assert periodic(datetime.now(UTC)) == 0  # nothing due, no new data
    # Both roles hold every analyst permission (D-057): no approval step; switching off is audited.
    off = client.put(f"{A}/monitoring/schedule", headers=h, json={"enabled": False, "frequency": "daily",
                                                                   "time_of_day": "07:00"})
    assert off.status_code == 200 and off.json()["enabled"] is False and off.json()["next_run_at"] is None


def test_forecasts_are_saved_versioned_and_immutable(client, fr, db):
    h = fr["h"]
    run = full_run(client, fr)
    r = client.post(f"{A}/forecasts", headers=h, json={"periods": 6, "frequency": "monthly"})
    assert r.status_code == 201, r.text
    f1 = r.json()
    assert (f1["number"], f1["version"]) == (1, 1) and f1["base_run"]["id"] == run["id"]
    assert set(f1["results"]["scenarios"]) == {"base", "optimistic", "pessimistic"}
    assert all(f1["summary"][c]["all_checks_passed"] for c in f1["summary"])
    base = {a["code"]: a for a in f1["base_assumptions"]}
    assert base["loan_yield_pct"]["value"] == "19.59" and base["loan_yield_pct"]["basis"]
    assert f1["results"]["actual"]["kind"] == "actual"
    assert len(f1["results"]["scenarios"]["base"]["periods"]) == 6

    v2 = client.post(f"{A}/forecasts/{f1['id']}/revise", headers=h,
                     json={"base_overrides": {"opex_growth_pct": 5}, "note": "Salary increments"})
    assert v2.status_code == 201, v2.text
    v2 = v2.json()
    assert (v2["number"], v2["version"], v2["parent_id"]) == (1, 2, f1["id"])
    b2 = {a["code"]: a for a in v2["base_assumptions"]}
    assert b2["opex_growth_pct"]["value"] == "5.00" and b2["opex_growth_pct"]["source"] == "user"
    assert [v["version"] for v in v2["versions"]] == [1, 2]
    assert client.get(f"{A}/forecasts/{f1['id']}", headers=h).json()["base_assumptions"] == f1["base_assumptions"]
    assert float(v2["summary"]["base"]["total_net_surplus"]) < float(f1["summary"]["base"]["total_net_surplus"])

    n = len(client.get(f"{A}/forecasts", headers=h).json())
    p = client.post(f"{A}/forecasts/preview", headers=h, json={"periods": 3, "scenarios": [
        {"code": "base", "preset": "base"}, {"code": "stress", "name": "Withdrawals up", "preset": "base",
                                             "overrides": {"savings_withdrawal_shock_pct": 20}}]})
    assert p.status_code == 200 and p.json()["saved"] is False
    assert float(p.json()["summary"]["stress"]["closing_cash"]) < float(p.json()["summary"]["base"]["closing_cash"])
    assert len(client.get(f"{A}/forecasts", headers=h).json()) == n
    assert client.post(f"{A}/forecasts", headers=h, json={"base_overrides": {"tax_rate_pct": 300}}).status_code == 422
    assert client.post(f"{A}/forecasts", headers=h, json={"scenarios": [{"code": "x"}]}).status_code == 422

    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE fa_forecasts SET name = 'x'"))
    db.rollback()

    # A watched forecast feeds monitoring (projected cash shortfall check) and changes the fingerprint.
    analyse(client, h)
    w = client.put(f"{A}/forecast-watch", headers=fr["admin"], json={"forecast_id": v2["id"]})
    assert w.status_code == 200 and w.json()["summary"]["scenario"] == "base case"
    s = analyse(client, h)
    assert s["status"] == "completed"
    a = client.get(f"{A}/analyses/{s['analysis_id']}", headers=h).json()
    assert a["results"]["forecast"]["id"] == v2["id"]


def test_indicator_definitions_are_configurable(client, fr):
    h, admin = fr["h"], fr["admin"]
    run = full_run(client, fr)
    d = client.get(f"{A}/kpi-definitions", headers=h).json()
    assert d["customised"] is False and any(k["code"] == "par30" for k in d["definitions"])
    bad = [{"code": "x", "label": "X", "kind": "ratio", "numerator": ["NOT_A_LINE"], "numerator_basis": "period",
            "denominator": ["TOTAL_ASSETS"], "denominator_basis": "closing"}]
    r = client.put(f"{A}/kpi-definitions", headers=admin, json={"definitions": bad})
    assert r.status_code == 422 and "NOT_A_LINE" in r.text
    custom = d["definitions"] + [{"code": "deposits_to_assets", "label": "Deposits to assets", "kind": "ratio",
                                  "numerator": ["TOTAL_MEMBER_DEPOSITS"], "numerator_basis": "closing",
                                  "denominator": ["TOTAL_ASSETS"], "denominator_basis": "closing",
                                  "definition": "Member funds as a share of assets."}]
    r = client.put(f"{A}/kpi-definitions", headers=admin, json={"definitions": custom, "reason": "Board request"})
    assert r.status_code == 200 and r.json()["customised"] is True
    snap = client.get(f"{A}/runs/{run['id']}/analysis", headers=h).json()
    k = {x["code"]: x for x in snap["kpis"]}
    assert k["deposits_to_assets"]["value"] == "82.82"  # 86,300,000 / 104,204,000
    assert snap["kpi_definitions_customised"] is True
    assert client.post(f"{A}/kpi-definitions/reset", headers=admin).json()["customised"] is False


def test_reports_are_complete_traceable_and_reproducible(client, fr):
    h = fr["h"]
    full_run(client, fr)
    a = analyse(client, h)
    aid = a["analysis_id"]
    assert client.post(f"{A}/analyses/{aid}/reports", headers=h, json={"kind": "scenario_pdf"}).status_code == 422
    client.put(f"{A}/analyses/{aid}/commentary/executive_summary", headers=h,
               json={"body": "=HYPERLINK(\"http://x.invalid\") Net surplus of KES 161,700 for the quarter."})
    meta, content = report(client, h, aid, "performance_pdf")
    assert meta["file_name"] == "SACCO_Financial_Performance_ORG-A_20260101-20260331_Analysis1.pdf"
    t = pdf_text(content)
    for needle in ("Quarterly financial performance report", "104,204,000.00", "161,700.00", "Executive summary",
                   "Written by a person", "Budget variances", "Financial ratios and indicators",
                   "Data limitations and assumptions", "Sources and traceability", "Analysis 1", "Alpha SACCO",
                   "Management recommendations", "(unverified)"):
        assert needle in t, needle

    f = client.post(f"{A}/forecasts", headers=h, json={"periods": 4, "frequency": "quarterly"}).json()
    for kind, needles in (("forecast_pdf", ("Financial forecast report", "Forecast assumptions",
                                            "Integrated three-statement model", "(P)", "projected")),
                          ("scenario_pdf", ("Scenario analysis report", "Pessimistic case", "illustrative")),
                          ("board_pack_pdf", ("Board financial reporting pack", "Statement of financial position")),
                          ("budget_pdf", ("Budget versus actual report", "Other operating expenses")),
                          ("cash_flow_pdf", ("Cash flow analysis report", "Net change in cash")),
                          ("liquidity_pdf", ("Liquidity analysis report", "Liquidity ratio")),
                          ("executive_summary_pdf", ("Management executive summary", "Top risks")),
                          ("risk_pdf", ("Financial risk and exception report", "Observation history"))):
        _, c = report(client, h, aid, kind, forecast_id=f["id"])
        tx = pdf_text(c)
        for n in needles:
            assert n in tx, (kind, n)

    meta, content = report(client, h, aid, "analysis_workbook")
    wb = load_workbook(io.BytesIO(content))
    assert tuple(wb.sheetnames) == ANALYSIS_SHEETS
    kf = {row[0]: row for row in wb["02_Key_Figures"].iter_rows(values_only=True) if row and row[0]}
    assert kf["Total assets"][1] == 104204000 and kf["Net surplus"][1] == 161700
    ind = {row[0]: row for row in wb["03_Indicators"].iter_rows(values_only=True) if row and row[0]}
    assert ind["Return on assets (ROA)"][1] == pytest.approx(0.62)
    comm = [row for row in wb["10_Commentary"].iter_rows(values_only=True) if row and row[0] == "Executive summary"]
    assert comm[0][1].startswith("'=HYPERLINK")  # neutralised, never a formula

    _, content2 = report(client, h, aid, "analysis_workbook")
    wb2 = load_workbook(io.BytesIO(content2))
    for sheet in ("02_Key_Figures", "03_Indicators", "04_Budget", "07_Observations"):
        rows1 = [r for r in wb[sheet].iter_rows(min_row=12, values_only=True)]
        rows2 = [r for r in wb2[sheet].iter_rows(min_row=12, values_only=True)]
        assert rows1 == rows2, sheet  # same analysis, same figures

    meta, content = report(client, h, aid, "model_workbook", forecast_id=f["id"])
    wb = load_workbook(io.BytesIO(content))
    assert {"02_Assumptions", "base_Income", "base_Position", "base_CashFlow", "Postings_base", "99_Checks"} <= set(
        wb.sheetnames)
    checks = [r for r in wb["99_Checks"].iter_rows(min_row=12, values_only=True) if r and r[0]]
    assert checks and all(r[2] == r[3] == r[4] == r[5] == "Yes" for r in checks)
    pos = {r[1]: r for r in wb["base_Position"].iter_rows(values_only=True) if r and r[1]}
    assert pos["TOTAL_ASSETS"][2] == 104204000  # actual column, then projected columns
    assert str(next(r for r in wb["base_Position"].iter_rows(values_only=True) if r and r[0] == "Line")[3]).endswith(
        "(projected)")

    client.put(f"{A}/analyses/{aid}/commentary/outlook", headers=h, json={"body": "Changed."})
    hist = client.get(f"{A}/analyses/{aid}/reports", headers=h).json()
    assert hist and all(x["out_of_date"] for x in hist)


def test_missing_data_is_reported_not_invented(client, make_org, login):
    org, users = make_org("ORG-E", "Empty SACCO")
    h = login(users["member"], org)
    s = analyse(client, h)
    assert s["status"] == "not_possible" and "No accounting data" in s["message"]
    o = client.get(f"{A}/overview", headers=h).json()
    assert o["analysis"] is None and o["forecast"] is None and o["trend"] == []
    assert o["monitoring"]["last_successful"] is None
    r = client.post(f"{A}/forecasts", headers=h, json={})
    assert r.status_code == 422 and "no reporting run" in r.text.lower()


def test_organisations_are_isolated(client, fr, make_org, login):
    full_run(client, fr)
    s = analyse(client, fr["h"])
    f = client.post(f"{A}/forecasts", headers=fr["h"], json={"periods": 2}).json()
    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["member"], org_b)
    assert client.get(f"{A}/analyses/{s['analysis_id']}", headers=hb).status_code == 404
    assert client.get(f"{A}/forecasts/{f['id']}", headers=hb).status_code == 404
    assert client.post(f"{A}/analyses/{s['analysis_id']}/reports", headers=hb,
                       json={"kind": "performance_pdf"}).status_code == 404
    assert client.get(f"{A}/observations", headers=hb).json() == []
    assert client.get(f"{A}/forecasts", headers=hb).json() == []
    assert client.get(f"{A}/runs/{f['base_run']['id']}/analysis", headers=hb).status_code == 404
    # Any member can analyse and forecast: there is no approval step.
    assert client.post(f"{A}/analyses", headers=login(fr["users"]["member2"], fr["org"])).status_code == 202


def test_cli_runs_an_analysis(client, fr, db):
    full_run(client, fr)
    out = run_for_organisation_code(db, "ORG-A")
    assert "Analysis 1 (completed)" in out["message"] and out["lines"]
    out = run_for_organisation_code(db, "ORG-A")
    assert "(no_new_data)" in out["message"]
    obs = db.scalars(select(FaObservation).where(FaObservation.organisation_id == fr["org"].id)).all()
    assert obs and all(o.occurrences == 1 for o in obs)
