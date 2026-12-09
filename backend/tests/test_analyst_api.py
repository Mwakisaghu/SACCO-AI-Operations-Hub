"""Financial Analyst: runs end to end through the API with a scripted provider standing in for Claude."""

from __future__ import annotations

import io
import json
import uuid

import pytest
from openpyxl import load_workbook
from sqlalchemy import select, text

from app.agents.financial_analyst.data_provider import FinancialDataProvider
from app.agents.financial_analyst.models import AnalystRun, AnalystSettings
from app.platform.ai.service import set_provider_override
from app.platform.models import AIAnalysis
from tests.analyst_helpers import (
    BASE,
    ScriptedProvider,
    call,
    facts_of,
    good_result,
    last_tool_results,
    submit,
    tool,
)


@pytest.fixture(autouse=True)
def _no_provider():
    yield
    set_provider_override(None)


def ask(client, h, **body):
    r = client.post(f"{BASE}/runs", headers=h, json=body)
    assert r.status_code == 202, r.text
    return r.json()


def test_unavailable_without_key_and_nothing_queued(client, fr):
    st = client.get(f"{BASE}/status", headers=fr["h"]).json()
    assert st["connection"]["available"] is False
    assert "No Anthropic API key" in st["connection"]["reason"]
    assert len(st["skills"]) == 7 and len(st["quick_actions"]) == 7
    assert [d["label"] for d in st["data"]["actuals"]]  # imported Financial Reporting data is visible
    r = client.post(f"{BASE}/runs", headers=fr["h"], json={"quick_action": "performance"})
    assert r.status_code == 503
    assert client.get(f"{BASE}/runs", headers=fr["h"]).json()["total"] == 0


def test_performance_run_end_to_end(client, fr, db):
    def check_facts(messages, tools, force):
        f = facts_of(messages)
        assert f["period"]["label"] and f["trial_balance"]["rows"]
        assert f["comparative_trial_balance"]["rows"]  # Q4 2025 precedes Q1 2026
        assert f["chart_of_accounts"] and f["loan_portfolio"]["gross_loans"]
        assert "member_no" not in json.dumps(f) and "loan_no" not in json.dumps(f)
        return call("get_account_history", {"account_nos": ["1010", "4010"]})

    def after_tool(messages, tools, force):
        res = last_tool_results(messages)[0]
        assert not res.get("is_error") and "4010" in res["content"]
        return call("submit_analysis", good_result(facts_of(messages)))

    provider = ScriptedProvider(check_facts, after_tool)
    set_provider_override(provider)
    run = ask(client, fr["h"], quick_action="performance")
    assert run["status"] == "completed", run
    assert run["check_errors"] == 0 and not run["revised"]
    assert [s["status"] for s in run["stages"]] == ["done", "done", "done", "done", "done", "skipped", "done"]
    assert run["skills_used"][0]["name"] == "financial-performance-analysis" and len(run["skills_used"][0]["sha256"]) == 64
    assert len(run["instructions_sha256"]) == 64 and len(run["data_fingerprint"]) == 64
    assert run["tool_calls"][0]["name"] == "get_account_history" and run["tool_calls"][0]["ok"]
    assert run["result"]["key_metrics"][0]["name"] == "Cash and cash equivalents"
    assert run["data_used"]["current"]["label"]
    # System prompt = instructions + selected skill; tools are read-only plus submit.
    sys_prompt = provider.calls[0]["system"]
    assert "Financial Analyst: global instructions" in sys_prompt and "Financial Performance Analysis" in sys_prompt
    assert "Budget vs Actual Analysis" not in sys_prompt
    assert set(provider.calls[0]["tools"]) == {"list_available_data", "get_dataset_balances", "get_account_history",
                                              "get_gl_entries", "get_loan_portfolio", "get_upload_rows",
                                              "submit_analysis"}
    # Usage counts towards the organisation's AI usage.
    usage = db.scalars(select(AIAnalysis).where(AIAnalysis.subject_id == uuid.UUID(run["id"]))).one()
    assert usage.agent_code == "financial_analyst" and usage.input_tokens == 2000
    hist = client.get(f"{BASE}/runs", headers=fr["h"]).json()
    assert hist["total"] == 1 and hist["items"][0]["run_number"] == 1
    assert client.get(f"{BASE}/status", headers=fr["h"]).json()["last_analysis"]["id"] == run["id"]


def test_checks_trigger_one_revision(client, fr):
    def resubmit(messages, tools, force):
        res = last_tool_results(messages)[0]
        assert res["is_error"] and "balance_sheet" in res["content"]
        return call("submit_analysis", good_result(facts_of(messages), model=True), 2)

    set_provider_override(ScriptedProvider(submit(lambda f: good_result(f, model=True, imbalance=25.0)), resubmit))
    run = ask(client, fr["h"], quick_action="three_statement")
    assert run["status"] == "completed" and run["revised"] is True
    assert next(s for s in run["stages"] if s["key"] == "revise")["status"] == "done"


def test_errors_remaining_after_revision_are_shown(client, fr):
    bad = submit(lambda f: good_result(f, model=True, imbalance=25.0))
    set_provider_override(ScriptedProvider(bad, bad))
    run = ask(client, fr["h"], quick_action="three_statement")
    assert run["status"] == "completed_with_issues"
    assert any(c["code"] == "balance_sheet" for c in run["checks"]) and run["check_errors"] >= 1


def test_untraceable_metric_is_caught(client, fr):
    def wrong(f):
        r = good_result(f)
        r["key_metrics"][0]["value"] += 1000
        return r

    set_provider_override(ScriptedProvider(submit(wrong), submit(wrong, 2)))
    run = ask(client, fr["h"], quick_action="performance")
    assert run["status"] == "completed_with_issues"
    assert run["checks"][0]["code"] == "not_traceable"


def test_provider_failure_is_recorded_and_app_continues(client, fr):
    set_provider_override(ScriptedProvider(fail_with="The AI provider could not be reached (network)."))
    run = ask(client, fr["h"], request="How did we do in Q1?")
    assert run["status"] == "failed" and "could not be reached" in run["message"]
    assert next(s for s in run["stages"] if s["key"] == "analyse")["status"] == "failed"
    # Financial Reporting is unaffected.
    assert client.get("/api/v1/agents/financial-reporting/runs", headers=fr["h"]).status_code == 200


def test_tool_limit_forces_submission(client, fr, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "financial_analyst_max_tool_calls", 1)
    provider = ScriptedProvider(tool("list_available_data", lambda f: {}),
                                lambda m, t, force: (call("submit_analysis", good_result(facts_of(m)), 2)
                                                     if force == "submit_analysis" else pytest.fail("not forced")))
    set_provider_override(provider)
    run = ask(client, fr["h"], quick_action="performance")
    assert run["status"] == "completed" and provider.calls[1]["force_tool"] == "submit_analysis"


def test_finished_runs_are_immutable(client, fr, db):
    set_provider_override(ScriptedProvider(submit(good_result)))
    run = ask(client, fr["h"], quick_action="performance")
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE analyst_runs SET title = 'x' WHERE id = :id"), {"id": run["id"]})
        db.commit()
    db.rollback()
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("DELETE FROM analyst_runs WHERE id = :id"), {"id": run["id"]})
        db.commit()
    db.rollback()


def test_rerun_with_edited_assumptions_and_compare(client, fr):
    set_provider_override(ScriptedProvider(submit(lambda f: good_result(f, model=True))))
    first = ask(client, fr["h"], quick_action="three_statement", parameters={"horizon_months": 12})

    def check_assumptions(messages, tools, force):
        assert "USER-EDITED ASSUMPTIONS" in messages[0]["content"] and "loan_growth_pct" in messages[0]["content"]
        return call("submit_analysis", good_result(facts_of(messages), model=True))

    set_provider_override(ScriptedProvider(check_assumptions))
    r = client.post(f"{BASE}/runs/{first['id']}/rerun", headers=fr["h"],
                    json={"assumptions": [{"key": "loan_growth_pct", "name": "Loan growth", "value": 3.5,
                                           "unit": "% per month"}]})
    assert r.status_code == 202, r.text
    second = r.json()
    assert second["parent_run_id"] == first["id"] and second["trigger"] == "rerun"
    assert second["parameters"]["horizon_months"] == 12
    assert second["parameters"]["assumptions"][0]["value"] == 3.5
    cmp = client.get(f"{BASE}/runs/compare", headers=fr["h"], params={"a": first["id"], "b": second["id"]}).json()
    assert cmp["same_data"] is True and cmp["key_metrics"][0]["change"] == 0


def test_excel_and_pdf_reports(client, fr):
    set_provider_override(ScriptedProvider(submit(lambda f: good_result(f, model=True))))
    run = ask(client, fr["h"], quick_action="three_statement")
    for kind in ("xlsx", "pdf"):
        r = client.post(f"{BASE}/runs/{run['id']}/reports", headers=fr["h"], json={"kind": kind})
        assert r.status_code == 201, r.text
        rep = r.json()
        assert rep["file_name"].startswith("SACCO_Financial_Analysis_") and rep["file_name"].endswith(kind)
        d = client.get(f"{BASE}/reports/{rep['id']}/download", headers=fr["h"])
        assert d.status_code == 200 and d.headers["x-content-sha256"] == rep["sha256"]
        if kind == "xlsx":
            wb = load_workbook(io.BytesIO(d.content))
            assert {"Summary", "Income statement", "Financial position", "Cash flow", "Checks and limitations"} <= \
                set(wb.sheetnames)
        else:
            assert d.content.startswith(b"%PDF")
    assert len(client.get(f"{BASE}/runs/{run['id']}/reports", headers=fr["h"]).json()) == 2


def test_failed_run_cannot_be_exported(client, fr):
    set_provider_override(ScriptedProvider(fail_with="down"))
    run = ask(client, fr["h"], quick_action="performance")
    r = client.post(f"{BASE}/runs/{run['id']}/reports", headers=fr["h"], json={"kind": "pdf"})
    assert r.status_code == 422


def test_uploads_are_sent_as_facts(client, fr):
    csv = b"Month,Deposits,Withdrawals\n2026-04,1200000,800000\n2026-05,1300000,900000\n"
    r = client.post(f"{BASE}/uploads", headers=fr["h"], files={"file": ("deposits.csv", csv)},
                    data={"description": "Deposit plan"})
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["rows"] == 2 and up["headers"] == ["Month", "Deposits", "Withdrawals"]

    def check(messages, tools, force):
        f = facts_of(messages)
        assert f["uploads"][0]["file_name"] == "deposits.csv" and f["uploads"][0]["rows"][0][1] == "1200000"
        return call("submit_analysis", good_result(f))

    set_provider_override(ScriptedProvider(check))
    run = ask(client, fr["h"], quick_action="performance", parameters={"upload_ids": [up["id"]]})
    assert run["status"] == "completed" and run["data_used"]["uploads"][0]["file_name"] == "deposits.csv"
    bad = client.post(f"{BASE}/uploads", headers=fr["h"], files={"file": ("m.xlsm", b"PK\x03\x04xx")})
    assert bad.status_code == 422
    assert client.delete(f"{BASE}/uploads/{up['id']}", headers=fr["h"]).status_code == 204
    assert client.get(f"{BASE}/uploads", headers=fr["h"]).json() == []


def test_api_key_is_encrypted_and_never_returned(client, fr, db):
    key = "sk-ant-api03-" + "x" * 40 + "WXYZ"
    member = client.put(f"{BASE}/settings/api-key", headers=fr["h"], json={"api_key": key})
    assert member.status_code == 403  # only administrators configure
    r = client.put(f"{BASE}/settings/api-key", headers=fr["admin"], json={"api_key": key})
    assert r.status_code == 200, r.text
    assert key not in r.text and r.json()["key_hint"] == "…WXYZ" and r.json()["key_source"] == "organisation"
    s = client.get(f"{BASE}/settings", headers=fr["h"])
    assert key not in s.text and s.json()["key_configured"] is True and s.json()["can_configure"] is False
    row = db.scalars(select(AnalystSettings)).one()
    assert key not in row.api_key_encrypted
    audit = db.execute(text("SELECT details::text FROM audit_logs WHERE action LIKE 'financial_analyst.api_key%'"))
    assert all(key not in d for (d,) in audit)
    assert client.put(f"{BASE}/settings", headers=fr["admin"], json={"model": "not-a-model"}).status_code == 422
    assert client.put(f"{BASE}/settings", headers=fr["admin"], json={"model": "claude-sonnet-5-5"}).json()["model"] \
        == "claude-sonnet-5-5"
    assert client.delete(f"{BASE}/settings/api-key", headers=fr["admin"]).json()["key_source"] == "none"


def test_connection_test_and_switch_off(client, fr):
    set_provider_override(ScriptedProvider())
    t = client.post(f"{BASE}/settings/test", headers=fr["admin"]).json()
    assert t["ok"] is True and t["status"]["last_test"]["ok"] is True
    client.put(f"{BASE}/settings", headers=fr["admin"], json={"enabled": False})
    st = client.get(f"{BASE}/status", headers=fr["h"]).json()["connection"]
    assert st["available"] is False and "switched off" in st["reason"]
    assert client.post(f"{BASE}/runs", headers=fr["h"], json={"quick_action": "risk"}).status_code == 503


def test_organisation_isolation(client, fr, make_org, login):
    set_provider_override(ScriptedProvider(submit(good_result)))
    run = ask(client, fr["h"], quick_action="performance")
    up = client.post(f"{BASE}/uploads", headers=fr["h"], files={"file": ("a.csv", b"A,B\n1,2\n")}).json()
    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["member"], org_b)
    assert client.get(f"{BASE}/runs/{run['id']}", headers=hb).status_code == 404
    assert client.get(f"{BASE}/uploads/{up['id']}", headers=hb).status_code == 404
    assert client.get(f"{BASE}/runs", headers=hb).json()["total"] == 0
    assert client.get(f"{BASE}/data", headers=hb).json()["actuals"] == []  # cannot see ORG-A's accounting data
    r = client.post(f"{BASE}/runs/{run['id']}/rerun", headers=hb, json={})
    assert r.status_code == 404


def test_data_provider_is_read_only(fr):
    provider = FinancialDataProvider(fr["org"].id)
    with pytest.raises(Exception, match="read-only"), provider._ro() as s:
        s.execute(text("UPDATE fr_accounts SET name = 'x'"))


def test_skill_selection_from_free_text(client, fr):
    provider = ScriptedProvider(submit(good_result))
    set_provider_override(provider)
    run = ask(client, fr["h"], request="Explain our budget variances for the quarter")
    assert [s["name"] for s in run["skills_used"]] == ["budget-vs-actual"]
    assert "budget" in facts_of(provider.calls[0]["messages"])  # the Q1 budget was supplied


def test_agent_can_be_disabled_by_administrator(client, fr):
    r = client.patch("/api/v1/agents/financial_analyst", headers=fr["admin"], json={"enabled": False})
    assert r.status_code == 200, r.text
    assert client.get(f"{BASE}/status", headers=fr["h"]).status_code == 404


def test_runs_table_records_run_numbers_per_organisation(client, fr, db):
    set_provider_override(ScriptedProvider(submit(good_result), submit(good_result)))
    ask(client, fr["h"], quick_action="performance")
    ask(client, fr["h"], quick_action="health")
    assert sorted(r.run_number for r in db.scalars(select(AnalystRun))) == [1, 2]
