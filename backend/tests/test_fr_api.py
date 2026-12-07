"""Financial Reporting agent through the API, on PostgreSQL: imports, mappings, runs, exceptions, drill-down,
template, commentary, isolation and immutability. Expected figures are the hand-worked ones in fr_fixtures."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests import fr_fixtures as fx
from tests.fr_helpers import BASE, Q1, full_run, run, upload


def lines(r, st):
    return {ln["code"]: ln for ln in r["results"]["statements"][st]["lines"]}


def test_imports_build_datasets(client, fr):
    assert fr["chart"]["result"] == {"created": len(fx.CHART), "updated": 0}
    assert fr["q1"]["summary"]["has_opening"] and fr["q1"]["summary"]["has_movements"]
    # The heading and the End-Total row are excluded (kept as skipped rows), never summed.
    assert fr["q1"]["result"]["accounts"] == len(fx.POSTING)
    assert fr["q1"]["summary"]["skipped"] == 2
    assert fr["q4"]["summary"]["totals"]["closing_debit"] == fr["q4"]["summary"]["totals"]["closing_credit"]
    ds = client.get(f"{BASE}/datasets", headers=fr["h"]).json()
    kinds = sorted((d["kind"], d["period_end"]) for d in ds)
    assert kinds == [("actual", "2025-12-31"), ("actual", "2026-03-31"), ("budget", "2026-03-31")]
    assert fr["loans"]["result"]["loans"] == len(fx.LOANS) and fr["assets"]["result"]["assets"] == len(fx.ASSETS)
    assert fr["mapping"]["result"]["mappings"] == len(fx.MAPPING)


def test_full_run_matches_hand_calculation(client, fr):
    r = full_run(client, fr)
    assert r["run_number"] == 1 and r["template_version"] == "sacco-standard@1"
    sfp, sci = lines(r, "sfp"), lines(r, "sci")
    for code, v in fx.EXPECTED["sfp"].items():
        assert sfp[code]["current"] == v, code
    for code, v in fx.EXPECTED["sfp_comparative"].items():
        assert sfp[code]["comparative"] == v, code
    for code, v in fx.EXPECTED["sci"].items():
        assert sci[code]["current"] == v, code
    for code, v in fx.EXPECTED["sci_budget"].items():
        assert sci[code]["budget"] == v, code
    cf = r["results"]["cash_flow"]
    for k, v in fx.EXPECTED["cash_flow_with_register"].items():
        assert cf[k] == v, k
    assert cf["reconciled"]
    tb = r["results"]["trial_balance"]
    for k, v in fx.EXPECTED["tb_net"].items():  # Business Central style net change columns
        assert tb["totals"][k] == v, k
    assert {i["code"]: i["value"] for i in r["results"]["indicators"]} == fx.EXPECTED["indicators"]
    s = r["summary"]
    assert (s["total_assets"], s["total_liabilities"], s["total_equity"], s["net_surplus"]) == (
        "104204000.00", "91442300.00", "12761700.00", "161700.00")
    assert s["sfp_balanced"] and s["tb_balanced"] and s["cash_flow_reconciled"]
    # Only advisory exceptions remain: nothing high.
    assert r["exception_counts"]["high"] == 0 and r["status"] == "completed"


def test_gl_import_gives_the_same_statements(client, fr):
    h = fr["h"]
    # Two ways to get opening balances for G/L entries: earlier entries in the file, or an opening dataset.
    gl1 = upload(client, h, "gl_entries", "gl_history.csv", fx.gl_csv(include_history=True), **Q1,
                 includes_history="true")
    opening = upload(client, h, "trial_balance", "opening.csv", fx.opening_tb_csv(), period_start="2025-12-31",
                     period_end="2025-12-31", dataset_kind="actual")
    gl2 = upload(client, h, "gl_entries", "gl.csv", fx.gl_csv(), **Q1,
                 opening_dataset_id=opening["result"]["dataset_id"])
    tb_run = run(client, h, dataset_id=fr["q1"]["result"]["dataset_id"])
    for gl in (gl1, gl2):
        g = run(client, h, dataset_id=gl["result"]["dataset_id"])
        for st in ("sfp", "sci"):
            a, b = lines(tb_run, st), lines(g, st)
            for code in a:
                if a[code]["kind"] != "header":
                    assert a[code]["current"] == b[code]["current"], (st, code)
        assert g["results"]["cash_flow"]["net_change"] == "-7636000.00"
        assert g["results"]["trial_balance"]["totals"]["debit"] == fx.EXPECTED["tb_gross"]["debit"]
        seg = {x["value"]: x for x in g["results"]["segments"]["rows"]}
        assert seg["NKR"]["NET_SURPLUS"] == "523000.00"
    assert gl1["result"]["entries"] == len(fx.OPENING) + sum(len(e["lines"]) for e in fx.ENTRIES)
    # Filtered (segmented) run
    f = run(client, h, dataset_id=gl2["result"]["dataset_id"], filters={"dimension_1": "NRB"})
    assert lines(f, "sci")["NET_SURPLUS"]["current"] == "-361300.00"
    assert f["filters"] == {"dimension_1": "NRB"}


def test_drilldown_to_source_rows(client, fr):
    h = fr["h"]
    ds_id = fr["q1"]["result"]["dataset_id"]
    d = client.get(f"{BASE}/datasets/{ds_id}/accounts/1020", headers=h).json()
    assert d["mapping"] == {"line_code": "CASH", "status": "confirmed"}
    assert d["balances"][0]["closing"] == "3231000.00" and d["balances"][0]["raw"]["Balance at Date"] == "3,231,000.00"
    assert d["balances"][0]["source_row"] > 1
    gl = upload(client, h, "gl_entries", "gl.csv", fx.gl_csv(include_history=True), **Q1, includes_history="true")
    d2 = client.get(f"{BASE}/datasets/{gl['result']['dataset_id']}/accounts/1020", headers=h).json()
    assert d2["entries_total"] == 1 + sum(1 for e in fx.ENTRIES for ln in e["lines"] if ln[0] == "1020")
    assert any(e["document_no"] == "LD-001" and e["credit"] == "9000000.00" for e in d2["entries"])


def test_mapping_suggestions_review_and_effective_dates(client, make_org, login):
    org, users = make_org("ORG-M", "Mapping SACCO")
    h = login(users["member"], org)
    upload(client, h, "chart_of_accounts", "coa.csv", fx.chart_csv())
    tb = upload(client, h, "trial_balance", "tb.csv", fx.q1_tb_csv(), **Q1, dataset_kind="actual")
    s = client.post(f"{BASE}/mappings/suggest", headers=h).json()
    assert s["created"] == len(fx.POSTING)
    m = client.get(f"{BASE}/mappings", headers=h).json()
    by = {i["account_no"]: i for i in m["items"]}
    agree = sum(1 for no, code in fx.MAPPING.items() if by[no]["current"]["line_code"] == code)
    assert agree >= len(fx.MAPPING) - 3, agree   # the rules get almost every synthetic account right
    assert by["1020"]["current"]["status"] == "suggested" and by["1020"]["current"]["confidence"] == "high"
    assert m["stats"]["suggested"] == len(fx.POSTING)
    # A run flags unreviewed suggestions
    r = run(client, h, dataset_id=tb["result"]["dataset_id"])
    cats = {e["category"] for e in client.get(f"{BASE}/runs/{r['id']}/exceptions", headers=h).json()}
    assert "unreviewed_mapping" in cats
    # Confirm, then change one with effective dates (from 1 Feb 2026 it maps elsewhere)
    ids = [i["current"]["id"] for i in m["items"] if i["current"]]
    assert client.post(f"{BASE}/mappings/confirm", headers=h, json={"ids": ids}).json()["confirmed"] == len(ids)
    old = by["5330"]["current"]
    r1 = client.post(f"{BASE}/mappings", headers=h, json={"account_no": "5330", "line_code": old["line_code"],
                                                          "effective_to": "2026-01-31", "mapping_id": old["id"]})
    assert r1.status_code == 200, r1.text
    r2 = client.post(f"{BASE}/mappings", headers=h, json={"account_no": "5330", "line_code": "ADMINISTRATIVE",
                                                          "effective_from": "2026-02-01"})
    assert r2.status_code == 200, r2.text
    overlap = client.post(f"{BASE}/mappings", headers=h, json={"account_no": "5330", "line_code": "PERSONNEL",
                                                               "effective_from": "2026-01-15"})
    assert overlap.status_code == 422 and "overlapping" in overlap.json()["detail"]
    bad = client.post(f"{BASE}/mappings", headers=h, json={"account_no": "5330", "line_code": "TOTAL_ASSETS"})
    assert bad.status_code == 422
    at_jan = {i["account_no"]: i for i in client.get(f"{BASE}/mappings?as_at=2026-01-20", headers=h).json()["items"]}
    at_mar = {i["account_no"]: i for i in client.get(f"{BASE}/mappings?as_at=2026-03-31", headers=h).json()["items"]}
    assert at_jan["5330"]["current"]["line_code"] == old["line_code"]
    assert at_mar["5330"]["current"]["line_code"] == "ADMINISTRATIVE"
    csv_text = client.get(f"{BASE}/mappings/export.csv", headers=h).content.decode("utf-8-sig")
    assert csv_text.startswith("Account No.,Line Code,Effective From,Effective To") and "5330,ADMINISTRATIVE,2026-02-01" \
        in csv_text
    audit = client.get("/api/v1/audit-logs?action=financial_reporting.mapping_saved",
                       headers=login(users["administrator"], org)).json()
    assert len(audit) >= 2 and audit[0]["details"]["account_no"] == "5330"


def test_import_validation_blocks_bad_files(client, fr):
    h = fr["h"]
    dup = (b"No.,Name,Balance at Date\n1010,Cash,100.00\n1010,Cash,50.00\n3210,RE,-150.00\n")
    b = upload(client, h, "trial_balance", "dup.csv", dup, accept=False, period_start="2026-04-01",
               period_end="2026-04-30", dataset_kind="actual")
    assert b["blocking"] and any(c["check"] == "duplicate_accounts" and c["level"] == "error"
                                 for c in b["report"]["checks"])
    roll = (b"No.,Name,Opening Balance,Net Change,Balance at Date\n1010,Cash,100.00,50.00,120.00\n"
            b"3210,RE,-100.00,-50.00,-150.00\n")
    b = upload(client, h, "trial_balance", "roll.csv", roll, accept=False, period_start="2026-04-01",
               period_end="2026-04-30", dataset_kind="actual")
    assert any(c["check"] == "rollforward" and c["level"] == "error" for c in b["report"]["checks"])
    unbalanced = b"No.,Name,Balance at Date\n1010,Cash,100.00\n3210,RE,-90.00\n"
    b = upload(client, h, "trial_balance", "unbal.csv", unbalanced, accept=False, period_start="2026-04-01",
               period_end="2026-04-30", dataset_kind="actual")
    assert not b["blocking"]  # accepted with a warning; the run reports the difference
    assert any(c["check"] == "balanced_closing" and c["level"] == "warning" for c in b["report"]["checks"])
    late = upload(client, h, "gl_entries", "late.csv", (b"Posting Date,G/L Account No.,Debit Amount,Credit Amount\n"
                                                       b"2026-04-02,1010,10,\n2026-04-02,3210,,10\n"),
                  accept=False, **Q1)
    assert late["blocking"] and any(c["check"] == "period" for c in late["report"]["checks"] if c["level"] == "error")
    again = client.post(f"{BASE}/imports", headers=h, data={"kind": "chart_of_accounts"},
                        files={"file": ("coa.csv", fx.chart_csv())}).json()
    if again["status"] == "needs_mapping":
        again = client.post(f"{BASE}/imports/{again['id']}/mapping", headers=h,
                            json={"config": again["suggested_mapping"]}).json()
    assert any(c["check"] == "duplicate_file" and c["level"] == "error" for c in again["report"]["checks"])
    future = client.post(f"{BASE}/imports", headers=h, data={"kind": "trial_balance", "period_start": "2099-01-01",
                                                             "period_end": "2099-01-31"},
                         files={"file": ("f.csv", unbalanced)})
    assert future.status_code == 422 and "future" in future.json()["detail"]
    budget_needs_amounts = upload(client, h, "trial_balance", "b.csv", b"No.,Name,Balance at Date\n1010,x,1\n",
                                  accept=False, period_start="2026-04-01", period_end="2026-04-30",
                                  dataset_kind="budget")
    assert budget_needs_amounts["blocking"]


def test_run_validation_and_reproducibility(client, fr):
    h = fr["h"]
    q1, q4 = fr["q1"]["result"]["dataset_id"], fr["q4"]["result"]["dataset_id"]
    bad = client.post(f"{BASE}/runs", headers=h, json={"dataset_id": q4, "comparative_dataset_id": q1})
    assert bad.status_code == 422 and "end before" in bad.json()["detail"]
    bud = client.post(f"{BASE}/runs", headers=h, json={"dataset_id": fr["budget"]["result"]["dataset_id"]})
    assert bud.status_code == 422
    nodim = client.post(f"{BASE}/runs", headers=h, json={"dataset_id": q1, "filters": {"branch": "NRB"}})
    assert nodim.status_code == 422
    a = full_run(client, fr)
    b = full_run(client, fr)
    assert b["run_number"] == a["run_number"] + 1
    assert a["input_fingerprint"] == b["input_fingerprint"] and b["same_inputs_as"] == [a["run_number"]]
    assert a["results"] == b["results"]
    listed = client.get(f"{BASE}/runs", headers=h).json()
    assert [x["run_number"] for x in listed] == [2, 1]


def test_runs_are_immutable(client, fr, db):
    r = full_run(client, fr)
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE fr_runs SET name = 'x' WHERE id = :id"), {"id": r["id"]})
        db.commit()
    db.rollback()
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("DELETE FROM fr_runs WHERE id = :id"), {"id": r["id"]})
        db.commit()
    db.rollback()


def test_exceptions_carry_required_fields_and_reviews(client, fr):
    h = fr["h"]
    client.delete(f"{BASE}/mappings/" + next(i["current"]["id"] for i in client.get(f"{BASE}/mappings", headers=h)
                                              .json()["items"] if i["account_no"] == "1040"), headers=h)
    r = full_run(client, fr)
    assert r["status"] == "completed_with_exceptions" and r["exception_counts"]["high"] >= 2
    excs = client.get(f"{BASE}/runs/{r['id']}/exceptions?severity=high", headers=h).json()
    un = next(e for e in excs if e["category"] == "unmapped_account")
    assert un["account_no"] == "1040" and un["amount"] == "608000.00" and un["steps"] and un["source_refs"]
    assert un["category_label"] == "Unmapped account"
    sfp = next(e for e in excs if e["category"] == "sfp_out_of_balance")
    assert sfp["amount"] == "-608000.00"
    rv = client.post(f"{BASE}/runs/{r['id']}/exceptions/{un['id']}/review", headers=h,
                     json={"status": "reviewed", "note": "M-Pesa float account to be mapped to cash"})
    assert rv.status_code == 200 and rv.json()["review_status"] == "reviewed" and rv.json()["reviewed_by"]
    open_only = client.get(f"{BASE}/runs/{r['id']}/exceptions?review_status=open&search=1040", headers=h).json()
    assert all(e["id"] != un["id"] for e in open_only)


def test_template_versions(client, fr):
    h = fr["h"]
    t = client.get(f"{BASE}/template", headers=h).json()
    assert t["is_default"] and t["version"] == "sacco-standard@1"
    cfg = t["config"]
    next(ln for ln in cfg["statements"]["sfp"]["lines"] if ln["code"] == "CASH")["label"] = "Cash and bank balances"
    saved = client.put(f"{BASE}/template", headers=h, json={"config": cfg, "note": "Rename cash"})
    assert saved.status_code == 200 and saved.json()["version"] == "custom@1"
    broken = client.put(f"{BASE}/template", headers=h, json={"config": {**cfg, "statements": {"sfp": {"lines": []},
                                                                                              "sci": {"lines": []}}}})
    assert broken.status_code == 422 and broken.json()["details"]["problems"]
    r = full_run(client, fr)
    assert r["template_version"] == "custom@1" and lines(r, "sfp")["CASH"]["label"] == "Cash and bank balances"
    reset = client.post(f"{BASE}/template/reset", headers=h).json()
    assert reset["version"] == "custom@2" and reset["config"]["validation_status"] == "default"
    assert len(client.get(f"{BASE}/template/versions", headers=h).json()) == 2


def test_commentary_is_editable_and_labelled(client, fr):
    h = fr["h"]
    r = full_run(client, fr)
    c = client.put(f"{BASE}/runs/{r['id']}/commentary/summary", headers=h,
                   json={"body": "Net surplus of KES 161,700 for the quarter."}).json()
    s = next(x for x in c if x["section"] == "summary")
    assert s["origin"] == "user" and s["origin_label"] == "Written by a person"
    bad = client.put(f"{BASE}/runs/{r['id']}/commentary/nope", headers=h, json={"body": "x"})
    assert bad.status_code == 422


def test_overview_and_presets(client, fr):
    h = fr["h"]
    full_run(client, fr)
    o = client.get(f"{BASE}/overview", headers=h).json()
    assert o["run_count"] == 1 and o["latest_run"]["summary"]["total_assets"] == "104204000.00"
    assert o["trend"][0]["net_surplus"] == "161700.00" and o["chart_accounts"] == len(fx.CHART)
    p = client.get(f"{BASE}/periods/presets?as_of=2026-04-15", headers=h).json()
    by = {x["code"]: x for x in p["presets"]}
    assert (by["last_month"]["start"], by["last_month"]["end"]) == ("2026-03-01", "2026-03-31")
    assert (by["last_quarter"]["start"], by["last_quarter"]["end"]) == ("2026-01-01", "2026-03-31")
    assert (by["last_year"]["start"], by["last_year"]["end"]) == ("2025-01-01", "2025-12-31")
    assert (by["year_to_date"]["start"], by["year_to_date"]["end"]) == ("2026-01-01", "2026-03-31")


def test_period_presets_with_july_year():
    from datetime import date

    from app.agents.financial_reporting.services.datasets import period_presets
    by = {x["code"]: x for x in period_presets(date(2026, 3, 10), 7)["presets"]}
    assert (by["last_quarter"]["start"], by["last_quarter"]["end"]) == ("2025-10-01", "2025-12-31")
    assert (by["last_half"]["start"], by["last_half"]["end"]) == ("2025-07-01", "2025-12-31")
    assert (by["last_year"]["start"], by["last_year"]["end"]) == ("2024-07-01", "2025-06-30")


def test_organisation_isolation(client, fr, make_org, login):
    other, users = make_org("ORG-B", "Beta SACCO")
    hb = login(users["member"], other)
    r = full_run(client, fr)
    ds = fr["q1"]["result"]["dataset_id"]
    for path in (f"/runs/{r['id']}", f"/runs/{r['id']}/exceptions", f"/datasets/{ds}", f"/datasets/{ds}/accounts/1020",
                 f"/imports/{fr['q1']['id']}", f"/runs/{r['id']}/commentary"):
        assert client.get(f"{BASE}{path}", headers=hb).status_code == 404, path
    assert client.post(f"{BASE}/runs", headers=hb, json={"dataset_id": ds}).status_code == 404
    assert client.get(f"{BASE}/runs", headers=hb).json() == []
    assert client.get(f"{BASE}/datasets", headers=hb).json() == []
    assert client.get(f"{BASE}/mappings", headers=hb).json()["items"] == []
    gl = client.post(f"{BASE}/imports", headers=hb, data={"kind": "gl_entries", **Q1, "opening_dataset_id": ds},
                     files={"file": ("gl.csv", fx.gl_csv())})
    assert gl.status_code == 422 and "not found" in gl.json()["detail"]


def test_agent_can_be_disabled(client, fr):
    agents = {a["code"]: a for a in client.get("/api/v1/agents", headers=fr["admin"]).json()}
    assert agents["financial_reporting"]["available"]
    r = client.patch("/api/v1/agents/financial_reporting", headers=fr["admin"], json={"enabled": False})
    assert r.status_code == 200, r.text
    assert client.get(f"{BASE}/runs", headers=fr["h"]).status_code in (403, 404)


def test_excel_trial_balance_and_templates(client, fr):
    h = fr["h"]
    x = upload(client, h, "trial_balance", "tb_q1.xlsx", fx.q1_tb_xlsx(), period_start="2026-01-01",
               period_end="2026-03-31", dataset_kind="actual", label="Q1 from Excel")
    assert x["result"]["accounts"] == len(fx.POSTING)
    r = run(client, h, dataset_id=x["result"]["dataset_id"])
    assert lines(r, "sfp")["TOTAL_ASSETS"]["current"] == fx.EXPECTED["sfp"]["TOTAL_ASSETS"]
    assert lines(r, "sci")["NET_SURPLUS"]["current"] == fx.EXPECTED["sci"]["NET_SURPLUS"]
    types = {t["kind"]: t for t in client.get(f"{BASE}/import-types", headers=h).json()}
    assert set(types) == {"chart_of_accounts", "trial_balance", "gl_entries", "fixed_assets", "loan_portfolio",
                          "account_mapping"}
    for kind in types:
        for fmt in ("xlsx", "csv"):
            t = client.get(f"{BASE}/templates/{kind}.{fmt}", headers=h)
            assert t.status_code == 200 and len(t.content) > 20
    csv_t = client.get(f"{BASE}/templates/trial_balance.csv", headers=h).content.decode("utf-8-sig")
    assert csv_t.startswith("No.,Name,Opening Balance")
