"""Claude as financial analyst, with a scripted stand-in provider (no real AI calls).

Proves that: the model can only fetch figures through the read-only tools; cited references and amounts are
checked against the context and the tool results; everything sent and returned is stored; AI cannot change any
figure, save a forecast or write through a tool; the application keeps working when AI is unavailable; AI
commentary is drafted after an analysis when AI is available and is labelled by origin."""

from __future__ import annotations

import io
import json

import pdfplumber
import pytest
from pydantic import BaseModel
from sqlalchemy import select, text

from app.agents.financial_reporting.analyst.models import FaCommentary
from app.agents.financial_reporting.models import FrRun
from app.platform.ai.provider import AIResponse, ToolTurn, ToolUse
from app.platform.ai.service import AIService, set_provider_override
from app.platform.ai.tasks import AITool, ToolResult
from app.platform.models import AIAnalysis, AuditLog
from app.platform.services.context import Actor, OrgContext
from tests.fr_helpers import BASE, full_run

A = BASE + "/analyst"
TASK = "/api/v1/ai/tasks/financial_reporting"


def turn(*uses, text_=""):
    return ToolTurn(content=([{"type": "text", "text": text_}] if text_ else [])
                    + [{"type": "tool_use", "id": f"t{i}", "name": n, "input": inp} for i, (n, inp) in enumerate(uses)],
                    tool_uses=tuple(ToolUse(f"t{i}", n, inp) for i, (n, inp) in enumerate(uses)), text=text_,
                    model="scripted", input_tokens=100, output_tokens=20)


class Scripted:
    """Answers tool conversations from a script; answers single structured tasks with `complete`."""

    name, model = "scripted", "scripted-1"

    def __init__(self, script=None, complete=None):
        self.script = list(script or [])
        self.calls = []
        self._complete = complete

    def converse(self, system, messages, tools, max_tokens, force_tool=None):
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages, default=str)),
                           "tools": [t.name for t in tools], "force": force_tool})
        return self.script.pop(0)

    def complete(self, request):
        return AIResponse(data=self._complete(request), model="scripted-1", input_tokens=50, output_tokens=10)


@pytest.fixture
def provider():
    def install(p):
        set_provider_override(p)
        return p

    yield install
    set_provider_override(None)


def answer(**kw):
    base = {"answer": "", "facts": [], "interpretation": [], "recommendations": [], "answerable_from_data": True,
            "missing_information": [], "suggested_actions": [], "suggested_questions": []}
    return {**base, **kw}


def ask(client, h, org_id, question, thread_id=None):
    r = client.post(f"{TASK}/analyst_chat", headers=h,
                    json={"subject_id": str(org_id), "question": question, "thread_id": thread_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_analyst_fetches_figures_through_tools_and_answers_are_checked(client, fr, provider, db):
    full_run(client, fr)
    p = provider(Scripted([
        turn(("get_indicators", {})),
        turn(("budget_variance", {"run_number": 1})),
        turn(("analyst_chat", answer(
            answer="Return on assets is 0.62% and other operating expenses are KES 410,000.00 against a budget of "
                   "KES 300,000.00. Separately, KES 999,999.00 is at risk.",
            facts=[{"statement": "ROA is 0.62%", "refs": ["roa", "R1"]},
                   {"statement": "Other operating expenses over budget", "refs": ["OTHER_OPERATING_EXPENSES", "R99"]},
                   {"statement": "Uncited claim", "refs": []}],
            recommendations=[{"action": "Review AGM costs", "rationale": "Account 5330 drives the overrun",
                              "refs": ["5330"], "priority": "medium"}],
            suggested_actions=[{"type": "generate_report", "label": "Budget report", "report_kind": "budget_pdf"},
                               {"type": "generate_report", "label": "Bogus", "report_kind": "delete_everything"},
                               {"type": "save_forecast", "label": "Save", "preset": "pessimistic",
                                "overrides": {"loan_repayment_change_pct": -10, "not_an_assumption": 1}}]))),
    ]))
    out = ask(client, fr["h"], fr["org"].id, "Why are we over budget on expenses?")
    assert out["status"] == "completed" and out["task"] == "analyst_chat"
    o = out["output"]
    assert [f["refs"] for f in o["facts"]] == [["roa", "R1"], ["OTHER_OPERATING_EXPENSES"]]  # R99 scrubbed, uncited dropped
    assert o["recommendations"][0]["refs"] == ["5330"]  # account seen in the budget tool result
    assert [x["report_kind"] for x in o["suggested_actions"] if x["type"] == "generate_report"] == ["budget_pdf"]
    assert o["suggested_actions"][-1]["overrides"] == {"loan_repayment_change_pct": -10}
    w = " ".join(out["warnings"])
    assert "999,999.00" in w and "410,000.00" not in w and "removed" in w
    # Everything sent and returned is stored: the inventory, the question and each tool call with its result.
    ctx = out["context"]
    assert ctx["question"] == "Why are we over budget on expenses?" and ctx["latest_run"]["ref"] == "R1"
    assert [c["tool"] for c in ctx["tool_calls"]] == ["get_indicators", "budget_variance"]
    roa = next(k for k in ctx["tool_calls"][0]["output"]["indicators"] if k["code"] == "roa")
    assert roa["value"] == "0.62"
    assert out["input_tokens"] == 300 and out["output_tokens"] == 60
    # The model received the tool results and the tool list included the answer tool.
    assert p.calls[1]["messages"][-1]["content"][0]["type"] == "tool_result"
    assert "analyst_chat" in p.calls[0]["tools"] and "run_scenario" in p.calls[0]["tools"]
    audit = db.scalars(select(AuditLog).where(AuditLog.action == "ai.analysis")
                       .order_by(AuditLog.occurred_at.desc())).first()
    assert audit.details["tool_calls"] == ["get_indicators", "budget_variance"]

    # Follow-up in the same conversation: earlier turns go in as reference, not as a source of figures.
    provider(Scripted([turn(("analyst_chat", answer(answer="See above.", facts=[])))]))
    out2 = ask(client, fr["h"], fr["org"].id, "And what should we do?", out["thread_id"])
    assert out2["thread_id"] == out["thread_id"]
    assert out2["context"]["earlier_in_conversation"][0]["question"] == "Why are we over budget on expenses?"


def test_ai_cannot_change_figures_or_save_anything(client, fr, provider, db):
    run = full_run(client, fr)
    client.post(f"{A}/analyses", headers=fr["h"])
    f = client.post(f"{A}/forecasts", headers=fr["h"], json={"periods": 3}).json()

    def state():
        db.expire_all()
        return (db.scalar(text("SELECT count(*) FROM fr_runs")), db.scalar(text("SELECT count(*) FROM fa_forecasts")),
                db.scalar(text("SELECT count(*) FROM fa_analyses")), db.scalar(text("SELECT count(*) FROM fa_observations")),
                json.dumps(db.get(FrRun, run["id"]).results, sort_keys=True))

    before = state()
    provider(Scripted([
        turn(("run_scenario", {"preset": "pessimistic", "periods": 6, "overrides": {"loan_repayment_change_pct": -10}}),
             ("get_statements", {"statement": "sfp"}), ("get_forecast", {"number": f["number"]}),
             ("get_schedule", {"code": "loans"}), ("get_trend", {}), ("get_observations", {"status": "all"}),
             ("compare_runs", {"run_a": 1, "run_b": 1}), ("get_cash_flow", {})),
        turn(("analyst_chat", answer(answer="Projected only.", facts=[{"statement": "x", "refs": ["R1"]}]))),
    ]))
    out = ask(client, fr["h"], fr["org"].id, "What happens if loan repayments decline by 10%?")
    assert out["status"] == "completed"
    calls = {c["tool"]: c for c in out["context"]["tool_calls"]}
    assert all(c["ok"] for c in calls.values()), [c for c in calls.values() if not c["ok"]]
    sc = calls["run_scenario"]["output"]
    assert sc["note"].startswith("Projection") and {"base", "scenario"} == set(sc["scenarios"])
    assert sc["scenarios"]["scenario"]["changed_assumptions"]
    assert state() == before  # nothing saved, nothing changed

    # A tool that tries to write runs in a READ ONLY transaction: the write fails and nothing is stored.
    class Empty(BaseModel):
        pass

    def writer(ro, org, sid, args):
        ro.execute(text("UPDATE fr_runs SET name = 'changed by AI'"))
        return ToolResult({"done": True})

    ctx = OrgContext(Actor(fr["users"]["member"].id, "m@x"), fr["org"].id, "member")
    res, _ids, ok = AIService(db, ctx)._tool(AITool("writer", "", Empty, writer), fr["org"].id, {})
    assert ok is False and "failed" in res["error"]
    assert state() == before
    # Bad input is returned to the model as an error, not executed.
    res, _, ok = AIService(db, ctx)._tool(AITool("x", "", type("M", (BaseModel,), {"__annotations__": {"n": int}}),
                                                 writer), fr["org"].id, {"n": "not a number"})
    assert ok is False and "Invalid input" in res["error"]


def test_tool_limit_forces_an_answer_and_tool_errors_are_returned(client, fr, provider):
    full_run(client, fr)
    script = [turn(("get_statements", {"run_number": 99}))] + [turn(("get_trend", {})) for _ in range(7)]
    script.append(turn(("analyst_chat", answer(answer="Done.", answerable_from_data=False,
                                               missing_information=["Run 99 does not exist"]))))
    p = provider(Scripted(script))
    out = ask(client, fr["h"], fr["org"].id, "Show run 99")
    assert out["status"] == "completed" and out["output"]["answerable_from_data"] is False
    first = out["context"]["tool_calls"][0]
    assert first["ok"] is False and "Run 99 not found" in first["output"]["error"]
    assert p.calls[-1]["force"] == "analyst_chat" and all(c["force"] is None for c in p.calls[:-1])
    assert len(out["context"]["tool_calls"]) == 8


def test_application_works_without_ai(client, fr, provider):
    full_run(client, fr)
    r = client.post(f"{TASK}/analyst_chat", headers=fr["h"], json={"subject_id": str(fr["org"].id), "question": "Hi"})
    assert r.status_code == 503  # AI switched off: an ordinary outcome
    s = client.post(f"{A}/analyses", headers=fr["h"]).json()
    assert s["summary"]["status"] == "completed"
    comm = client.get(f"{A}/analyses/{s['summary']['analysis_id']}/commentary", headers=fr["h"]).json()
    assert all(c["body"] == "" for c in comm)
    # A provider without tool support fails the conversation cleanly.
    provider(type("NoTools", (), {"name": "plain", "model": "plain-1", "complete": lambda self, r: None})())
    out = ask(client, fr["h"], fr["org"].id, "Analyse our liquidity")
    assert out["status"] == "failed" and "does not support tool calling" in out["error"]
    # Other subjects are refused: the workspace is the organisation itself.
    bad = client.post(f"{TASK}/analyst_chat", headers=fr["h"], json={"subject_id": s["summary"]["analysis_id"],
                                                                      "question": "x"})
    assert bad.status_code == 404


def test_commentary_is_drafted_after_an_analysis_and_labelled(client, fr, provider, db):
    full_run(client, fr)

    def complete(req):
        assert req.metadata["task"] == "analysis_commentary"
        c = json.loads(req.user_content.split("CONTEXT (JSON):\n", 1)[1])
        roa = next(k for k in c["indicators"] if k["code"] == "roa")["value"]
        sections = {k: f"{k}: ROA is {roa}%." for k in ("executive_summary", "performance", "position_liquidity",
                                                       "budget", "risks_opportunities", "recommendations", "outlook")}
        sections["performance"] = "Net surplus was KES 161,700.00; costs reached KES 123,456.78."
        return {"title": "Commentary", "sections": sections, "facts": [{"statement": "ROA", "refs": ["roa"]}],
                "recommendations": [{"action": "Collect arrears", "rationale": "PAR 30 is high",
                                     "refs": ["portfolio_quality:par30"], "priority": "high"}],
                "data_limitations": []}

    provider(Scripted(complete=complete))
    s = client.post(f"{A}/analyses", headers=fr["h"]).json()["summary"]
    aid = s["analysis_id"]
    comm = {c["section"]: c for c in client.get(f"{A}/analyses/{aid}/commentary", headers=fr["h"]).json()}
    assert comm["executive_summary"]["body"] == "executive_summary: ROA is 0.62%." and comm["executive_summary"]["origin"] == "ai"
    ai = db.scalars(select(AIAnalysis).where(AIAnalysis.task_code == "analysis_commentary")).first()
    assert any("123,456.78" in w for w in ai.warnings)  # amount not in the analysis: flagged
    assert ai.output["recommendations"][0]["refs"] == ["portfolio_quality:par30"]
    # A person edits the draft: the origin changes; the analysis itself never changes.
    client.put(f"{A}/analyses/{aid}/commentary/executive_summary", headers=fr["h"], json={"body": "Edited by finance."})
    comm = {c["section"]: c for c in client.get(f"{A}/analyses/{aid}/commentary", headers=fr["h"]).json()}
    assert comm["executive_summary"]["origin"] == "ai_edited"
    r = client.post(f"{A}/analyses/{aid}/reports", headers=fr["h"], json={"kind": "executive_summary_pdf"}).json()
    content = client.get(f"{BASE}/reports/{r['id']}/download", headers=fr["h"]).content
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        t = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
    assert "AI-generated, edited by a person" in t and "Edited by finance." in t
    assert db.scalar(select(text("count(*)")).select_from(FaCommentary)) == 7


def test_forecast_commentary_explains_projections(client, fr, provider):
    full_run(client, fr)
    f = client.post(f"{A}/forecasts", headers=fr["h"], json={"periods": 3}).json()

    def complete(req):
        c = json.loads(req.user_content.split("CONTEXT (JSON):\n", 1)[1])
        s = c["projections"]["base"]["summary"]
        return {"overview": f"Projected closing cash is {s['closing_cash']}.",
                "scenarios": [{"scenario": "base", "summary": "Base case.", "refs": ["base", c["ref"]]}],
                "key_assumptions_to_validate": [{"statement": "Deposit growth", "refs": ["deposit_growth_pct"]}],
                "risks": []}

    provider(Scripted(complete=complete))
    r = client.post(f"{TASK}/forecast_commentary", headers=fr["h"], json={"subject_id": f["id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "completed" and out["warnings"] == []
    assert out["output"]["scenarios"][0]["refs"] == ["base", "F1v1"]
    assert out["context"]["note"].startswith("Projected figures")
