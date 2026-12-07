"""Financial Reporting exports (Excel and PDF) and AI assistance, through the API.

Exports must show the run's own figures, carry the required header details, label AI text, mark runs with
high-severity exceptions as preliminary, neutralise formula-like text and be stored with checksums. AI
tasks use a fake provider: no real AI calls. They must not be able to change any figure.
"""

from __future__ import annotations

import hashlib
import io
import json

import pdfplumber
import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.agents.financial_reporting.reports.workbook import SHEETS
from app.platform.ai.provider import AIRequest, AIResponse, AIUnavailable
from app.platform.ai.service import set_provider_override
from tests import fr_fixtures as fx
from tests.fr_helpers import BASE, full_run

AI = "/api/v1/ai"


def pdf_text(content: bytes) -> str:
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def gen(client, h, run_id, kind):
    r = client.post(f"{BASE}/runs/{run_id}/reports", headers=h, json={"kind": kind})
    assert r.status_code == 201, r.text
    meta = r.json()
    d = client.get(f"{BASE}/reports/{meta['id']}/download", headers=h)
    assert d.status_code == 200
    assert hashlib.sha256(d.content).hexdigest() == meta["sha256"] == d.headers["X-Content-SHA256"]
    return meta, d.content


def test_excel_pack(client, fr):
    h = fr["h"]
    r = full_run(client, fr)
    client.put(f"{BASE}/runs/{r['id']}/commentary/summary", headers=h,
               json={"body": "=HYPERLINK(\"http://example.invalid\") Net surplus of KES 161,700."})
    meta, content = gen(client, h, r["id"], "workbook")
    assert meta["file_name"] == "SACCO_Financial_Reporting_Pack_ORG-A_20260101-20260331_Run1.xlsx"
    wb = load_workbook(io.BytesIO(content))
    assert tuple(wb.sheetnames) == SHEETS
    sfp = wb["02_Financial_Position"]
    values = {row[0]: row for row in sfp.iter_rows(values_only=True) if row and row[0]}
    assert values["Total assets"][2] == 104204000 and values["Total liabilities and equity"][2] == 104204000
    assert values["Reporting period"][1] == "01 Jan 2026 to 31 Mar 2026" and values["Currency"][1] == "KES"
    assert str(values["Reporting run"][1]).startswith("Run 1 ·")
    sci = {row[0]: row for row in wb["03_Comprehensive_Income"].iter_rows(values_only=True) if row and row[0]}
    assert sci["Net surplus/(deficit) for the period"][2] == 161700
    tb = {row[0]: row for row in wb["06_Trial_Balance"].iter_rows(values_only=True) if row and row[0]}
    assert tb["Totals"][3] == tb["Totals"][4] == 111700000
    cf = {row[0]: row for row in wb["04_Cash_Flows"].iter_rows(values_only=True) if row and row[0]}
    assert cf["Net increase/(decrease) in cash and cash equivalents"][1] == -7636000
    comm = [row for row in wb["11_Commentary"].iter_rows(values_only=True) if row and row[0]]
    body = next(row[0] for row in comm if row[0] and "HYPERLINK" in str(row[0]))
    assert body.startswith("'=")  # neutralised: shown as text, never run as a formula
    assert any(row[1] == "Written by a person" for row in comm)
    sources = [row for row in wb["12_Source_References"].iter_rows(values_only=True) if row and row[0] == "1020"]
    assert sources and sources[0][2] == "CASH"
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                assert not (isinstance(c.value, str) and c.value.startswith("=")), (ws.title, c.coordinate)


def test_pdf_reports(client, fr):
    h = fr["h"]
    r = full_run(client, fr)
    texts = {}
    for kind in ("statements_pdf", "trial_balance_pdf", "schedules_pdf", "variance_pdf", "validation_pdf",
                 "commentary_pdf", "pack_pdf"):
        meta, content = gen(client, h, r["id"], kind)
        assert content.startswith(b"%PDF") and meta["file_name"].endswith("_Run1.pdf")
        texts[kind] = pdf_text(content)
    st = texts["statements_pdf"]
    for s in ("Statement of Financial Position", "Statement of Comprehensive Income", "Statement of Cash Flows",
              "Statement of Changes in Equity", "Alpha SACCO", "01 Jan 2026 to 31 Mar 2026", "KES", "Run 1",
              "104,204,000.00", "161,700.00", "Validation status", "Page 1 of"):
        assert s in st, s
    assert "PRELIMINARY" not in st
    assert "111,700,000.00" in texts["trial_balance_pdf"]
    assert "Loan portfolio" in texts["schedules_pdf"] and "12.6%" in texts["schedules_pdf"]
    assert "Variance Analysis" in texts["variance_pdf"] and "n/m" in texts["variance_pdf"]
    assert "Financial Validation Report" in texts["validation_pdf"]
    assert "No commentary" in texts["commentary_pdf"]
    for s in ("Supporting Schedules", "Trial Balance", "Variance Analysis", "Financial Validation Report"):
        assert s in texts["pack_pdf"], s


def test_preliminary_marking_and_out_of_date(client, fr):
    h = fr["h"]
    m = next(i["current"]["id"] for i in client.get(f"{BASE}/mappings", headers=h).json()["items"]
             if i["account_no"] == "1040")
    client.delete(f"{BASE}/mappings/{m}", headers=h)
    r = full_run(client, fr)
    meta, content = gen(client, h, r["id"], "statements_pdf")
    assert meta["file_name"].endswith("_PRELIMINARY.pdf")
    t = pdf_text(content)
    assert "PRELIMINARY" in t and "NOT BALANCED" in t
    hist = client.get(f"{BASE}/runs/{r['id']}/reports", headers=h).json()
    assert hist[0]["out_of_date"] is False
    client.put(f"{BASE}/runs/{r['id']}/commentary/risks_and_actions", headers=h, json={"body": "Map account 1040."})
    assert client.get(f"{BASE}/runs/{r['id']}/reports", headers=h).json()[0]["out_of_date"] is True


def test_reports_isolated_and_immutable(client, fr, make_org, login, db):
    r = full_run(client, fr)
    meta, _ = gen(client, fr["h"], r["id"], "trial_balance_pdf")
    other, users = make_org("ORG-B", "Beta SACCO")
    hb = login(users["member"], other)
    assert client.get(f"{BASE}/reports/{meta['id']}/download", headers=hb).status_code == 404
    assert client.post(f"{BASE}/runs/{r['id']}/reports", headers=hb, json={"kind": "workbook"}).status_code == 404
    assert client.get(f"{BASE}/reports", headers=hb).json() == []
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE generated_reports SET file_name='x' WHERE id = :id"), {"id": meta["id"]})
        db.commit()
    db.rollback()
    assert client.post(f"{BASE}/runs/{r['id']}/reports", headers=fr["h"], json={"kind": "nope"}).status_code == 404


# --- AI -------------------------------------------------------------------------------------------------------------
def ctx_of(req: AIRequest) -> dict:
    return json.loads(req.user_content.split("CONTEXT (JSON):\n", 1)[1])


class Fake:
    name, model = "fake", "fake-model-1"

    def __init__(self, answers=None, error=None):
        self.answers, self.error, self.requests = answers or {}, error, []

    def complete(self, req: AIRequest) -> AIResponse:
        self.requests.append(req)
        if self.error:
            raise AIUnavailable(self.error)
        a = self.answers[req.output_name]
        return AIResponse(a(req) if callable(a) else a, self.model, 900, 250)


def summary(req):
    return {"headline": "Net surplus of KES 161,700.00 for Q1 2026, below Q4 2025.",
            "overview": "Total assets are 104,204,000.00. Deposits grew. Something of 777,777.77 is invented here.",
            "key_points": [{"statement": "Net surplus fell from 196,000.00.", "refs": ["NET_SURPLUS", "9999", "E999"]}],
            "concerns": [{"statement": "AGM costs were 410,000.00.", "refs": ["5330"], "priority": "medium"}],
            "data_quality": [], "next_steps": ["Review the AGM costs."]}


def commentary(req):
    return {"title": "Q1 2026 management commentary",
            "sections": {"summary": "The SACCO reports a net surplus of KES 161,700.00 for the quarter.",
                         "performance": "Total operating income was 2,799,500.00.",
                         "financial_position": "Total assets were 104,204,000.00.",
                         "cash_flows": "Cash decreased by 7,636,000.00.",
                         "risks_and_actions": "Non-performing loans are 12.6% of the portfolio."},
            "facts": [{"statement": "Net surplus 161,700.00", "refs": ["NET_SURPLUS"]}]}


def movements(req):
    return {"overview": "Operating expenses rose.", "movements": [
        {"refs": ["OTHER_OPERATING_EXPENSES", "5330"], "movement": "AGM costs of 410,000.00 against nil in Q4.",
         "possible_explanations": "The AGM is held in the first quarter.", "likelihood": "high",
         "evidence_to_check": "AGM invoices"},
        {"refs": [], "movement": "Unreferenced item", "possible_explanations": "x", "likelihood": "low",
         "evidence_to_check": "x"}], "unusual_items": [], "missing_information": []}


def ask(req):
    c = ctx_of(req)
    return {"answer": f"Turn {len(c['earlier_in_conversation']) + 1}: administrative expenses were 288,500.00.",
            "facts": [{"statement": "Administrative expenses", "refs": ["ADMINISTRATIVE", "5350"]}],
            "answerable_from_data": True, "missing_information": [], "suggested_questions": []}


@pytest.fixture
def fake():
    def install(p):
        set_provider_override(p)
        return p
    yield install
    set_provider_override(None)


def task(client, h, code, run_id, **body):
    return client.post(f"{AI}/tasks/financial_reporting/{code}", headers=h, json={"subject_id": run_id, **body})


def test_ai_tasks_explain_without_changing_figures(client, fr, fake, db):
    h = fr["h"]
    r = full_run(client, fr)
    before = db.execute(text("SELECT results::text, summary::text FROM fr_runs WHERE id = :id"), {"id": r["id"]}).one()
    p = fake(Fake({"summarise_performance": summary, "management_commentary": commentary,
                   "explain_movements": movements, "ask_financials": ask}))
    s = task(client, h, "summarise_performance", r["id"])
    assert s.status_code == 200, s.text
    a = s.json()
    assert a["status"] == "completed" and a["subject_type"] == "financial_reporting.run"
    assert a["output"]["key_points"][0]["refs"] == ["NET_SURPLUS"]   # invented references removed
    assert any("not in the data" in w for w in a["warnings"])
    assert any("777,777.77" in w for w in a["warnings"])              # invented amount flagged
    sent = ctx_of(p.requests[0])
    blob = json.dumps(sent)
    assert "Alpha SACCO" not in blob and "M1001" not in blob and "D001" not in blob  # no organisation, members, loans
    sci = {ln["code"]: ln for ln in sent["statement_of_comprehensive_income"]}
    assert sci["NET_SURPLUS"]["current"] == "161700.00" and sci["ADMINISTRATIVE"]["top_accounts"]
    m = task(client, h, "explain_movements", r["id"]).json()
    assert len(m["output"]["movements"]) == 1 and any("removed" in w for w in m["warnings"])
    q1 = task(client, h, "ask_financials", r["id"], question="Which accounts drove administrative expenses?").json()
    q2 = task(client, h, "ask_financials", r["id"], question="And compared with budget?",
              thread_id=q1["thread_id"]).json()
    assert q2["output"]["answer"].startswith("Turn 2")
    after = db.execute(text("SELECT results::text, summary::text FROM fr_runs WHERE id = :id"), {"id": r["id"]}).one()
    assert before == after


def test_ai_commentary_review_and_edit(client, fr, fake):
    h = fr["h"]
    r = full_run(client, fr)
    fake(Fake({"management_commentary": commentary}))
    a = task(client, h, "management_commentary", r["id"]).json()
    rows = client.post(f"{BASE}/runs/{r['id']}/commentary/from-ai", headers=h, json={"analysis_id": a["id"]}).json()
    by = {c["section"]: c for c in rows}
    assert by["summary"]["origin"] == "ai" and by["summary"]["origin_label"] == "AI-generated, not edited"
    edited = client.put(f"{BASE}/runs/{r['id']}/commentary/summary", headers=h,
                        json={"body": by["summary"]["body"] + " Reviewed by the finance manager."}).json()
    assert next(c for c in edited if c["section"] == "summary")["origin"] == "ai_edited"
    # A second copy does not overwrite edited text unless asked
    again = client.post(f"{BASE}/runs/{r['id']}/commentary/from-ai", headers=h, json={"analysis_id": a["id"]}).json()
    assert "Reviewed by the finance manager." in next(c for c in again if c["section"] == "summary")["body"]
    _, content = gen(client, h, r["id"], "commentary_pdf")
    t = pdf_text(content)
    assert "AI-generated, edited by a person" in t and "AI-generated, not edited" in t and "AI-generated text" in t
    other = full_run(client, fr)
    bad = client.post(f"{BASE}/runs/{other['id']}/commentary/from-ai", headers=h, json={"analysis_id": a["id"]})
    assert bad.status_code == 422


def test_reporting_works_when_ai_is_unavailable(client, fr, fake):
    h = fr["h"]
    r = full_run(client, fr)
    fake(Fake(error="The AI service did not respond."))
    a = task(client, h, "summarise_performance", r["id"]).json()
    assert a["status"] == "failed"
    set_provider_override(None)  # AI switched off entirely (no key): tasks refuse, reporting continues
    off = task(client, h, "summarise_performance", r["id"])
    assert off.status_code == 503
    _, content = gen(client, h, r["id"], "statements_pdf")
    assert content.startswith(b"%PDF")
    assert full_run(client, fr)["summary"]["total_assets"] == fx.EXPECTED["sfp"]["TOTAL_ASSETS"]


def test_ai_isolated_between_organisations(client, fr, fake, make_org, login):
    r = full_run(client, fr)
    fake(Fake({"summarise_performance": summary}))
    other, users = make_org("ORG-B", "Beta SACCO")
    hb = login(users["member"], other)
    assert task(client, hb, "summarise_performance", r["id"]).status_code == 404
