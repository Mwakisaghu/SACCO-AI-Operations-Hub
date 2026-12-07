"""Helpers for the Financial Reporting API tests (shared by several test modules)."""

from __future__ import annotations

from tests import fr_fixtures as fx

BASE = "/api/v1/agents/financial-reporting"
Q1 = {"period_start": "2026-01-01", "period_end": "2026-03-31"}
Q4 = {"period_start": "2025-10-01", "period_end": "2025-12-31"}


def upload(client, h, kind, name, data, *, accept=True, expect_status=None, **form):
    r = client.post(f"{BASE}/imports", headers=h, data={"kind": kind, **form}, files={"file": (name, data)})
    assert r.status_code == 201, r.text
    b = r.json()
    if b["status"] == "needs_mapping":
        r = client.post(f"{BASE}/imports/{b['id']}/mapping", headers=h, json={"config": b["suggested_mapping"]})
        assert r.status_code == 200, r.text
        b = r.json()
    if expect_status:
        assert b["status"] == expect_status
    if not accept:
        return b
    assert b["status"] == "validated" and not b["blocking"], b["report"]
    r = client.post(f"{BASE}/imports/{b['id']}/accept", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def build_fr(client, make_org, login):
    org, users = make_org()
    h = login(users["member"], org)
    out = {"org": org, "users": users, "h": h, "admin": login(users["administrator"], org)}
    out["chart"] = upload(client, h, "chart_of_accounts", "coa.csv", fx.chart_csv())
    out["q4"] = upload(client, h, "trial_balance", "tb_q4.csv", fx.q4_tb_csv(), **Q4, dataset_kind="actual")
    out["q1"] = upload(client, h, "trial_balance", "tb_q1.csv", fx.q1_tb_csv(), **Q1, dataset_kind="actual")
    out["budget"] = upload(client, h, "trial_balance", "budget.csv", fx.budget_csv(), **Q1, dataset_kind="budget")
    out["assets"] = upload(client, h, "fixed_assets", "fa.csv", fx.assets_csv(), **Q1)
    out["loans"] = upload(client, h, "loan_portfolio", "loans.csv", fx.loans_csv(), as_at="2026-03-31")
    out["mapping"] = upload(client, h, "account_mapping", "map.csv", fx.mapping_csv())
    return out


def run(client, h, **body):
    r = client.post(f"{BASE}/runs", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def full_run(client, fr, **extra):
    return run(client, fr["h"], dataset_id=fr["q1"]["result"]["dataset_id"],
               comparative_dataset_id=fr["q4"]["result"]["dataset_id"],
               budget_dataset_id=fr["budget"]["result"]["dataset_id"],
               asset_register_id=fr["assets"]["result"]["register_id"],
               loan_portfolio_id=fr["loans"]["result"]["portfolio_id"], **extra)
