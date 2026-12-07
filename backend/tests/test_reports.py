"""Phase 7: reports and Business Central outputs, through the API.

October fixture: statement closing 387,300.00; adjusted balances 409,550.00. Open items: deposit in
transit DEP2610003 +49,750, unpresented cheque CHQ004530 -27,500, direct credit RTGS90012 +60,000,
ledger fees LF1510 -1,250. Suggested match TRF0001 / PV-1203 awaits review.
"""

import csv
import io
from datetime import date
from decimal import Decimal

import pdfplumber
import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.agents.bank_reconciliation.reports.journal import (
    JournalOptions,
    validate_options,
)
from app.agents.bank_reconciliation.reports.naming import period_part
from app.agents.bank_reconciliation.reports.workbook import SHEETS
from app.platform.ai.provider import AIResponse
from app.platform.ai.service import set_provider_override
from app.platform.exports import file_part, safe_text
from app.platform.storage import get_storage
from tests.test_ai_assistance import build_november, complete_october
from tests.test_reconciliation_api import (
    BASE,
    NOV,
    OCT_BANK,
    accept,
    cashbook,
    exc_map,
    statement,
)

HEADER = ["Organisation", "Bank", "Bank account", "Currency", "Reconciliation period", "Preparation date",
          "Prepared by", "Run ID", "Preparation status", "Review and approval status"]
OFFSETS = {"direct_credits": "40100", "bank_charges": "", "direct_debits": "", "cashbook_corrections": ""}


def gen(client, s, kind, rec_id=None, **body):
    return client.post(f"{BASE}/reconciliations/{rec_id or s['rec']['id']}/reports", headers=s["h"],
                       json={"kind": kind, **body})


def fetch(client, s, report):
    r = client.get(f"{BASE}/reports/{report['id']}/download", headers=s["h"])
    assert r.status_code == 200, r.text
    return r


def workbook(client, s, **body):
    r = gen(client, s, "reconciliation_workbook", **body)
    assert r.status_code == 201, r.text
    return r.json(), load_workbook(io.BytesIO(fetch(client, s, r.json()).content))


def col(ws, title):
    """Values of a table column (header row found by title), excluding the totals row."""
    for row in ws.iter_rows():
        for c in row:
            if c.value == title:
                vals = []
                for r in range(c.row + 1, ws.max_row + 1):
                    v = ws.cell(row=r, column=c.column).value
                    first = ws.cell(row=r, column=1).value
                    if isinstance(first, str) and first.startswith("Total ("):
                        break
                    vals.append(v)
                return vals
    raise AssertionError(f"column {title} not found in {ws.title}")


def pdf_text(content: bytes) -> tuple[str, list]:
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages), [(p.width, p.height) for p in pdf.pages]


def journal_body(**over):
    return {"kind": "bc_general_journal",
            "journal": {"bc_bank_account_no": "NCBA-OPS", "offset_accounts": OFFSETS, **over}}


# --- units --------------------------------------------------------------------------------------------------
def test_naming_and_safety_units():
    assert period_part(date(2026, 10, 1), date(2026, 10, 31)) == "2026-10"
    assert period_part(date(2026, 2, 1), date(2026, 2, 28)) == "2026-02"
    assert period_part(date(2026, 10, 1), date(2026, 10, 15)) == "20261001-20261015"
    assert file_part("Co-operative Bank / Ltd") == "Co-operative-Bank-Ltd" and file_part("") == "x"
    assert [safe_text(v) for v in ("=1+1", "+2", "-3", "@A1", "\tx", "ok", None)] == \
        ["'=1+1", "'+2", "'-3", "'@A1", "'\tx", "ok", None]
    ok = JournalOptions(bc_bank_account_no="NCBA-OPS", offset_accounts={"bank_charges": "60500"})
    assert validate_options(ok) == []
    bad = JournalOptions(bc_bank_account_no="", offset_accounts={"nope": "1"}, document_no_prefix="TOO-LONG-1",
                         columns=("Description",), template_name="x" * 11)
    errors = " ".join(validate_options(bad))
    for part in ("bank account No.", "Unknown offset", "prefix", "Amount and Account No.", "Template name"):
        assert part in errors


# --- workbook -------------------------------------------------------------------------------------------------
def test_workbook_sheets_header_and_figures(client, october):
    s = october
    rep, wb = workbook(client, s)
    assert rep["file_name"] == "SACCO_Bank_Reconciliation_NCBA-Bank_1000000001_2026-10_DRAFT.xlsx"
    assert rep["kind_label"] == "Excel reconciliation workbook" and len(rep["sha256"]) == 64
    assert wb.sheetnames == list(SHEETS)
    run_id = s["run"]["run_id"] if "run_id" in s["run"] else s["run"]["id"]
    for ws in wb.worksheets:
        assert [ws.cell(row=r, column=1).value for r in range(2, 12)] == HEADER, ws.title
        values = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value for r in range(2, 12)}
        assert values["Organisation"] == "Alpha SACCO" and values["Currency"] == "KES"
        assert values["Bank account"] == "Ops · 1000000001" and run_id in values["Run ID"]
        assert values["Preparation status"].startswith("Draft") and "No separate approval" in values[
            "Review and approval status"]
        assert ws.cell(row=12, column=1).value.startswith("DRAFT")

    summ = {r[0].value: r[1].value for r in wb["01_Summary"].iter_rows() if r[0].value}
    assert summ["Adjusted bank balance"] == summ["Adjusted cashbook balance"] == 409550
    assert summ["Statement closing balance"] == 387300 and summ["Remaining difference"] == 0
    assert summ["Balanced"] == "Yes"
    assert isinstance(summ["Adjusted bank balance"], int | float)          # a number, not text

    assert len(col(wb["02_Matched"], "Match ID")) == 5
    assert col(wb["10_Potential_Matches"], "Review status") == ["Pending"]
    assert set(col(wb["03_Bank_Unmatched"], "Reference")) == {"RTGS90012", "LF1510"}
    assert set(col(wb["04_Cashbook_Unmatched"], "Reference")) == {"CHQ004530", "DEP2610003"}
    assert col(wb["05_Deposits_Transit"], "Amount") == [49750]
    assert col(wb["06_Unpresented"], "Amount") == [-27500]
    assert col(wb["07_Bank_Charges"], "Reference") == ["LF1510"]
    assert col(wb["08_Direct_Credits"], "Reference") == ["RTGS90012"]
    assert col(wb["09_Duplicates"], "Transaction ID")[0] == "No items."
    assert sorted(col(wb["11_Adjustments"], "Status")[:4]) == ["Proposed"] * 4
    rec_sheet = {r[0].value: r[2].value for r in wb["12_Reconciliation"].iter_rows() if r[0].value}
    assert rec_sheet["Adjusted bank balance"] == 409550 and rec_sheet["Balance per bank statement"] == 387300
    assert "reconciliation.created" in col(wb["13_Audit_Log"], "Action")
    # totals row of 06 equals the component total from the engine
    ws = wb["06_Unpresented"]
    total_row = next(r for r in ws.iter_rows() if isinstance(r[0].value, str) and r[0].value.startswith("Total ("))
    assert total_row[5].value == -27500


def test_text_from_users_cannot_become_a_formula(client, october):
    s = october
    ex = exc_map(client, s["h"], s["rec"]["id"])["CHQ004530"]
    evil = "=HYPERLINK(\"http://evil.example\",\"click\")"
    assert client.post(f"{BASE}/exceptions/{ex['id']}/notes", headers=s["h"], json={"body": evil}).status_code == 201
    _, wb = workbook(client, s)
    cells = [c.value for row in wb["06_Unpresented"].iter_rows() for c in row if isinstance(c.value, str)]
    assert "'" + evil in cells and evil not in cells
    assert all(not (isinstance(c.value, str) and c.value.startswith("=")) or c.data_type == "s"
               for ws in wb.worksheets for row in ws.iter_rows() for c in row)


# --- PDFs ----------------------------------------------------------------------------------------------------
def test_statement_and_exception_pdfs(client, october):
    s = october
    r = gen(client, s, "reconciliation_statement_pdf")
    assert r.status_code == 201 and r.json()["file_name"].endswith("_2026-10_DRAFT.pdf")
    resp = fetch(client, s, r.json())
    assert resp.headers["content-type"] == "application/pdf" and resp.content.startswith(b"%PDF")
    assert "attachment" in resp.headers["content-disposition"] and resp.headers["x-content-type-options"] == "nosniff"
    txt, pages = pdf_text(resp.content)
    for part in ("Bank Reconciliation Statement", "Alpha SACCO", "409,550.00", "387,300.00", "(27,500.00)",
                 "Remaining difference", "DRAFT", "Page 1 of", "Prepared by", "Reviewed by", "No separate approval"):
        assert part in txt, part
    assert pages[0][1] > pages[0][0]                                             # portrait

    r = gen(client, s, "exception_report_pdf")
    txt, pages = pdf_text(fetch(client, s, r.json()).content)
    for part in ("Reconciliation Exception Report", "Unpresented Payments", "CHQ004530", "Direct Bank Credits",
                 "RTGS90012", "Subtotal", "All open items", "-27,500.00"):
        assert part in txt, part
    assert pages[0][0] > pages[0][1]                                             # landscape


def test_completed_reports_are_final(client, october):
    s = october
    complete_october(client, s)
    rep, wb = workbook(client, s)
    assert rep["file_name"] == "SACCO_Bank_Reconciliation_NCBA-Bank_1000000001_2026-10.xlsx"
    values = {r[0].value: r[1].value for r in wb["01_Summary"].iter_rows(min_row=2, max_row=11)}
    assert values["Preparation status"] == "Completed"
    assert values["Review and approval status"].startswith("Marked complete by member ORG-A")
    assert not str(wb["01_Summary"].cell(row=12, column=1).value or "").startswith("DRAFT")
    txt, _ = pdf_text(fetch(client, s, gen(client, s, "reconciliation_statement_pdf").json()).content)
    assert "DRAFT" not in txt and "Completed" in txt


# --- Business Central journal --------------------------------------------------------------------------------
def test_business_central_journal(client, october, db):
    s = october
    assert gen(client, s, **journal_body()).status_code == 409          # not completed yet
    d = client.get(f"{BASE}/reconciliations/{s['rec']['id']}/reports/journal-defaults", headers=s["h"]).json()
    assert d["completed"] is False and d["defaults"]["bc_bank_account_no"] == "" and "Amount" in d["all_columns"]
    complete_october(client, s)
    before = [tuple(r) for r in db.execute(text("SELECT id, status, amount FROM adjustments ORDER BY id"))]

    r = gen(client, s, **journal_body(bc_bank_account_no=""))
    assert r.status_code == 422 and "bank account No." in r.json()["detail"]
    r = gen(client, s, **journal_body())
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["file_name"] == "SACCO_BC_General_Journal_NCBA-Bank_1000000001_2026-10.xlsx"
    sm = rep["summary"]
    assert sm["lines"] == 2 and sm["total"] == "58750.00"
    assert {(e["component"], e["reason"]) for e in sm["excluded"]} == {
        ("Add: deposits in transit", "timing difference, clears by itself"),
        ("Less: unpresented payments", "timing difference, clears by itself")}
    assert any("Bank charges" in w for w in sm["warnings"])               # no balancing account for charges

    wb = load_workbook(io.BytesIO(fetch(client, s, rep).content))
    assert wb.sheetnames == ["General Journal", "Read me"]
    ws = wb["General Journal"]
    head = [c.value for c in ws[1]]
    assert head == ["Posting Date", "Document Type", "Document No.", "External Document No.", "Account Type",
                    "Account No.", "Description", "Amount", "Bal. Account Type", "Bal. Account No."]
    rows = [dict(zip(head, [c.value for c in r], strict=True)) for r in ws.iter_rows(min_row=2)]
    credit, charge = rows
    assert credit["External Document No."] == "RTGS90012" and credit["Amount"] == 60000
    assert credit["Account Type"] == "Bank Account" and credit["Account No."] == "NCBA-OPS"
    assert credit["Bal. Account Type"] == "G/L Account" and credit["Bal. Account No."] == "40100"
    assert credit["Document No."] == "BREC-2610-001" and credit["Posting Date"].date() == date(2026, 10, 25)
    assert charge["External Document No."] == "LF1510" and charge["Amount"] == -1250
    assert charge["Bal. Account No."] is None and charge["Document No."] == "BREC-2610-002"
    readme = " ".join(str(c.value) for row in wb["Read me"].iter_rows() for c in row if c.value)
    assert "NOT POSTED" in readme and "Edit in Excel" in readme

    # Second export: CSV, every column, period-end dates. Warns that the lines were exported before.
    all_cols = d["all_columns"]
    r = gen(client, s, **journal_body(file_format="csv", columns=all_cols, posting_date="period_end",
                                      template_name="GENERAL", batch_name="BANKREC", document_no_prefix="NCB"))
    assert r.status_code == 201, r.text
    assert any("already exported" in w for w in r.json()["summary"]["warnings"])
    raw = fetch(client, s, r.json()).content
    assert raw.startswith(b"\xef\xbb\xbf")                                  # UTF-8 with BOM for Excel
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert list(rows[0]) == all_cols and len(rows) == 2
    assert rows[0]["Journal Template Name"] == "GENERAL" and rows[0]["Journal Batch Name"] == "BANKREC"
    assert rows[0]["Line No."] == "10000" and rows[1]["Line No."] == "20000"
    assert rows[0]["Posting Date"] == "31/10/2026" and rows[0]["Amount"] == "60000.00"
    assert rows[1]["Amount"] == "-1250.00" and rows[0]["Currency Code"] == "" and rows[0]["Document No."] == "NCB-2610-001"

    d = client.get(f"{BASE}/reconciliations/{s['rec']['id']}/reports/journal-defaults", headers=s["h"]).json()
    assert d["from_previous_export"] and d["defaults"]["document_no_prefix"] == "NCB"
    assert d["defaults"]["offset_accounts"]["direct_credits"] == "40100" and d["defaults"]["file_format"] == "csv"
    # nothing posted, nothing changed
    assert [tuple(r) for r in db.execute(text("SELECT id, status, amount FROM adjustments ORDER BY id"))] == before


def november_with_balances(client, s) -> str:
    """November after a completed October, with cashbook balances so it can balance and be completed."""
    acct = s["acct"]["id"]
    oct_closing = statement(OCT_BANK, opening="100000.00", first_day="01/10/2026")[1]
    data, closing = statement([("03/11/2026", "DEP2610003", "Cash deposit Nyeri", "49750.00"),
                               ("06/11/2026", "004530", "Cheque 004530 presented", "-27500.00"),
                               ("10/11/2026", "DEP2611001", "Cash deposit", "10000.00")],
                              opening=oct_closing, first_day="01/11/2026")
    accept(client, s["h"], acct, data, kind="bank_statement", period=NOV, closing_balance=closing)
    cb, _ = cashbook([("10/11/2026", "RCPT-1001", "DEP2611001", "Cash banked", "10000.00")])
    accept(client, s["h"], acct, cb, kind="cashbook", period=NOV, opening_balance="350800.00",
           closing_balance="360800.00")
    rec = client.post(f"{BASE}/reconciliations", headers=s["h"], json={"bank_account_id": acct, **NOV}).json()
    assert client.post(f"{BASE}/reconciliations/{rec['id']}/runs", headers=s["h"]).status_code == 202
    return rec["id"]


def test_journal_needs_lines_and_dates_stay_in_period(client, october):
    s = october
    complete_october(client, s)
    nov_id = november_with_balances(client, s)
    base = f"{BASE}/reconciliations/{nov_id}"
    assert client.post(f"{base}/adjustments/accept", headers=s["h"], json={"all_proposed": True}).status_code == 200
    calc = client.get(f"{base}/calculation", headers=s["h"]).json()
    assert calc["adjusted_bank"] == calc["adjusted_cashbook"] == "419550.00" and calc["can_complete"], calc
    assert client.post(f"{base}/complete", headers=s["h"], json={}).status_code == 200
    r = gen(client, s, rec_id=nov_id, **journal_body())
    assert r.status_code == 201, r.text
    wb = load_workbook(io.BytesIO(fetch(client, s, r.json()).content))
    dates = [row[0].value.date() for row in wb["General Journal"].iter_rows(min_row=2)]
    # LF1510 and RTGS90012 are October items carried into November: posted at the November period end
    assert len(dates) == 2 and all(dt == date(2026, 11, 30) for dt in dates)


def test_journal_refused_when_nothing_needs_a_cashbook_entry(client, october, monkeypatch):
    from app.agents.bank_reconciliation.services import reports as svc

    s = october
    complete_october(client, s)
    real = svc.build_report_data

    def only_timing_items(*a, **kw):
        data = real(*a, **kw)
        data.adjustments = [x for x in data.adjustments if x["component"] in ("deposits_in_transit",
                                                                            "unpresented_payments")]
        return data

    monkeypatch.setattr(svc, "build_report_data", only_timing_items)
    r = gen(client, s, **journal_body())
    assert r.status_code == 422 and "No accepted adjustments" in r.json()["detail"]
    assert client.get(f"{BASE}/reports", headers=s["h"]).json() == []


# --- history, integrity, audit, isolation -----------------------------------------------------------------
def test_history_out_of_date_integrity_and_audit(client, october, db):
    s = october
    rep, _ = workbook(client, s)
    hist = client.get(f"{BASE}/reconciliations/{s['rec']['id']}/reports", headers=s["h"]).json()
    assert [h["id"] for h in hist] == [rep["id"]] and hist[0]["out_of_date"] is False
    assert hist[0]["created_by"] == "member ORG-A"
    client.post(f"{BASE}/reconciliations/{s['rec']['id']}/adjustments/accept", headers=s["h"],
                json={"all_proposed": True})
    hist = client.get(f"{BASE}/reports", headers=s["h"]).json()
    assert hist[0]["out_of_date"] is True

    rep2, _ = workbook(client, s)                                   # a new file; the old one is kept
    hist = client.get(f"{BASE}/reports", headers=s["h"], params={"kind": "reconciliation_workbook"}).json()
    assert [h["id"] for h in hist] == [rep2["id"], rep["id"]] and hist[0]["out_of_date"] is False

    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE generated_reports SET file_name = 'x'"))
    db.rollback()

    key = db.execute(text("SELECT storage_key FROM generated_reports WHERE id = :i"), {"i": rep["id"]}).scalar()
    path = get_storage()._path(key)
    path.write_bytes(path.read_bytes() + b"tampered")
    r = client.get(f"{BASE}/reports/{rep['id']}/download", headers=s["h"])
    assert r.status_code == 409 and "checksum" in r.json()["detail"]

    log = client.get("/api/v1/audit-logs", headers=s["h"], params={"entity_id": s["rec"]["id"]}).json()
    actions = [e["action"] for e in log]
    assert actions.count("report.generated") == 2 and "report.downloaded" in actions


def test_isolation_permissions_and_preconditions(client, october, make_org, login):
    s = october
    rep, _ = workbook(client, s)
    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["member"], org_b)
    assert client.post(f"{BASE}/reconciliations/{s['rec']['id']}/reports", headers=hb,
                       json={"kind": "reconciliation_workbook"}).status_code == 404
    assert client.get(f"{BASE}/reports/{rep['id']}/download", headers=hb).status_code == 404
    assert client.get(f"{BASE}/reports", headers=hb).json() == []
    assert gen(client, s, "nope").status_code == 422

    nov = build_november(client, s, run_matching=False)
    r = gen(client, s, "reconciliation_workbook", rec_id=nov["rec"]["id"])
    assert r.status_code == 422 and "Run matching first" in r.json()["detail"]


# --- AI commentary ----------------------------------------------------------------------------------------------
def test_ai_commentary_included_only_while_current(client, october):
    s = october

    class Fake:
        name, model = "fake", "fake-model-1"

        def complete(self, req):
            return AIResponse({"title": "October position", "paragraphs": ["The account reconciles in draft."],
                               "risks": [], "actions_required": ["Complete it."]}, self.model, 10, 10)

    set_provider_override(Fake())
    try:
        assert client.post("/api/v1/ai/tasks/bank_reconciliation/management_commentary", headers=s["h"],
                           json={"subject_id": s["rec"]["id"]}).json()["status"] == "completed"
        rep, wb = workbook(client, s)
        text_ = " ".join(str(c.value) for row in wb["01_Summary"].iter_rows() for c in row if c.value)
        assert "written by AI" in text_ and "The account reconciles in draft." in text_
        assert rep["summary"]["ai_commentary_included"] is True
        txt, _ = pdf_text(fetch(client, s, gen(client, s, "reconciliation_statement_pdf").json()).content)
        assert "written by AI" in txt

        rep, wb = workbook(client, s, include_ai_commentary=False)
        assert rep["summary"]["ai_commentary_included"] is False

        client.post(f"{BASE}/reconciliations/{s['rec']['id']}/adjustments/accept", headers=s["h"],
                    json={"all_proposed": True})                    # the commentary is now out of date
        rep, wb = workbook(client, s)
        assert rep["summary"]["ai_commentary_included"] is False
        assert Decimal(str(rep["summary"]["difference"])) == Decimal("0.00")
    finally:
        set_provider_override(None)
