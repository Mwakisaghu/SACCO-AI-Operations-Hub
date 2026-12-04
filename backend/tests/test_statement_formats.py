"""Phase 3: statement formats, bank profiles, extraction verification and Business Central cashbooks."""

import shutil
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.agents.bank_reconciliation import bank_profiles as bp
from app.agents.bank_reconciliation.models import BankStatement, BankTransaction, CashbookTransaction
from app.platform.ingestion.files import detect_file
from app.platform.ingestion.statements.mt940 import parse_mt940
from tests import statement_fixtures as fx
from tests.test_imports_api import BASE, OCT, checks, map_and_validate, setup, upload  # noqa: F401

NCBA_FORM = {"closing_balance": None}


def _accept(client, h, b):
    r = client.post(f"{BASE}/imports/{b['id']}/accept", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# --- detection ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,data,fmt", [
    ("s.sta", fx.mt940(), "mt940"), ("s.txt", fx.mt940(), "mt940"), ("s.xml", fx.camt053(), "camt053"),
    ("s.ofx", fx.ofx(), "ofx"), ("s.qfx", fx.ofx(), "ofx"), ("s.xml", fx.record_xml(), "xml"),
    ("s.pdf", fx.pdf_statement(), "pdf"), ("s.txt", fx.fixed_width_txt(), "txt"),
])
def test_format_detection(name, data, fmt):
    assert detect_file(name, data).format == fmt


def test_bank_detection_by_bic_and_name():
    assert bp.detect("", "KCBLKENXXXX")[0].code == "kcb"
    p, kind, _ = bp.detect("Co-operative Bank of Kenya statement", None)
    assert p.code == "coop" and kind == "name"
    assert bp.detect("Equity Bank Kenya", None)[0].code == "equity"
    assert bp.detect("NIC Bank statement", None)[0].code == "ncba"
    assert bp.detect("NCBA and KCB", None)[1] == "ambiguous"
    assert bp.detect("Some bank", None)[0] is None


def test_all_kenyan_profiles_are_unverified_and_define_no_columns():
    for code in ("ncba", "kcb", "coop", "equity"):
        p = bp.by_code(code)
        assert p.validation_status == bp.UNVERIFIED
        assert "columns" not in p.mapping_defaults        # no invented bank-specific column layouts
    assert bp.by_code("generic").validation_status == bp.GENERIC


# --- MT940 -------------------------------------------------------------------------------------------------
def test_mt940_parser_details():
    t = parse_mt940(fx.mt940().decode())
    assert t.meta["account"] == "1000000001" and t.meta["bank_identifier"] == "CBAFKENX"
    assert t.meta["opening_balance"] == "100000.00" and t.meta["closing_balance"] == "129850.00"
    rows = list(t.data_rows())
    assert rows[0][1][2] == "DEP001" and rows[0][1][7] == Decimal("50000.00")   # credit
    assert rows[1][1][6] == Decimal("20000.00")                                  # debit


def test_mt940_reversal_marks_and_structured_86():
    text = (":20:X\n:25:1000000001\n:28C:1/1\n:60F:C261001KES100,00\n"
            ":61:2610021002RD25,00NTRFREV1//B1\n:86:?20Reversal of?21 charge?32SAMPLE\n:62F:C261031KES125,00\n-")
    t = parse_mt940(text)
    r = list(t.data_rows())[0][1]
    assert r[7] == Decimal("25.00") and "reversal" in r[5]        # RD = reversal of debit -> credit
    assert "Reversal of charge" in r[4]


def test_mt940_import_end_to_end(client, setup, db):  # noqa: F811
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], fx.mt940(), name="stmt.sta").json()
    assert b["status"] == "validated", b          # structured format: no manual mapping
    c = checks(b)
    assert b["blocking"] is False, {k: v for k, v in c.items() if v["level"] == "error"}
    assert c["bank_profile"]["level"] == "info" and "UNVERIFIED" in c["bank_profile"]["message"]
    assert c["bank_detected"]["level"] == "passed" and "CBAFKENX" in c["bank_detected"]["message"]
    assert c["account_number"]["level"] == "passed"
    assert c["running_balance"]["level"] == "passed" and c["closing_balance"]["level"] == "passed"
    assert b["bank_profile"]["code"] == "ncba" and b["statement"]["source_format"] == "mt940"
    _accept(client, s["h"], b)
    stmt = db.scalars(select(BankStatement)).one()
    assert (stmt.source_format, stmt.bank_profile_code, stmt.bank_profile_version) == ("mt940", "ncba", 1)
    assert stmt.statement_reference == "STMT2610SAMPLE" and stmt.closing_balance == Decimal("129850.00")
    assert {t.signed_amount for t in db.scalars(select(BankTransaction))} == {
        Decimal("50000.00"), Decimal("-20000.00"), Decimal("-150.00")}


def test_mt940_from_another_bank_is_blocked(client, setup):  # noqa: F811
    b = upload(client, setup["h"], setup["acct"]["id"], fx.mt940(bic="KCBLKENX"), name="s.sta").json()
    c = checks(b)
    assert c["bank_detected"]["level"] == "error" and "KCB" in c["bank_detected"]["message"] and b["blocking"]


def test_mt940_wrong_account_and_currency(client, setup):  # noqa: F811
    c = checks(upload(client, setup["h"], setup["acct"]["id"], fx.mt940(account="5550001111"), name="s.sta").json())
    assert c["account_number"]["level"] == "error"
    c = checks(upload(client, setup["h"], setup["acct"]["id"], fx.mt940(currency="USD"), name="s.sta").json())
    assert c["statement_currency"]["level"] == "error"


def test_mt940_continuity_break_is_reported(client, setup):  # noqa: F811
    b = upload(client, setup["h"], setup["acct"]["id"], fx.mt940(messages=2, break_continuity=True),
               name="s.sta").json()
    notes = [v for k, v in checks(b).items() if k.startswith("statement_note")]
    assert notes and "missing" in notes[0]["message"]
    assert b["blocking"]  # the break also makes the closing balance disagree


def test_mt940_incomplete_is_refused(client, setup):  # noqa: F811
    r = upload(client, setup["h"], setup["acct"]["id"], fx.mt940(omit_closing=True), name="s.sta")
    assert r.status_code == 422 and ":62F:" in r.json()["detail"]


# --- camt.053, OFX, XML, TXT -------------------------------------------------------------------------------
def test_camt053_import_with_pending_entry(client, setup):  # noqa: F811
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], fx.camt053(bic="CBAFKENX", pending=1), name="s.xml").json()
    c = checks(b)
    assert b["status"] == "validated" and b["blocking"] is False, c
    assert any("not booked" in v["message"] for k, v in c.items() if k.startswith("statement_note"))
    assert b["summary"]["valid"] == 3
    _accept(client, s["h"], b)


def test_camt053_rejects_xml_entities(client, setup):  # noqa: F811
    evil = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><Document><BkToCstmrStmt>&a;'
            b'</BkToCstmrStmt></Document>')
    r = upload(client, setup["h"], setup["acct"]["id"], evil, name="s.xml")
    assert r.status_code == 422 and "safety" in r.json()["detail"]


def test_ofx_import_needs_opening_balance(client, setup):  # noqa: F811
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], fx.ofx(), name="s.ofx").json()
    c = checks(b)
    assert b["status"] == "validated" and c["closing_balance"]["level"] == "warning"
    b2 = upload(client, s["h"], s["acct"]["id"], fx.ofx(), name="s2.ofx", opening_balance="100000").json()
    assert checks(b2)["closing_balance"]["level"] == "passed" and b2["blocking"] is False


def test_record_xml_is_mapped_generically(client, setup):  # noqa: F811
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], fx.record_xml(), name="s.xml").json()
    assert b["status"] == "needs_mapping"
    cols = b["suggested_mapping"]["columns"]
    assert cols["transaction_date"] == "TransactionDate" and cols["description"] == "Narration"
    v = map_and_validate(client, s["h"], b, save_as="NCBA record XML (sample)").json()
    assert v["blocking"] is False, checks(v)
    assert checks(v)["bank_detected"]["level"] == "passed"   # 'NCBA' found in the XML header element


def test_fixed_width_txt(client, setup, make_org, login):  # noqa: F811
    s = setup
    acct = client.post(f"{BASE}/bank-accounts", headers=s["admin"], json={
        "bank_name": "KCB Bank", "bank_code": "KCB", "account_name": "Collections", "account_number": "1000000001",
        "currency": "KES", "opening_balance": "100000.00"}).json()
    b = upload(client, s["h"], acct["id"], fx.fixed_width_txt(), name="kcb.txt").json()
    assert b["table"]["headers"][:3] == ["Trans Date", "Reference", "Narration"]
    v = map_and_validate(client, s["h"], b).json()
    assert v["blocking"] is False, checks(v)
    assert checks(v)["bank_detected"]["level"] == "passed"


# --- PDF and OCR ---------------------------------------------------------------------------------------------
def test_text_pdf_extraction_verified(client, setup):  # noqa: F811
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], fx.pdf_statement(), name="stmt.pdf").json()
    assert b["status"] == "needs_mapping" and b["statement"]["extraction"]["confidence"] == "high"
    assert b["statement"]["extraction"]["method"] == "pdf_text"
    v = map_and_validate(client, s["h"], b, save_as="NCBA PDF (sample)").json()
    c = checks(v)
    assert v["blocking"] is False, {k: x for k, x in c.items() if x["level"] == "error"}
    assert c["extraction"]["level"] == "passed" and c["running_balance"]["level"] == "passed"
    assert v["summary"]["valid"] == 3 and v["summary"]["closing_balance"] == "129850.00"
    ignored = [x["text"] for x in v["statement"]["extraction"]["ignored_lines"]]
    assert any("computer generated" in t for t in ignored)        # footer kept in metadata, not imported
    _accept(client, s["h"], v)


def test_uncertain_pdf_extraction_is_blocked(client, setup):  # noqa: F811
    s = setup
    # No running balance and no declared balances: the rows cannot be proven.
    b = upload(client, s["h"], s["acct"]["id"], fx.pdf_statement(with_balance=False), name="s.pdf").json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["extraction"]["level"] == "error"
    # A mis-read amount breaks the running balance: blocked as well.
    b = upload(client, s["h"], s["acct"]["id"], fx.pdf_statement(wrong_amount_row=1), name="s2.pdf").json()
    v = map_and_validate(client, s["h"], b).json()
    assert checks(v)["running_balance"]["level"] == "error" and checks(v)["extraction"]["level"] == "error"
    assert client.post(f"{BASE}/imports/{b['id']}/accept", headers=s["h"]).status_code == 422


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract not installed")
def test_scanned_pdf_uses_local_ocr(client, setup):  # noqa: F811
    s = setup
    b = upload(client, s["h"], s["acct"]["id"], fx.scanned_pdf(), name="scan.pdf").json()
    ext = b["statement"]["extraction"]
    assert ext["method"] == "ocr" and ext["ocr_provider"] == "tesseract" and ext["ocr_pages"] == [1]
    v = map_and_validate(client, s["h"], b).json()
    c = checks(v)
    assert any("OCR" in x["message"] for k, x in c.items() if k.startswith("statement_note"))
    # OCR output is accepted only if the balance proofs pass; otherwise the import is blocked.
    if v["blocking"]:
        assert c["extraction"]["level"] == "error" or v["summary"]["rejected"] > 0
    else:
        assert c["extraction"]["level"] == "passed"


def test_scanned_pdf_with_ocr_disabled(client, setup, monkeypatch):  # noqa: F811
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ocr_provider", "disabled")
    r = upload(client, setup["h"], setup["acct"]["id"], fx.scanned_pdf(), name="scan.pdf")
    assert r.status_code == 422 and "OCR is disabled" in r.json()["detail"]


def test_corrupt_pdf(client, setup):  # noqa: F811
    r = upload(client, setup["h"], setup["acct"]["id"], b"%PDF-1.7\nbroken", name="s.pdf")
    assert r.status_code == 422


# --- profile selection ----------------------------------------------------------------------------------------
def test_profile_override_and_listing(client, setup):  # noqa: F811
    s = setup
    lst = client.get(f"{BASE}/bank-profiles", headers=s["h"]).json()
    assert {p["code"]: p["validation_status"] for p in lst} == {
        "ncba": "unverified", "kcb": "unverified", "coop": "unverified", "equity": "unverified", "generic": "generic"}
    b = upload(client, s["h"], s["acct"]["id"], fx.mt940(), name="s.sta", bank_profile="generic").json()
    assert b["bank_profile"]["code"] == "generic" and checks(b)["bank_detected"]["level"] == "info"
    r = upload(client, s["h"], s["acct"]["id"], fx.mt940(), name="s.sta", bank_profile="nope")
    assert r.status_code == 422


def test_unexpected_format_for_bank_warns(client, setup):  # noqa: F811
    s = setup
    acct = client.post(f"{BASE}/bank-accounts", headers=s["admin"], json={
        "bank_name": "Equity Bank", "bank_code": "EQUITY", "account_name": "Payroll", "account_number": "1000000001",
        "currency": "KES", "opening_balance": "100000.00"}).json()
    c = checks(upload(client, s["h"], acct["id"], fx.mt940(bic="EQBLKENA"), name="s.sta").json())
    assert c["bank_format"]["level"] == "warning" and c["bank_detected"]["level"] == "passed"


# --- Business Central cashbooks -----------------------------------------------------------------------------
BC_LEDGER = (
    "Entry No.,Posting Date,Document Type,Document No.,Bank Account No.,Description,Amount,Debit Amount,"
    "Credit Amount,External Document No.,Reversed\n"
    "1201,02/10/2026,Payment,RCPT-01,NCBA-OPS,Cash deposit Westlands,50000.,50000.,,DEP001,No\n"
    "1202,05/10/2026,Payment,PV-1001,NCBA-OPS,Supplier payment,-20000.,,20000.,CHQ1001,No\n"
    "1203,06/10/2026,Payment,PV-1002,NCBA-OPS,Duplicate payment (reversed),-700.,,700.,,Yes\n"
    "1204,06/10/2026,Payment,PV-1002,NCBA-OPS,Reversal of PV-1002,700.,700.,,,Yes\n"
    "1300,07/10/2026,Payment,RCPT-02,KCB-COLL,Other bank account,900.,900.,,,No\n"
)


def test_business_central_bank_ledger_export(client, setup, db):  # noqa: F811
    s = setup
    cb_id = s["acct"]["cashbook_account_id"]
    upd = client.patch(f"{BASE}/cashbook-accounts/{cb_id}", headers=s["admin"],
                       json={"external_codes": ["NCBA-OPS", " NCBA-OPS "]})
    assert upd.status_code == 200 and upd.json()["external_codes"] == ["NCBA-OPS"]
    b = upload(client, s["h"], s["acct"]["id"], BC_LEDGER.encode(), kind="cashbook", name="bank_ledger.csv",
               opening_balance="100000", closing_balance="130000").json()
    cols = b["suggested_mapping"]["columns"]
    assert b["suggested_mapping"]["amount_mode"] == "debit_credit"
    assert cols["account_no"] == "Bank Account No." and cols["entry_no"] == "Entry No."
    assert cols["reversed"] == "Reversed" and cols["external_document_no"] == "External Document No."
    v = map_and_validate(client, s["h"], b).json()
    c = checks(v)
    assert v["blocking"] is False, {k: x for k, x in c.items() if x["level"] == "error"}
    assert c["reversals"]["level"] == "warning" and c["reversals"]["rows"] == [4, 5]
    assert c["gl_account"]["rows"] == [6] and "also known as NCBA-OPS" in str(
        client.get(f"{BASE}/imports/{b['id']}/rows", headers=s["h"], params={"status": "skipped"}).json())
    _accept(client, s["h"], v)
    dep = db.scalars(select(CashbookTransaction).where(CashbookTransaction.document_no == "RCPT-01")).one()
    assert dep.signed_amount == Decimal("50000.00") and dep.normalised_values["entry_no"] == "1201"


def test_business_central_gl_entries_signed_amount(client, setup):  # noqa: F811
    s = setup
    data = ("Posting Date,Document No.,G/L Account No.,Description,Amount\n"
            "02/10/2026,RCPT-01,20100,Deposit,\"50,000.00\"\n02/10/2026,PV-1,20100,Payment,-1000.\n").encode()
    b = upload(client, s["h"], s["acct"]["id"], data, kind="cashbook", name="gl.csv",
               opening_balance="0", closing_balance="49000").json()
    assert b["suggested_mapping"]["amount_mode"] == "signed"
    assert b["suggested_mapping"]["signed_positive_means"] == "debit"   # Business Central: + = debit
    v = map_and_validate(client, s["h"], b).json()
    assert v["blocking"] is False, checks(v)


def test_template_still_maps_completely_with_new_fields():
    from app.platform.ingestion.mapping import suggest_mapping
    from app.platform.ingestion.schemas import get_schema

    schema = get_schema("bank_reconciliation.cashbook")
    m = suggest_mapping(list(schema.template_columns), schema)
    assert "source_code" not in m.columns and m.columns["source_system"] == "Source_System"


def test_bank_detection_ignores_other_banks_named_in_narratives(client, setup):  # noqa: F811
    s = setup
    acct = client.post(f"{BASE}/bank-accounts", headers=s["admin"], json={
        "bank_name": "KCB Bank", "bank_code": "KCB", "account_name": "Collections", "account_number": "1000000001",
        "currency": "KES", "opening_balance": "100000.00"}).json()
    txns = [fx.Txn("2026-10-02", "RTGS1", "RTGS transfer to NCBA operations", Decimal("-1000.00"))]
    b = upload(client, s["h"], acct["id"], fx.pdf_statement(bank="KCB Bank", txns=txns), name="kcb.pdf").json()
    c = checks(map_and_validate(client, s["h"], b).json())
    assert c["bank_detected"]["level"] == "passed" and "KCB" in c["bank_detected"]["message"]
