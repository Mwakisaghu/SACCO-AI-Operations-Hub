"""AI layer: availability, guardrails, minimisation, read-only context, failure handling, isolation.

No real AI calls: a fake provider stands in, and the Anthropic provider is tested against a
mocked client.
"""

import httpx
import pytest
from sqlalchemy import text

from app.platform.ai.anthropic_provider import AnthropicProvider
from app.platform.ai.provider import AIRequest, AIResponse, AIUnavailable
from app.platform.ai.service import set_provider_override
from tests.test_reconciliation_api import BASE, exc_map

TASK = "/api/v1/ai/tasks/bank_reconciliation/explain_exception"


class FakeProvider:
    name = "fake"
    model = "fake-model-1"

    def __init__(self, answer=None, error: str | None = None):
        self.answer, self.error, self.requests = answer, error, []

    def complete(self, request: AIRequest) -> AIResponse:
        self.requests.append(request)
        if self.error:
            raise AIUnavailable(self.error)
        return AIResponse(data=self.answer(request) if callable(self.answer) else self.answer, model=self.model,
                          input_tokens=1200, output_tokens=300)


@pytest.fixture
def fake():
    holder = {}

    def install(provider):
        set_provider_override(provider)
        holder["p"] = provider
        return provider

    yield install
    set_provider_override(None)


def subject_id(answer_request: AIRequest) -> str:
    import json

    ctx = json.loads(answer_request.user_content.split("CONTEXT (JSON):\n", 1)[1])
    return ctx["exception"]["id"]


def good_answer(req: AIRequest) -> dict:
    tid = subject_id(req)
    return {"summary": "A cheque recorded on 29 October has not yet been presented at the bank.",
            "facts": [{"statement": "The cashbook shows cheque CHQ004530 for -27,500.00 on 2026-10-29.",
                       "transaction_ids": [tid, "00000000-0000-0000-0000-000000000000"]}],
            "hypotheses": [{"statement": "The supplier has not banked the cheque yet.", "likelihood": "high",
                            "transaction_ids": [tid]}],
            "missing_evidence": ["November bank statement"],
            "suggested_actions": ["Check whether the cheque clears in the first week of November."],
            "suggested_classification": "not_a_real_code"}


def snapshot(db):
    q = {
        "bank": "SELECT id, signed_amount, transaction_date, reference FROM bank_transactions ORDER BY id",
        "book": "SELECT id, signed_amount, posting_date, external_document_no FROM cashbook_transactions ORDER BY id",
        "matches": "SELECT id, review_status, amount_difference FROM reconciliation_matches ORDER BY id",
        "exceptions": "SELECT id, classification, status, amount FROM exceptions ORDER BY id",
        "runs": "SELECT id, stats::text, is_current FROM reconciliation_runs ORDER BY id",
    }
    return {k: [tuple(r) for r in db.execute(text(v))] for k, v in q.items()}


def test_ai_off_by_default_and_everything_else_works(client, october):
    s = october
    st = client.get("/api/v1/ai/status", headers=s["h"]).json()
    assert st["available"] is False and "AI_ENABLED" in st["reason"] and st["provider"] == "disabled"
    assert [t["code"] for t in st["tasks"] if t["agent"] == "bank_reconciliation"] == [
        "explain_exception", "summarise_reconciliation", "management_commentary", "analyse_long_outstanding",
        "ask_reconciliation"]
    assert [t["code"] for t in st["tasks"] if t["agent"] == "financial_reporting"] == [
        "summarise_performance", "management_commentary", "explain_movements", "review_data_quality", "ask_financials",
        "analyst_chat", "analysis_commentary", "forecast_commentary"]
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    r = client.post(TASK, headers=s["h"], json={"subject_id": ex["id"]})
    assert r.status_code == 503 and "switched off" in r.json()["detail"]
    # The reconciliation is unaffected
    assert client.post(f"{BASE}/reconciliations/{s['rec']['id']}/runs", headers=s["h"]).status_code == 202


def test_explain_exception_guardrails_and_minimisation(client, october, fake, db):
    s = october
    provider = fake(FakeProvider(good_answer))
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    before = snapshot(db)
    r = client.post(TASK, headers=s["h"], json={"subject_id": ex["id"]})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["status"] == "completed" and a["model"] == "fake-model-1" and a["provider"] == "fake"
    # invented id removed; invalid classification removed; both reported
    assert a["output"]["facts"][0]["transaction_ids"] == [ex["transaction_id"]]
    assert a["output"]["suggested_classification"] is None
    assert len(a["warnings"]) == 2 and "not in the data supplied" in a["warnings"][0]
    assert ex["transaction_id"] in a["labels"] and "CHQ004530" in a["labels"][ex["transaction_id"]]
    assert "does not change it" in a["disclaimer"]

    req = provider.requests[0]
    sent = req.user_content + req.system
    assert "1000000001" not in sent and "****0001" in sent                     # account number masked
    assert all(u.email not in sent for u in s["users"].values())             # no user identities
    assert "Alpha SACCO" not in sent                                          # no organisation details
    assert req.output_name == "explain_exception" and req.output_schema["type"] == "object"
    assert "Never invent transactions" in req.system
    assert "DEP2610001" not in sent                                           # matched items not sent

    # AI cannot change financial data
    assert snapshot(db) == before
    hist = client.get("/api/v1/ai/analyses", headers=s["h"], params={
        "subject_type": "bank_reconciliation.exception", "subject_id": ex["id"]}).json()
    assert [h["id"] for h in hist] == [a["id"]]
    log = client.get("/api/v1/audit-logs", headers=s["h"], params={"entity_id": ex["id"]}).json()
    assert any(e["action"] == "ai.analysis" and e["details"]["status"] == "completed" for e in log)


def test_candidates_include_same_amount_items_on_other_side(client, october, fake):
    s = october
    provider = fake(FakeProvider(good_answer))
    ex = exc_map(client, s["h"], s["rec"]["id"])["LF1510"]   # bank charge -1,250.00; nothing similar in cashbook
    client.post(TASK, headers=s["h"], json={"subject_id": ex["id"]})
    import json

    ctx = json.loads(provider.requests[0].user_content.split("CONTEXT (JSON):\n", 1)[1])
    assert ctx["exception"]["amount"] == "-1250.00" and ctx["exception"]["classification_code"] == "bank_charge"
    assert all(t["side"] == "cashbook" for t in ctx["unmatched_on_other_side"])
    assert all(abs(float(t["amount"]) + 1250) <= 1250 * 0.25 for t in ctx["unmatched_on_other_side"])


@pytest.mark.parametrize("provider,expected", [
    (FakeProvider(error="The AI provider could not be reached (network)."), "could not be reached"),
    (FakeProvider({"summary": 123, "facts": "not a list"}), "expected structure"),
])
def test_provider_failures_are_recorded_not_raised(client, october, fake, provider, expected):
    s = october
    fake(provider)
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    r = client.post(TASK, headers=s["h"], json={"subject_id": ex["id"]})
    assert r.status_code == 200 and r.json()["status"] == "failed" and expected in r.json()["error"]
    assert r.json()["output"] is None


def test_context_builder_runs_read_only(client, october, fake, monkeypatch):
    """Even a faulty context builder cannot write: it runs in a READ ONLY transaction."""
    from app.agents.bank_reconciliation import ai as br_ai
    from app.agents.registry import get_agent

    s = october
    fake(FakeProvider(good_answer))
    task = get_agent("bank_reconciliation").ai_tasks["explain_exception"]

    def evil(db, org, subject):
        db.execute(text("UPDATE bank_transactions SET signed_amount = 0"))
        return br_ai.build_exception_context(db, org, subject)

    import dataclasses

    monkeypatch.setitem(get_agent("bank_reconciliation").ai_tasks, "explain_exception",
                        dataclasses.replace(task, build_context=evil))
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    with pytest.raises(Exception, match="read-only transaction"):
        client.post(TASK, headers=s["h"], json={"subject_id": ex["id"]})


def test_organisation_switch_and_isolation(client, october, fake, make_org, login):
    s = october
    fake(FakeProvider(good_answer))
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    assert client.get("/api/v1/ai/status", headers=s["h"]).json()["available"] is True

    # Only an administrator can switch AI off for the organisation
    body = {"key": "ai.enabled", "value": False, "reason": "Not approved by the board yet"}
    assert client.put("/api/v1/settings", headers=s["h"], json=body).status_code == 403
    assert client.put("/api/v1/settings", headers=s["admin"], json=body).status_code == 200
    st = client.get("/api/v1/ai/status", headers=s["h"]).json()
    assert st["available"] is False and "this organisation" in st["reason"]
    assert client.post(TASK, headers=s["h"], json={"subject_id": ex["id"]}).status_code == 503
    client.put("/api/v1/settings", headers=s["admin"], json={**body, "value": True})

    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["member"], org_b)
    assert client.post(TASK, headers=hb, json={"subject_id": ex["id"]}).status_code == 404
    assert client.get("/api/v1/ai/analyses", headers=hb, params={
        "subject_type": "bank_reconciliation.exception", "subject_id": ex["id"]}).json() == []
    assert client.post("/api/v1/ai/tasks/bank_reconciliation/nope", headers=s["h"],
                       json={"subject_id": ex["id"]}).status_code == 404


# --- Anthropic provider against a mocked client ------------------------------------------------------
class _Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Messages:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.exc:
            raise self.exc
        return self.result


class _Client:
    def __init__(self, messages):
        self.messages = messages


REQ = AIRequest(system="sys", user_content="ctx", output_name="explain_exception", output_description="d",
                output_schema={"type": "object", "properties": {"summary": {"type": "string"}}}, max_tokens=500)


def test_anthropic_provider_forces_structured_tool_answer():
    msg = _Block(content=[_Block(type="text", text="thinking"), _Block(type="tool_use", name="explain_exception",
                                                                         input={"summary": "ok"})],
                 model="claude-sonnet-5-5", usage=_Block(input_tokens=10, output_tokens=5))
    messages = _Messages(result=msg)
    p = AnthropicProvider("sk-test", "claude-sonnet-5-5", client=_Client(messages))
    r = p.complete(REQ)
    assert r.data == {"summary": "ok"} and r.model == "claude-sonnet-5-5" and r.input_tokens == 10
    call = messages.calls[0]
    assert call["model"] == "claude-sonnet-5-5" and call["max_tokens"] == 500 and call["system"] == "sys"
    assert call["tool_choice"] == {"type": "tool", "name": "explain_exception"}
    assert call["tools"][0]["input_schema"] == REQ.output_schema
    assert call["messages"] == [{"role": "user", "content": "ctx"}]


def test_anthropic_provider_maps_failures_to_unavailable():
    import anthropic

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    for exc, text_ in [(anthropic.APIConnectionError(request=req), "could not be reached"),
                       (anthropic.APITimeoutError(request=req), "did not answer in time")]:
        p = AnthropicProvider("sk-test", "m", client=_Client(_Messages(exc=exc)))
        with pytest.raises(AIUnavailable, match=text_):
            p.complete(REQ)
    no_tool = _Block(content=[_Block(type="text", text="I refuse")], model="m", usage=None)
    with pytest.raises(AIUnavailable, match="structured answer"):
        AnthropicProvider("sk-test", "m", client=_Client(_Messages(result=no_tool))).complete(REQ)
