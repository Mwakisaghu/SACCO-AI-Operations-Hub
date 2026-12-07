"""Phase 5 through the API: calculation, adjustments, documents, completion and reopening.

October fixture (tests/test_reconciliation_api.py): statement closing 387,300.00, cashbook closing
350,800.00. Open items: deposit in transit +49,750, unpresented cheque -27,500, direct credit
+60,000 (RTGS) and ledger fees -1,250. A suggested match (TRF0001 / PV-1203) awaits review.
Adjusted bank = 387,300 + 49,750 - 27,500 = 409,550 = 350,800 + 60,000 - 1,250 = adjusted cashbook.
"""

import io
import zipfile
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.platform.ai.provider import AIResponse
from app.platform.ai.service import set_provider_override
from tests.test_reconciliation_api import (
    BASE,
    accept,
    by_ref,
    cashbook,
    exc_map,
    statement,
)

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def url(s, path=""):
    return f"{BASE}/reconciliations/{s['rec']['id']}{path}"


def calc(client, s):
    r = client.get(url(s, "/calculation"), headers=s["h"])
    assert r.status_code == 200, r.text
    return r.json()


def adj_by_ref(client, s, status="proposed,accepted"):
    rows = client.get(url(s, "/adjustments"), headers=s["h"], params={"status": status}).json()
    return {r["description"].split(" (")[0]: r for r in rows}


def confirm_pending(client, s):
    m = by_ref(client.get(url(s, "/runs/current/matches"), headers=s["h"]).json())
    r = client.post(url(s, f"/matches/{m['TRF0001']['id']}/confirm"), headers=s["h"], json={})
    assert r.status_code == 200, r.text


def money_snapshot(db):
    return [tuple(r) for r in db.execute(text(
        "SELECT id::text, signed_amount, debit, credit FROM bank_transactions UNION ALL "
        "SELECT id::text, signed_amount, debit, credit FROM cashbook_transactions ORDER BY 1"))]


def test_calculation_proposals_and_completion_flow(client, october, db):
    s = october
    before = money_snapshot(db)
    c = calc(client, s)
    assert c["available"] and c["statement_closing"] == "387300.00" and c["cashbook_closing"] == "350800.00"
    assert c["statement_opening"] == "100000.00" and c["cashbook_opening"] == "100000.00"
    comp = {x["code"]: x["total"] for x in c["components"]}
    assert comp == {"deposits_in_transit": "49750.00", "unpresented_payments": "-27500.00", "bank_errors": "0.00",
                    "unrecorded_bank_credits": "60000.00", "unrecorded_bank_debits": "-1250.00",
                    "cashbook_corrections": "0.00"}
    assert c["adjusted_bank"] == c["adjusted_cashbook"] == "409550.00" and c["difference"] == "0.00"
    assert c["balanced"] is True and c["can_complete"] is False
    assert c["proposed_adjustments"] == 4 and c["pending_match_reviews"] == 1
    assert any("suggested match" in b for b in c["blockers"]) and any("proposed adjustment" in b for b in c["blockers"])

    r = client.post(url(s, "/complete"), headers=s["h"], json={})
    assert r.status_code == 409 and len(r.json()["details"]["blockers"]) == 2

    confirm_pending(client, s)
    assert client.post(url(s, "/adjustments/accept"), headers=s["h"], json={"all_proposed": True}).json() == {"accepted": 4}
    c = calc(client, s)
    assert c["can_complete"] is True and c["blockers"] == []

    r = client.post(url(s, "/complete"), headers=s["h"], json={"note": "October reconciled"})
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "completed" and done["completed_by"] and done["blockers"] == []

    # Locked: nothing changes until reopened
    m = by_ref(client.get(url(s, "/runs/current/matches"), headers=s["h"]).json())
    ex = exc_map(client, s["h"], s["rec"]["id"])
    for method, path, body in [
        ("post", "/runs", None),
        ("post", f"/matches/{m['EFT77120']['id']}/reverse", {"reason": "x y z"}),
        ("post", "/adjustments", {"component": "bank_errors", "amount": "10", "description": "test"}),
        ("post", "/adjustments/accept", {"all_proposed": True}),
    ]:
        assert getattr(client, method)(url(s, path), headers=s["h"], json=body).status_code == 409, path
    assert client.post(f"{BASE}/exceptions/{ex['LF1510']['id']}/resolve", headers=s["h"],
                       json={"reason": "posted"}).status_code == 409
    assert client.post(url(s, "/documents"), headers=s["h"], files={"file": ("a.pdf", PDF, "application/pdf")}
                       ).status_code == 409

    assert client.post(url(s, "/reopen"), headers=s["h"], json={"reason": ""}).status_code == 422
    r = client.post(url(s, "/reopen"), headers=s["h"], json={"reason": "Bank sent a corrected statement"})
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    hist = client.get(url(s, "/completions"), headers=s["h"]).json()
    assert [h["action"] for h in hist] == ["reopened", "completed"]
    assert hist[1]["difference"] == "0.00" and hist[1]["reason"] == "October reconciled"
    assert hist[1]["calculation"]["adjusted_bank"] == "409550.00"
    log = client.get("/api/v1/audit-logs", headers=s["h"], params={"entity_id": s["rec"]["id"]}).json()
    assert {"reconciliation.completed", "reconciliation.reopened"} <= {e["action"] for e in log}
    assert money_snapshot(db) == before          # no source amount changed by anything above


def test_difference_blocks_completion_until_explained(client, october):
    s = october
    confirm_pending(client, s)
    a = adj_by_ref(client, s)
    r = client.post(url(s, f"/adjustments/{a['LF1510']['id']}/reject"), headers=s["h"],
                    json={"reason": "Already posted as JV-0420 in October"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    client.post(url(s, "/adjustments/accept"), headers=s["h"], json={"all_proposed": True})
    c = calc(client, s)
    assert c["difference"] == "-1250.00" and c["balanced"] is False and not c["can_complete"]
    assert any("differ by -1250.00" in b for b in c["blockers"])
    assert [u["reference"] for u in c["unexplained_items"]] == ["LF1510"]
    assert client.post(url(s, "/complete"), headers=s["h"], json={}).status_code == 409

    # A person records the right adjustment, linked to the transaction (the evidence)
    lf = next(t for t in client.get(url(s, "/runs/current/unmatched"), headers=s["h"]).json()["bank"]
              if t["reference"] == "LF1510")
    r = client.post(url(s, "/adjustments"), headers=s["h"], json={
        "component": "unrecorded_bank_debits", "amount": "-1,250.00", "description": "Ledger fees not in cashbook",
        "transaction_side": "bank", "transaction_id": lf["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "manual" and r.json()["status"] == "accepted" and r.json()["has_evidence"]
    c = calc(client, s)
    assert c["balanced"] and c["can_complete"]
    # Re-running keeps the decisions: the rejected proposal is not proposed again
    assert client.post(url(s, "/runs"), headers=s["h"]).status_code == 202
    c = calc(client, s)
    assert c["balanced"] and c["proposed_adjustments"] == 0 and c["can_complete"], c["blockers"]


def test_no_double_adjustment_and_validation(client, october):
    s = october
    un = client.get(url(s, "/runs/current/unmatched"), headers=s["h"]).json()
    chq = next(t for t in un["book"] if t["reference"] == "CHQ004530")
    body = {"component": "unpresented_payments", "amount": "-27500.00", "description": "again",
            "transaction_side": "book", "transaction_id": chq["id"]}
    r = client.post(url(s, "/adjustments"), headers=s["h"], json=body)
    assert r.status_code == 409 and "adjusted twice" in r.json()["detail"]
    for bad, msg in [({"amount": "27500.00"}, "negative"), ({"amount": "abc"}, "number"),
                     ({"amount": "1.234", "component": "bank_errors"}, "2 decimal"),
                     ({"amount": "0", "component": "bank_errors"}, "non-zero"),
                     ({"transaction_id": "00000000-0000-0000-0000-000000000001"}, "not part of")]:
        r = client.post(url(s, "/adjustments"), headers=s["h"], json={**body, **bad})
        assert r.status_code == 422 and msg in r.json()["detail"], (bad, r.text)


def test_manual_adjustment_needs_evidence_and_documents(client, october):
    s = october
    r = client.post(url(s, "/adjustments"), headers=s["h"], json={
        "component": "bank_errors", "amount": "100.00", "description": "Bank debited our account in error"})
    assert r.status_code == 201 and r.json()["has_evidence"] is False
    adj = r.json()["id"]
    c = calc(client, s)
    assert any("no linked transaction or supporting document" in b for b in c["blockers"])

    # bad files are refused
    for name, data, msg in [("x.exe", b"MZ...", "Attach a PDF"), ("fake.pdf", b"hello", "does not match"),
                            ("empty.pdf", b"", "empty")]:
        r = client.post(url(s, "/documents"), headers=s["h"], files={"file": (name, data)}, data={"adjustment_id": adj})
        assert r.status_code == 422 and msg in r.json()["detail"], name
    macro = io.BytesIO()
    with zipfile.ZipFile(macro, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/vbaProject.bin", b"\x00")
    r = client.post(url(s, "/documents"), headers=s["h"], files={"file": ("book.xlsx", macro.getvalue())})
    assert r.status_code == 422 and "macros" in r.json()["detail"]

    r = client.post(url(s, "/documents"), headers=s["h"], files={"file": ("../../bank letter.pdf", PDF)},
                    data={"adjustment_id": adj, "description": "Bank's letter confirming the error"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["file_name"] == "bank letter.pdf" and doc["content_type"] == "application/pdf" and len(doc["sha256"]) == 64
    c = calc(client, s)
    assert not any("supporting document" in b for b in c["blockers"])
    d = client.get(url(s, f"/documents/{doc['id']}/download"), headers=s["h"])
    assert d.status_code == 200 and d.content == PDF
    assert d.headers["x-content-type-options"] == "nosniff" and d.headers["content-disposition"].startswith("attachment")

    assert client.post(url(s, f"/documents/{doc['id']}/remove"), headers=s["h"], json={"reason": "Wrong file"}
                       ).status_code == 200
    assert client.get(url(s, f"/documents/{doc['id']}/download"), headers=s["h"]).status_code == 404
    assert client.get(url(s, "/documents"), headers=s["h"], params={"include_removed": True}).json()[0]["removed"]
    r = client.post(url(s, f"/adjustments/{adj}/withdraw"), headers=s["h"], json={"reason": "Bank reversed it"})
    assert r.json()["status"] == "void"


def test_exception_documents_survive_reruns(client, october):
    s = october
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    r = client.post(url(s, "/documents"), headers=s["h"], files={"file": ("cheque copy.pdf", PDF)},
                    data={"exception_id": ex["id"]})
    assert r.status_code == 201
    client.post(url(s, "/runs"), headers=s["h"])
    ex2 = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    assert ex2["id"] != ex["id"]
    docs = client.get(url(s, "/documents"), headers=s["h"], params={"exception_id": ex2["id"]}).json()
    assert [d["file_name"] for d in docs] == ["cheque copy.pdf"]


def test_reclassification_updates_proposals(client, october):
    s = october
    ex = exc_map(client, s["h"], s["rec"]["id"])["RTGS90012"]
    client.post(url(s, "/adjustments/accept"), headers=s["h"], json={"all_proposed": True})
    r = client.post(f"{BASE}/exceptions/{ex['id']}/reclassify", headers=s["h"],
                    json={"classification": "bank_error", "reason": "Not our dividend"})
    assert r.status_code == 200
    assert "RTGS90012" not in adj_by_ref(client, s)                      # no automatic adjustment for a bank error
    c = calc(client, s)
    assert c["difference"] == "60000.00" and not c["balanced"]
    client.post(f"{BASE}/exceptions/{ex['id']}/reclassify", headers=s["h"],
                json={"classification": "direct_credit", "reason": "Confirmed with the bank"})
    a = adj_by_ref(client, s)["RTGS90012"]
    assert a["status"] == "proposed" and a["amount"] == "60000.00"


def test_statement_running_past_period_end(client, setup):
    s = setup
    rows = [("02/10/2026", "DEP1", "Cash deposit", "1000.00"), ("03/11/2026", "DEP2", "Cash deposit", "500.00")]
    data, closing = statement(rows, opening="100000.00", first_day="01/10/2026")
    accept(client, s["h"], s["acct"]["id"], data, kind="bank_statement",
           period={"period_start": "2026-10-01", "period_end": "2026-11-05"}, closing_balance=closing)
    cb, total = cashbook([("02/10/2026", "R1", "DEP1", "Cash banked", "1000.00")])
    accept(client, s["h"], s["acct"]["id"], cb, kind="cashbook",
           period={"period_start": "2026-10-01", "period_end": "2026-10-31"}, opening_balance="100000",
           closing_balance=str(Decimal(100000) + total))
    rec = client.post(f"{BASE}/reconciliations", headers=s["h"], json={
        "bank_account_id": s["acct"]["id"], "period_start": "2026-10-01", "period_end": "2026-10-31"}).json()
    client.post(f"{BASE}/reconciliations/{rec['id']}/runs", headers=s["h"])
    c = client.get(f"{BASE}/reconciliations/{rec['id']}/calculation", headers=s["h"]).json()
    assert closing == "101500.00" and c["statement_closing"] == "101000.00"   # November deposit removed
    assert c["balanced"] and any("taken back" in n for n in c["notes"])


def test_isolation(client, october, make_org, login):
    s = october
    doc = client.post(url(s, "/documents"), headers=s["h"], files={"file": ("a.pdf", PDF)}).json()
    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["member"], org_b)
    assert client.get(url(s, "/calculation"), headers=hb).status_code == 404
    assert client.get(url(s, "/adjustments"), headers=hb).status_code == 404
    assert client.get(url(s, f"/documents/{doc['id']}/download"), headers=hb).status_code == 404
    assert client.post(url(s, "/documents"), headers=hb, files={"file": ("a.pdf", PDF)}).status_code == 404
    assert client.post(url(s, "/complete"), headers=hb, json={}).status_code == 404


def test_ai_cannot_change_the_calculation(client, october):
    """Specification: AI must not change calculation results."""
    s = october

    class Fake:
        name, model = "fake", "fake"

        def complete(self, req):
            return AIResponse({"summary": "The difference should be 1,000,000.00", "facts": [], "hypotheses": [],
                               "missing_evidence": [], "suggested_actions": ["Change the balance"],
                               "suggested_classification": "bank_error"}, "fake")

    before = calc(client, s)
    set_provider_override(Fake())
    try:
        ex = exc_map(client, s["h"], s["rec"]["id"])["RTGS90012"]
        r = client.post("/api/v1/ai/tasks/bank_reconciliation/explain_exception", headers=s["h"],
                        json={"subject_id": ex["id"]})
        assert r.status_code == 200 and r.json()["status"] == "completed"
    finally:
        set_provider_override(None)
    after = calc(client, s)
    assert after == before
    assert exc_map(client, s["h"], s["rec"]["id"])["RTGS90012"]["classification"] == "direct_credit"


@pytest.mark.parametrize("component", ["deposits_in_transit", "unrecorded_bank_credits"])
def test_sign_rules_for_positive_components(client, october, component):
    s = october
    r = client.post(url(s, "/adjustments"), headers=s["h"], json={
        "component": component, "amount": "-5.00", "description": "wrong sign"})
    assert r.status_code == 422 and "positive" in r.json()["detail"]
