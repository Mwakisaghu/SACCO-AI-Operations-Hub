"""Import workflow through the API: upload -> map -> validate -> accept, with every Phase 2 scenario."""

import io
from decimal import Decimal

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from app.agents.bank_reconciliation.models import BankStatement, BankTransaction, CashbookTransaction
from app.platform.models import ImportRow

BASE = "/api/v1/agents/bank-reconciliation"
OCT = {"period_start": "2026-10-01", "period_end": "2026-10-31"}
NOV = {"period_start": "2026-11-01", "period_end": "2026-11-30"}


def statement_csv(rows, *, account="1000000001", opening="100,000.00", header="Trans Date,Value Date,Reference,"
                  "Narration,Debit,Credit,Balance") -> bytes:
    lines = ["SYNTHETIC BANK PLC - STATEMENT (SAMPLE DATA)", f"Account Number: {account}", "", header]
    if opening is not None:
        lines.append(f'01/10/2026,01/10/2026,,Opening Balance,,,"{opening}"')
    lines += rows
    return ("\n".join(lines) + "\n").encode()


GOOD_ROWS = [
    '02/10/2026,02/10/2026,DEP001,Cash deposit Westlands,,"50,000.00","150,000.00"',
    '05/10/2026,05/10/2026,CHQ1001,Cheque 1001 supplier,"20,000.00",,"130,000.00"',
    '10/10/2026,10/10/2026,FEE,Ledger fees,"150.00",,"129,850.00"',
]


@pytest.fixture
def setup(client, make_org, login):
    org, users = make_org()
    admin = login(users["administrator"], org)
    cb = client.post(f"{BASE}/cashbook-accounts", headers=admin,
                     json={"gl_account_no": "20100", "name": "NCBA Ops GL", "currency": "KES"}).json()
    acct = client.post(f"{BASE}/bank-accounts", headers=admin, json={
        "bank_name": "NCBA Bank", "bank_code": "NCBA", "account_name": "Ops", "account_number": "1000000001",
        "currency": "KES", "opening_balance": "100000.00", "cashbook_account_id": cb["id"]}).json()
    return {"org": org, "users": users, "acct": acct, "h": login(users["accountant"], org), "admin": admin}


def upload(client, h, acct_id, data, *, kind="bank_statement", name="statement.csv", period=OCT, **extra):
    form = {"kind": kind, "bank_account_id": acct_id, **period, **{k: v for k, v in extra.items() if v is not None}}
    return client.post(f"{BASE}/imports", headers=h, data=form, files={"file": (name, data, "text/csv")})


def map_and_validate(client, h, batch, *, save_as=None, **overrides):
    cfg = {**batch["suggested_mapping"], **overrides}
    body = {"config": cfg}
    if save_as:
        body["save_as"] = save_as
    return client.post(f"{BASE}/imports/{batch['id']}/mapping", headers=h, json=body)


def checks(batch):
    return {c["check"]: c for c in batch["report"]["checks"]}


# --- happy path --------------------------------------------------------------------------------------------
def test_statement_import_end_to_end(client, setup, db):
    s = setup
    r = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS), closing_balance="129,850.00")
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["status"] == "needs_mapping"            # first time: no saved profile yet
    assert b["table"]["header_row"] == 3 and "Account Number: 1000000001" in b["table"]["preamble"]
    assert b["suggested_mapping"]["columns"]["description"] == "Narration"

    v = map_and_validate(client, s["h"], b, save_as="Synthetic bank CSV")
    assert v.status_code == 200, v.text
    v = v.json()
    c = checks(v)
    assert v["status"] == "validated" and v["blocking"] is False, c
    assert c["running_balance"]["level"] == "passed"
    assert c["opening_balance"]["level"] == "passed"
    assert c["closing_balance"]["level"] == "passed"
    assert c["account_number"]["level"] == "passed"
    assert c["references"]["level"] == "passed"
    assert v["summary"]["opening_balance"] == "100000.00" and v["summary"]["closing_balance"] == "129850.00"
    assert v["summary"]["valid"] == 3 and v["summary"]["skipped"] == 1
    assert v["profile"]["name"] == "Synthetic bank CSV"

    a = client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"])
    assert a.status_code == 200, a.text
    assert a.json()["status"] == "accepted" and a.json()["result"]["transactions"] == 3

    txns = {t.reference: t for t in db.scalars(select(BankTransaction))}
    # Bank credit = money in = positive signed amount; bank debit = money out = negative.
    assert txns["DEP001"].signed_amount == Decimal("50000.00") and txns["DEP001"].credit == Decimal("50000.00")
    assert txns["CHQ1001"].signed_amount == Decimal("-20000.00")
    assert txns["CHQ1001"].original_values["Debit"] == "20,000.00"   # source text preserved
    assert txns["CHQ1001"].source_row_number == 7
    stmt = db.scalars(select(BankStatement)).one()
    assert (stmt.opening_balance, stmt.closing_balance) == (Decimal("100000.00"), Decimal("129850.00"))

    lst = client.get(f"{BASE}/transactions", headers=s["h"], params={"kind": "bank_statement"}).json()
    assert lst["total"] == 3 and lst["items"][0]["signed_amount"] == "50000.00"


def test_saved_profile_is_reused_automatically(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS), closing_balance="129850").json()
    map_and_validate(client, s["h"], b, save_as="Synthetic bank CSV")
    client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"])
    nov_rows = ['03/11/2026,03/11/2026,DEP002,Deposit,,"1,000.00","130,850.00"']
    data = statement_csv(nov_rows, opening="129,850.00").replace(b"01/10/2026,01/10/2026,,Opening",
                                                                  b"01/11/2026,01/11/2026,,Opening")
    b2 = upload(client, s["h"], s["acct"]["id"], data, period=NOV).json()
    assert b2["status"] == "validated"                # mapped by the saved profile, no manual mapping
    assert b2["profile"]["name"] == "Synthetic bank CSV"
    assert checks(b2)["opening_balance"]["level"] == "passed"   # agrees with October's closing balance


def test_cashbook_import_and_direction_convention(client, setup, db):
    s = setup
    csv_ = ("Posting Date,Document No,External Document No,Description,Debit,Credit,Account No\n"
            "02/10/2026,RCPT-01,DEP001,Cash deposit Westlands,\"50,000.00\",,20100\n"
            "04/10/2026,PV-1001,CHQ1001,Supplier payment,,\"20,000.00\",20100\n"
            "06/10/2026,JV-9,,Other bank GL entry,500.00,,20200\n").encode()
    b = upload(client, s["h"], s["acct"]["id"], csv_, kind="cashbook", name="cashbook.csv",
               opening_balance="100000", closing_balance="130000").json()
    v = map_and_validate(client, s["h"], b).json()
    c = checks(v)
    assert v["blocking"] is False, c
    assert c["gl_account"]["level"] == "info" and c["gl_account"]["rows"] == [4]
    assert c["closing_balance"]["level"] == "passed"
    assert v["summary"]["skipped"] == 1
    assert client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"]).status_code == 200
    deposit = db.scalars(select(CashbookTransaction).where(CashbookTransaction.document_no == "RCPT-01")).one()
    # Spec example: KES 50,000 deposit = cashbook GL debit 50,000 = bank credit 50,000 -> both +50,000.
    assert deposit.debit == Decimal("50000.00") and deposit.signed_amount == Decimal("50000.00")
    payment = db.scalars(select(CashbookTransaction).where(CashbookTransaction.document_no == "PV-1001")).one()
    assert payment.signed_amount == Decimal("-20000.00")
    # The excluded row is preserved with its reason.
    skipped = db.scalars(select(ImportRow).where(ImportRow.status == "skipped")).one()
    assert "GL account 20200" in skipped.issues[-1]["message"]


def test_xlsx_statement_upload(client, setup):
    s = setup
    wb = Workbook()
    ws = wb.active
    for r in (["Statement 1000000001 (SAMPLE)"], [], ["Transaction Date", "Reference", "Description", "Debit",
                                                       "Credit", "Balance"],
              ["2026-10-02", "DEP1", "Deposit", None, 1000.0, 101000.0],
              ["2026-10-03", "FEE1", "Charge", 25.5, None, 100974.5]):
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    b = upload(client, s["h"], s["acct"]["id"], buf.getvalue(), name="stmt.xlsx", opening_balance="100000").json()
    v = map_and_validate(client, s["h"], b).json()
    assert v["blocking"] is False, checks(v)
    assert v["summary"]["closing_balance"] == "100974.50"


# --- validation failures ---------------------------------------------------------------------------------------
def test_running_balance_break_blocks_acceptance(client, setup):
    s = setup
    rows = [GOOD_ROWS[0], '05/10/2026,05/10/2026,CHQ1001,Cheque,"20,000.00",,"125,000.00"']
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(rows)).json()
    v = map_and_validate(client, s["h"], b).json()
    c = checks(v)
    assert c["running_balance"]["level"] == "error" and c["running_balance"]["rows"] == [7]
    assert "expected 130,000.00" in c["running_balance"]["message"]
    assert v["blocking"] is True
    r = client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"])
    assert r.status_code == 422


def test_closing_balance_mismatch(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS), closing_balance="130,000.00").json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["closing_balance"]["level"] == "error" and "disagree" in c["closing_balance"]["message"]


def test_invalid_opening_balance_against_previous_statement(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    map_and_validate(client, s["h"], b)
    client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"])
    data = statement_csv(['03/11/2026,03/11/2026,DEP2,Deposit,,"1,000.00","2,000.00"'], opening="1,000.00")
    data = data.replace(b"01/10/2026,01/10/2026,,Opening", b"01/11/2026,01/11/2026,,Opening")
    b2 = upload(client, s["h"], s["acct"]["id"], data, period=NOV).json()
    c = checks(map_and_validate(client, s["h"], b2).json())
    assert c["opening_balance"]["level"] == "error"
    assert "previous statement" in c["opening_balance"]["message"]


def test_declared_opening_disagreeing_with_file(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS), opening_balance="99,000.00").json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["opening_balance"]["level"] == "error" and "disagree" in c["opening_balance"]["message"]


def test_rows_outside_period_are_rejected_and_preserved(client, setup):
    s = setup
    rows = GOOD_ROWS + ['02/11/2026,02/11/2026,LATE,November item,"10.00",,"129,840.00"']
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(rows)).json()
    v = map_and_validate(client, s["h"], b).json()
    assert v["blocking"] and v["summary"]["rejected"] == 1
    rej = client.get(f"{BASE}/imports/{b['id']}/rows", headers=s["h"], params={"status": "rejected"}).json()
    assert rej["total"] == 1 and rej["items"][0]["raw"]["Reference"] == "LATE"
    assert "outside the period" in rej["items"][0]["issues"][0]["message"]


def test_duplicate_file_and_overlapping_period(client, setup):
    s = setup
    data = statement_csv(GOOD_ROWS)
    b = upload(client, s["h"], s["acct"]["id"], data).json()
    map_and_validate(client, s["h"], b, save_as="P1")
    client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"])
    again = upload(client, s["h"], s["acct"]["id"], data).json()
    c = checks(again)
    assert c["duplicate_file"]["level"] == "error" and c["period_overlap"]["level"] == "error"
    assert client.post(f"{BASE}/imports/{again['id']}/accept", headers=s["h"]).status_code == 422


def test_ambiguous_dates_warn(client, setup):
    s = setup
    rows = ['02/10/2026,02/10/2026,DEP001,Deposit,,"50,000.00","150,000.00"']
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(rows)).json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["date_format"]["level"] == "warning"


def test_statement_for_a_different_account_is_an_error(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS, account="9999-999-999")).json()
    v = map_and_validate(client, s["h"], b).json()
    assert checks(v)["account_number"]["level"] == "error" and "9999999999" in checks(v)["account_number"]["message"]
    assert v["blocking"] is True


def test_missing_account_number_and_references_warn(client, setup):
    s = setup
    rows = ['02/10/2026,02/10/2026,,Deposit no ref,,"50,000.00","150,000.00"']
    data = statement_csv(rows).replace(b"Account Number: 1000000001", b"Customer statement")
    b = upload(client, s["h"], s["acct"]["id"], data).json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["account_number"]["level"] == "warning" and c["references"]["level"] == "warning"


def test_formula_text_is_flagged(client, setup):
    s = setup
    rows = ['02/10/2026,02/10/2026,DEP1,"=HYPERLINK(""http://x"")",,"50,000.00","150,000.00"']
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(rows)).json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["formula_text"]["level"] == "warning"


# --- upload validation --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("period,msg", [
    ({"period_start": "2026-10-31", "period_end": "2026-10-01"}, "start date is after"),
    ({"period_start": "2026-12-01", "period_end": "2027-01-31"}, "in the future"),
    ({"period_start": "01/10/2026", "period_end": "31/10/2026"}, "YYYY-MM-DD"),
])
def test_invalid_statement_period(client, setup, period, msg):
    r = upload(client, setup["h"], setup["acct"]["id"], statement_csv(GOOD_ROWS), period=period)
    assert r.status_code == 422 and msg in r.json()["detail"]


@pytest.mark.parametrize("name,data", [
    ("statement.pdf", b"%PDF-1.7"), ("statement.xlsm", b"PK\x03\x04"), ("statement.xlsx", b"not a workbook"),
    ("statement.csv", b"\x00\x00binary\x00"), ("statement.csv", b""),
])
def test_invalid_and_malformed_files_rejected(client, setup, name, data):
    r = upload(client, setup["h"], setup["acct"]["id"], data, name=name)
    assert r.status_code == 422


def test_file_size_limit(client, setup, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    r = upload(client, setup["h"], setup["acct"]["id"], b"a,b\n" + b"1,2\n" * 400_000)
    assert r.status_code == 422 and "limit" in r.json()["detail"]


def test_cashbook_requires_linked_gl(client, setup):
    s = setup
    acct = client.post(f"{BASE}/bank-accounts", headers=s["admin"], json={
        "bank_name": "KCB Bank", "bank_code": "KCB", "account_name": "Unlinked", "account_number": "2000000002",
        "currency": "KES"})
    assert acct.status_code == 201, acct.text
    r = upload(client, s["h"], acct.json()["id"], b"Date,Description,Debit,Credit\n", kind="cashbook")
    assert r.status_code == 422 and "cashbook GL" in r.json()["detail"]


def test_incomplete_mapping_is_refused(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    cfg = dict(b["suggested_mapping"])
    cfg["columns"] = {k: v for k, v in cfg["columns"].items() if k != "description"}
    r = client.post(f"{BASE}/imports/{b['id']}/mapping", headers=s["h"], json={"config": cfg})
    assert r.status_code == 422 and "Description" in r.json()["detail"]


# --- lifecycle --------------------------------------------------------------------------------------------------
def test_discard_and_accept_rules(client, setup):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    assert client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"]).status_code == 409  # not validated yet
    assert client.post(f"{BASE}/imports/{b['id']}/discard", headers=s["h"], json={"reason": ""}).status_code == 422
    assert client.post(f"{BASE}/imports/{b['id']}/discard", headers=s["h"],
                       json={"reason": "Wrong file uploaded"}).json()["status"] == "discarded"
    b2 = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    map_and_validate(client, s["h"], b2)
    assert client.post(f"{BASE}/imports/{b2['id']}/accept", headers=s["h"]).status_code == 200
    assert client.post(f"{BASE}/imports/{b2['id']}/accept", headers=s["h"]).status_code == 409
    assert client.post(f"{BASE}/imports/{b2['id']}/discard", headers=s["h"],
                       json={"reason": "try"}).status_code == 409
    assert client.post(f"{BASE}/imports/{b2['id']}/mapping", headers=s["h"],
                       json={"config": b2["suggested_mapping"]}).status_code == 409


def test_original_file_is_preserved_byte_for_byte(client, setup):
    s = setup
    data = statement_csv(GOOD_ROWS)
    b = upload(client, s["h"], s["acct"]["id"], data).json()
    r = client.get(f"{BASE}/imports/{b['id']}/file", headers=s["h"])
    assert r.status_code == 200 and r.content == data


def test_templates_download(client, setup):
    s = setup
    x = client.get(f"{BASE}/templates/cashbook.xlsx", headers=s["h"])
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert [c.value for c in wb["Data"][1]] == ["Posting_Date", "Document_No", "External_Document_No", "Description",
                                                 "Debit", "Credit", "Account_No", "Currency_Code", "Amount",
                                                 "Source_System", "Branch_Code"]
    assert "Instructions" in wb.sheetnames
    c = client.get(f"{BASE}/templates/bank_statement.csv", headers=s["h"])
    assert c.text.lstrip("﻿").startswith("Transaction_Date,Value_Date,Reference")


def test_template_round_trip_maps_without_manual_work(client, setup):
    """A file built from our own template is mapped completely by the suggestion."""
    s = setup
    data = ("Posting_Date,Document_No,External_Document_No,Description,Debit,Credit,Account_No,Currency_Code,Amount,"
            "Source_System,Branch_Code\n02/10/2026,R1,,Deposit,100.00,,20100,KES,,BC,HQ\n").encode()
    b = upload(client, s["h"], s["acct"]["id"], data, kind="cashbook", opening_balance="0", closing_balance="100").json()
    cols = b["suggested_mapping"]["columns"]
    assert set(cols) == {"posting_date", "document_no", "external_document_no", "description", "debit", "credit",
                         "account_no", "currency_code", "source_system", "branch_code"}
    assert map_and_validate(client, s["h"], b).json()["blocking"] is False


# --- permissions, isolation, agent enablement ------------------------------------------------------------------
def test_import_permissions(client, setup, login):
    s = setup
    for role, code in [("internal_auditor", 403), ("administrator", 403), ("finance_supervisor", 403),
                       ("finance_officer", 201)]:
        r = upload(client, login(s["users"][role], s["org"]), s["acct"]["id"], statement_csv(GOOD_ROWS))
        assert r.status_code == code, (role, r.text)
    assert client.get(f"{BASE}/imports", headers=login(s["users"]["internal_auditor"], s["org"])).status_code == 200


def test_saving_profile_requires_mapping_permission(client, setup, db):
    """Accountants hold mapping.manage; this guards the rule if a role without it imports."""
    from app.core.permissions import Perm
    from app.platform.models import Permission, Role

    s = setup
    role = db.scalars(select(Role).where(Role.code == "accountant")).one()
    role.permissions = [p for p in role.permissions if p.code != Perm.MAPPING_MANAGE]
    db.commit()
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    assert map_and_validate(client, s["h"], b, save_as="Nope").status_code == 403
    assert map_and_validate(client, s["h"], b).status_code == 200
    _ = Permission


def test_import_isolation_between_organisations(client, setup, make_org, login):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    org_b, users_b = make_org("ORG-B", "Bravo")
    hb = login(users_b["accountant"], org_b)
    assert client.get(f"{BASE}/imports/{b['id']}", headers=hb).status_code == 404
    assert client.get(f"{BASE}/imports/{b['id']}/file", headers=hb).status_code == 404
    assert client.post(f"{BASE}/imports/{b['id']}/discard", headers=hb, json={"reason": "x" * 5}).status_code == 404
    assert client.get(f"{BASE}/imports", headers=hb).json()["total"] == 0
    # cannot upload against another tenant's bank account
    assert upload(client, hb, s["acct"]["id"], statement_csv(GOOD_ROWS)).status_code == 404
    assert client.get("/api/v1/mapping-profiles", headers=hb).json() == []


def test_agent_catalogue_and_disable(client, setup, login):
    s = setup
    cat = client.get("/api/v1/agents", headers=s["h"]).json()
    assert cat[0]["code"] == "bank_reconciliation" and cat[0]["available"] is True
    assert client.patch("/api/v1/agents/bank_reconciliation", headers=s["h"], json={"enabled": False}).status_code == 403
    assert client.patch("/api/v1/agents/bank_reconciliation", headers=s["admin"],
                        json={"enabled": False}).json()["enabled"] is False
    assert client.get(f"{BASE}/bank-accounts", headers=s["h"]).status_code == 404
    assert client.get("/api/v1/agents", headers=s["h"]).json()[0]["available"] is False
    client.patch("/api/v1/agents/bank-reconciliation", headers=s["admin"], json={"enabled": True})
    assert client.get(f"{BASE}/bank-accounts", headers=s["h"]).status_code == 200


# --- Mapping Studio ------------------------------------------------------------------------------------------------
def test_profile_versioning_and_retirement(client, setup, login):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    v = map_and_validate(client, s["h"], b, save_as="Bank CSV v1").json()
    key = v["profile"]["profile_key"]
    cfg = dict(v["mapping"])
    cfg["date_format"] = "%d/%m/%Y"
    nv = client.post(f"/api/v1/mapping-profiles/{key}/versions", headers=s["h"],
                     json={"config": cfg, "note": "Pin the date format"})
    assert nv.status_code == 201 and nv.json()["version"] == 2
    versions = client.get(f"/api/v1/mapping-profiles/{key}/versions", headers=s["h"]).json()
    assert [x["version"] for x in versions] == [2, 1] and [x["is_current"] for x in versions] == [True, False]
    assert versions[1]["config"]["date_format"] is None        # old version kept unchanged

    auditor = login(s["users"]["internal_auditor"], s["org"])
    assert client.get("/api/v1/mapping-profiles", headers=auditor).status_code == 200
    assert client.post(f"/api/v1/mapping-profiles/{key}/retire", headers=auditor,
                       json={"retired": True, "reason": "x" * 5}).status_code == 403

    assert client.post(f"/api/v1/mapping-profiles/{key}/retire", headers=s["h"],
                       json={"retired": True, "reason": "Bank changed layout"}).json()["retired"] is True
    again = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    assert again["status"] == "needs_mapping"                  # retired profiles are not auto-applied
    schemas = client.get("/api/v1/ingestion/schemas", headers=s["h"]).json()
    assert {x["code"] for x in schemas} == {"bank_reconciliation.bank_statement", "bank_reconciliation.cashbook"}


def test_import_actions_are_audited(client, setup, login):
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], statement_csv(GOOD_ROWS)).json()
    map_and_validate(client, s["h"], b, save_as="Audited")
    client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"])
    logs = client.get("/api/v1/audit-logs", headers=login(s["users"]["internal_auditor"], s["org"]),
                      params={"entity_id": b["id"]}).json()
    assert {e["action"] for e in logs} == {"import.uploaded", "import.validated", "import.accepted"}
