"""Reconciliation runs, match review, exceptions, history and carry-forward through the API."""

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.test_imports_api import BASE, checks, map_and_validate, upload

OCT = {"period_start": "2026-10-01", "period_end": "2026-10-31"}
NOV = {"period_start": "2026-11-01", "period_end": "2026-11-30"}


def _fmt(d: Decimal) -> str:
    return f"{d:,.2f}"


def statement(rows, *, opening: str, first_day: str) -> tuple[bytes, str]:
    """rows: (dd/mm/yyyy, ref, narration, signed amount). Running balances are computed here."""
    bal = Decimal(opening)
    lines = ["SYNTHETIC BANK PLC - STATEMENT (SAMPLE DATA)", "Account Number: 1000000001", "",
             "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance",
             f'{first_day},{first_day},,Opening Balance,,,"{_fmt(bal)}"']
    for d, ref, narr, amt in rows:
        amt = Decimal(amt)
        bal += amt
        dr, cr = (f'"{_fmt(-amt)}"', "") if amt < 0 else ("", f'"{_fmt(amt)}"')
        lines.append(f'{d},{d},{ref},{narr},{dr},{cr},"{_fmt(bal)}"')
    return ("\n".join(lines) + "\n").encode(), str(bal)


def cashbook(rows) -> tuple[bytes, Decimal]:
    """rows: (dd/mm/yyyy, doc, ext ref, description, signed amount)."""
    lines = ["Posting Date,Document No,External Document No,Description,Debit,Credit,Account No"]
    total = Decimal(0)
    for d, doc, ext, desc, amt in rows:
        amt = Decimal(amt)
        total += amt
        dr, cr = (f'"{_fmt(amt)}"', "") if amt > 0 else ("", f'"{_fmt(-amt)}"')
        lines.append(f"{d},{doc},{ext},{desc},{dr},{cr},20100")
    return ("\n".join(lines) + "\n").encode(), total


def accept(client, h, acct_id, data, *, kind, period, **extra):
    b = upload(client, h, acct_id, data, kind=kind, name=f"{kind}.csv", period=period, **extra)
    assert b.status_code == 201, b.text
    v = map_and_validate(client, h, b.json()).json()
    assert v["blocking"] is False, checks(v)
    r = client.post(f"{BASE}/imports/{v['id']}/accept", headers=h)
    assert r.status_code == 200, r.text


OCT_BANK = [("02/10/2026", "DEP2610001", "Cash deposit Westlands branch", "350000.00"),
            ("05/10/2026", "CHQ004512", "Cheque 004512 Office supplies Ltd", "-45600.00"),
            ("07/10/2026", "MPS8KX21Q", "Paybill collections member loans", "128450.00"),
            ("10/10/2026", "EFT77120", "EFT salaries October staff", "-412000.00"),
            ("12/10/2026", "TRF0001", "Transfer to supplier", "-7300.00"),
            ("15/10/2026", "LF1510", "Ledger fees", "-1250.00"),
            ("18/10/2026", "DEP2610002", "Cash deposit Thika branch", "215000.00"),
            ("25/10/2026", "RTGS90012", "RTGS from Partner Bank dividend", "60000.00")]
OCT_BOOK = [("02/10/2026", "RCPT-0921", "DEP2610001", "Cash banked Westlands", "350000.00"),
            ("04/10/2026", "PV-1188", "CHQ004512", "Office supplies Ltd cheque", "-45600.00"),
            ("07/10/2026", "RCPT-0930", "MPS8KX21Q", "Paybill loan repayments", "128450.00"),
            ("10/10/2026", "PV-1201", "EFT77120", "October salaries", "-412000.00"),
            ("14/10/2026", "PV-1203", "", "Supplier payment Acme", "-7300.00"),       # same amount, 2 days later
            ("18/10/2026", "RCPT-0955", "DEP2610002", "Cash banked Thika", "215000.00"),
            ("29/10/2026", "PV-1230", "CHQ004530", "Cheque 004530 Security services", "-27500.00"),
            ("30/10/2026", "RCPT-0978", "DEP2610003", "Cash banked Nyeri", "49750.00")]


@pytest.fixture
def october(client, setup):
    s = setup
    data, closing = statement(OCT_BANK, opening="100000.00", first_day="01/10/2026")
    accept(client, s["h"], s["acct"]["id"], data, kind="bank_statement", period=OCT, closing_balance=closing)
    cb, total = cashbook(OCT_BOOK)
    accept(client, s["h"], s["acct"]["id"], cb, kind="cashbook", period=OCT, opening_balance="100000",
           closing_balance=str(Decimal(100000) + total))
    r = client.post(f"{BASE}/reconciliations", headers=s["h"], json={"bank_account_id": s["acct"]["id"], **OCT})
    assert r.status_code == 201, r.text
    rec = r.json()
    assert rec["inputs"]["bank_transactions"] == 8 and rec["inputs"]["cashbook_transactions"] == 8
    run = client.post(f"{BASE}/reconciliations/{rec['id']}/runs", headers=s["h"])
    assert run.status_code == 202, run.text
    return {**s, "rec": rec, "run": run.json()}


def by_ref(items, side="bank"):
    return {(t[side][0]["reference"] if t[side] else None): t for t in items}


def exc_map(client, h, rec_id, **params):
    r = client.get(f"{BASE}/exceptions", headers=h, params={"reconciliation_id": rec_id, **params})
    assert r.status_code == 200, r.text
    return {e["reference"] or e["description"]: e for e in r.json()}


def test_run_end_to_end(client, october):
    s, rec_id = october, october["rec"]["id"]
    run = s["run"]
    assert run["status"] == "completed" and run["is_current"] and run["run_number"] == 1
    assert run["stats"]["exact"] == 5 and run["stats"]["suggested"] == 1
    assert run["config"]["date_tolerance_days"] == 3 and run["config"]["amount_tolerance"] == "0.00"
    assert run["summary"]["pending_review"] == 1

    matches = client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/matches", headers=s["h"]).json()
    m = by_ref(matches)
    assert m["DEP2610001"]["review_status"] == "auto" and m["DEP2610001"]["bank_total"] == "350000.00"
    sug = m["TRF0001"]
    assert sug["match_type"] == "suggested" and sug["review_status"] == "pending" and sug["date_difference_days"] == 2
    assert sug["book"][0]["reference"] == "PV-1203"       # falls back to Document No.

    ex = exc_map(client, s["h"], rec_id)
    assert {k: v["classification"] for k, v in ex.items()} == {
        "LF1510": "bank_charge", "RTGS90012": "direct_credit",
        "CHQ004530": "unpresented_payment", "DEP2610003": "deposit_in_transit"}
    assert ex["RTGS90012"]["amount"] == "60000.00" and ex["CHQ004530"]["amount"] == "-27500.00"

    detail = client.get(f"{BASE}/reconciliations/{rec_id}/matches/{m['EFT77120']['id']}", headers=s["h"]).json()
    assert detail["evidence"][0]["kind"] == "engine" and detail["rule"] == "R1_EXACT_REFERENCE_AMOUNT"
    rec = client.get(f"{BASE}/reconciliations/{rec_id}", headers=s["h"]).json()
    assert rec["status"] == "in_progress" and rec["current_run"]["id"] == run["id"]


def test_review_rerun_and_history(client, october):
    s, rec_id = october, october["rec"]["id"]
    m = by_ref(client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/matches", headers=s["h"]).json())

    # Reject needs a reason; rejecting returns both transactions to the exceptions.
    assert client.post(f"{BASE}/reconciliations/{rec_id}/matches/{m['TRF0001']['id']}/reject",
                       headers=s["h"], json={}).status_code == 422
    r = client.post(f"{BASE}/reconciliations/{rec_id}/matches/{m['TRF0001']['id']}/reject", headers=s["h"],
                    json={"reason": "Different payee"})
    assert r.status_code == 200 and r.json()["review_status"] == "rejected"
    assert r.json()["evidence"][-1]["data"]["reason"] == "Different payee"
    ex = exc_map(client, s["h"], rec_id)
    assert ex["TRF0001"]["classification"] == "unidentified" and "PV-1203" in ex

    # Confirm cannot apply to a rejected match.
    assert client.post(f"{BASE}/reconciliations/{rec_id}/matches/{m['TRF0001']['id']}/confirm", headers=s["h"],
                       json={}).status_code == 409

    # Manual match of the two, then re-run: the manual match is carried, rejected pair stays excluded.
    unmatched = client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/unmatched", headers=s["h"]).json()
    trf = next(t for t in unmatched["bank"] if t["reference"] == "TRF0001")
    pv = next(t for t in unmatched["book"] if t["reference"] == "PV-1203")
    assert trf["classification"] == "unidentified"
    mm = client.post(f"{BASE}/reconciliations/{rec_id}/matches", headers=s["h"], json={
        "bank_transaction_ids": [trf["id"]], "cashbook_transaction_ids": [pv["id"]],
        "reason": "Confirmed with remittance advice"})
    assert mm.status_code == 201, mm.text
    assert mm.json()["match_type"] == "manual" and mm.json()["review_status"] == "confirmed"
    assert "TRF0001" not in exc_map(client, s["h"], rec_id)
    cleared = exc_map(client, s["h"], rec_id, status="cleared")
    assert cleared["TRF0001"]["status"] == "cleared"

    run2 = client.post(f"{BASE}/reconciliations/{rec_id}/runs", headers=s["h"]).json()
    assert run2["run_number"] == 2 and run2["is_current"] and run2["stats"]["carried_matches"] == 1
    assert run2["stats"]["excluded_pairs"] == 1
    m2 = by_ref(client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/matches", headers=s["h"]).json())
    assert m2["TRF0001"]["match_type"] == "manual" and m2["TRF0001"]["carried_from_match_id"] == mm.json()["id"]

    # Run 1 is history: still readable, unchanged, and cannot be modified.
    runs = client.get(f"{BASE}/reconciliations/{rec_id}/runs", headers=s["h"]).json()
    assert [(x["run_number"], x["is_current"]) for x in runs] == [(2, True), (1, False)]
    old = by_ref(client.get(f"{BASE}/reconciliations/{rec_id}/runs/{s['run']['id']}/matches", headers=s["h"]).json())
    assert old["TRF0001"]["review_status"] in ("rejected", "confirmed")
    r = client.post(f"{BASE}/reconciliations/{rec_id}/matches/{old['EFT77120']['id']}/reverse",
                    headers=login_supervisor(client, s), json={"reason": "test"})
    assert r.status_code == 409 and "earlier run" in r.json()["detail"]


def login_supervisor(client, s):
    from tests.conftest import PASSWORD

    u = s["users"]["finance_supervisor"]
    tok = client.post("/api/v1/auth/login", json={"email": u.email, "password": PASSWORD}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}", "X-Organisation-ID": str(s["org"].id)}


def test_reverse_requires_permission_and_reason(client, october, login):
    s, rec_id = october, october["rec"]["id"]
    m = by_ref(client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/matches", headers=s["h"]).json())
    url = f"{BASE}/reconciliations/{rec_id}/matches/{m['EFT77120']['id']}/reverse"
    assert client.post(url, headers=s["h"], json={"reason": "wrong"}).status_code == 403   # accountant
    sup = login(s["users"]["finance_supervisor"], s["org"])
    assert client.post(url, headers=sup, json={"reason": ""}).status_code == 422
    r = client.post(url, headers=sup, json={"reason": "Salary batch posted to the wrong period"})
    assert r.status_code == 200 and r.json()["review_status"] == "reversed"
    ex = exc_map(client, s["h"], rec_id)
    assert ex["EFT77120"]["side"] in ("bank", "book")
    # Officer cannot review matches; auditor cannot change anything.
    officer = login(s["users"]["finance_officer"], s["org"])
    assert client.post(f"{BASE}/reconciliations/{rec_id}/matches/{m['TRF0001']['id']}/confirm", headers=officer,
                       json={}).status_code == 403
    auditor = login(s["users"]["internal_auditor"], s["org"])
    assert client.post(f"{BASE}/reconciliations/{rec_id}/runs", headers=auditor).status_code == 403
    assert client.get(f"{BASE}/reconciliations/{rec_id}", headers=auditor).status_code == 200


def test_manual_match_guards(client, october):
    s, rec_id = october, october["rec"]["id"]
    un = client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/unmatched", headers=s["h"]).json()
    fee = next(t for t in un["bank"] if t["reference"] == "LF1510")
    chq = next(t for t in un["book"] if t["reference"] == "CHQ004530")
    r = client.post(f"{BASE}/reconciliations/{rec_id}/matches", headers=s["h"], json={
        "bank_transaction_ids": [fee["id"]], "cashbook_transaction_ids": [chq["id"]], "reason": "force it"})
    assert r.status_code == 422 and "differ by" in r.json()["detail"]
    m = by_ref(client.get(f"{BASE}/reconciliations/{rec_id}/runs/current/matches", headers=s["h"]).json())
    used_bank = m["DEP2610001"]["bank"][0]["id"]
    dep = next(t for t in un["book"] if t["reference"] == "DEP2610003")
    r = client.post(f"{BASE}/reconciliations/{rec_id}/matches", headers=s["h"], json={
        "bank_transaction_ids": [used_bank], "cashbook_transaction_ids": [dep["id"]], "reason": "double use"})
    assert r.status_code in (409, 422)


def test_exception_actions_and_survival_across_runs(client, october, login):
    s, rec_id = october, october["rec"]["id"]
    officer = login(s["users"]["finance_officer"], s["org"])
    ex = exc_map(client, s["h"], rec_id)
    rtgs = ex["RTGS90012"]["id"]
    url = f"{BASE}/exceptions/{rtgs}"
    assert client.post(f"{url}/reclassify", headers=officer,
                       json={"classification": "nonsense", "reason": "x y z"}).status_code == 422
    r = client.post(f"{url}/reclassify", headers=officer,
                    json={"classification": "bank_error", "reason": "Not our dividend; bank credited wrong account"})
    assert r.status_code == 200 and r.json()["classification"] == "bank_error" and r.json()["manually_classified"]
    assert r.json()["system_classification"] == "direct_credit"
    r = client.post(f"{url}/notes", headers=officer, json={"body": "Called NCBA, ticket 4471"})
    assert r.status_code == 201 and r.json()[0]["body"] == "Called NCBA, ticket 4471"
    fee = ex["LF1510"]["id"]
    assert client.post(f"{BASE}/exceptions/{fee}/resolve", headers=officer, json={"reason": "Posted JV-0420"}).json()[
        "status"] == "resolved"
    assert client.post(f"{BASE}/exceptions/{fee}/resolve", headers=officer, json={"reason": "again"}).status_code == 409

    auditor = login(s["users"]["internal_auditor"], s["org"])
    assert client.post(f"{url}/notes", headers=auditor, json={"body": "hi"}).status_code == 403
    assert client.get(url, headers=auditor).json()["notes"][0]["author"]

    client.post(f"{BASE}/reconciliations/{rec_id}/runs", headers=s["h"])
    ex2 = exc_map(client, s["h"], rec_id, status="open,resolved")
    assert ex2["RTGS90012"]["classification"] == "bank_error" and ex2["RTGS90012"]["id"] != rtgs
    assert ex2["LF1510"]["status"] == "resolved"
    assert client.get(f"{BASE}/exceptions/{ex2['RTGS90012']['id']}", headers=s["h"]).json()["notes"][0]["body"]
    # The old run's exception is history now.
    assert client.post(f"{url}/reopen", headers=officer, json={"reason": "x y z"}).status_code == 409
    r = client.post(f"{BASE}/exceptions/{ex2['LF1510']['id']}/reopen", headers=officer, json={"reason": "JV reversed"})
    assert r.json()["status"] == "open"
    # Filters and search
    assert set(exc_map(client, s["h"], rec_id, classification="bank_charge")) == {"LF1510"}
    assert set(exc_map(client, s["h"], rec_id, search="nyeri")) == {"DEP2610003"}
    assert set(exc_map(client, s["h"], rec_id, side="book")) == {"CHQ004530", "DEP2610003"}


def test_prior_period_items_carry_forward(client, october):
    s, acct = october, october["acct"]["id"]
    oct_closing = statement(OCT_BANK, opening="100000.00", first_day="01/10/2026")[1]
    nov_bank = [("03/11/2026", "DEP2610003", "Cash deposit Nyeri", "49750.00"),     # October deposit in transit
                ("06/11/2026", "004530", "Cheque 004530 presented", "-27500.00"),  # October unpresented cheque
                ("10/11/2026", "DEP2611001", "Cash deposit", "10000.00")]
    data, closing = statement(nov_bank, opening=oct_closing, first_day="01/11/2026")
    accept(client, s["h"], acct, data, kind="bank_statement", period=NOV, closing_balance=closing)
    cb, _ = cashbook([("10/11/2026", "RCPT-1001", "DEP2611001", "Cash banked", "10000.00")])
    accept(client, s["h"], acct, cb, kind="cashbook", period=NOV)
    rec = client.post(f"{BASE}/reconciliations", headers=s["h"], json={"bank_account_id": acct, **NOV}).json()
    assert rec["previous_reconciliation_id"] == s["rec"]["id"]
    assert rec["inputs"]["prior_period_items"] == 4          # 2 bank + 2 cashbook open October exceptions
    run = client.post(f"{BASE}/reconciliations/{rec['id']}/runs", headers=s["h"]).json()
    assert run["status"] == "completed", run
    m = by_ref(client.get(f"{BASE}/reconciliations/{rec['id']}/runs/current/matches", headers=s["h"]).json())
    assert m["004530"]["book"][0]["reference"] == "CHQ004530" and m["004530"]["review_status"] == "auto"
    assert m["DEP2610003"]["book"][0]["date"] == "2026-10-30"
    ex = exc_map(client, s["h"], rec["id"])
    assert {k: v["classification"] for k, v in ex.items()} == {"LF1510": "prior_period", "RTGS90012": "prior_period"}
    assert ex["LF1510"]["prior_period"] and ex["LF1510"]["carried_from_exception_id"]
    assert "Bank charges" in ex["LF1510"]["reason"] or "bank charge" in ex["LF1510"]["reason"].lower()
    # October (history) is unchanged by November's run.
    oct_ex = exc_map(client, s["h"], s["rec"]["id"])
    assert oct_ex["CHQ004530"]["status"] == "open"


def test_guards_overlap_empty_period_and_isolation(client, october, make_org, login):
    s = october
    r = client.post(f"{BASE}/reconciliations", headers=s["h"], json={
        "bank_account_id": s["acct"]["id"], "period_start": "2026-10-15", "period_end": "2026-11-15"})
    assert r.status_code == 409
    dec = client.post(f"{BASE}/reconciliations", headers=s["h"], json={
        "bank_account_id": s["acct"]["id"], "period_start": "2026-12-01", "period_end": "2026-12-31"}).json()
    run = client.post(f"{BASE}/reconciliations/{dec['id']}/runs", headers=s["h"]).json()
    assert run["status"] == "failed" and "No accepted bank statement" in run["error"]
    assert client.get(f"{BASE}/reconciliations/{dec['id']}", headers=s["h"]).json()["current_run"] is None

    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["accountant"], org_b)
    assert client.get(f"{BASE}/reconciliations/{s['rec']['id']}", headers=hb).status_code == 404
    assert client.get(f"{BASE}/reconciliations", headers=hb).json() == []
    assert client.get(f"{BASE}/exceptions", headers=hb).json() == []
    any_exc = next(iter(exc_map(client, s["h"], s["rec"]["id"]).values()))
    assert client.get(f"{BASE}/exceptions/{any_exc['id']}", headers=hb).status_code == 404
    assert client.post(f"{BASE}/exceptions/{any_exc['id']}/resolve", headers=login(users_b["finance_officer"], org_b),
                       json={"reason": "not mine"}).status_code == 404
    assert client.post(f"{BASE}/reconciliations/{s['rec']['id']}/runs", headers=hb).status_code == 404


def test_finished_operation_runs_are_immutable(db, october):
    with pytest.raises(DBAPIError, match="finished and cannot be changed"):
        db.execute(text("UPDATE operation_runs SET summary = '{}'::jsonb WHERE status = 'completed'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="cannot be deleted"):
        db.execute(text("DELETE FROM operation_runs"))
    db.rollback()


def test_worker_mode_claims_queued_runs(client, setup, monkeypatch):
    from app.core.config import get_settings
    from app.platform.jobs import worker_loop

    s = setup
    data, closing = statement(OCT_BANK[:2], opening="100000.00", first_day="01/10/2026")
    accept(client, s["h"], s["acct"]["id"], data, kind="bank_statement", period=OCT, closing_balance=closing)
    rec = client.post(f"{BASE}/reconciliations", headers=s["h"], json={"bank_account_id": s["acct"]["id"], **OCT}).json()
    monkeypatch.setattr(get_settings(), "job_mode", "worker")
    run = client.post(f"{BASE}/reconciliations/{rec['id']}/runs", headers=s["h"]).json()
    assert run["status"] == "queued"
    assert client.post(f"{BASE}/reconciliations/{rec['id']}/runs", headers=s["h"]).status_code == 409
    assert worker_loop(once=True) == 1
    done = client.get(f"{BASE}/reconciliations/{rec['id']}/runs/current", headers=s["h"]).json()
    assert done["status"] == "completed" and done["stats"]["unmatched_bank"] == 2
