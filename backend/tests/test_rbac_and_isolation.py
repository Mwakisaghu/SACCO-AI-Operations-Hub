import pytest

from app.agents.bank_reconciliation.permissions import P
from app.core.permissions import Perm, RoleCode, full_catalogue

BASE = "/api/v1/agents/bank-reconciliation"
ACCOUNT = {"bank_name": "NCBA Bank", "bank_code": "NCBA", "account_name": "Ops", "account_number": "1000000001",
           "currency": "KES", "opening_balance": "1000.00"}


def test_two_roles_members_hold_every_operational_permission():
    # D-057: no role restricts operational work; administrators add organisation management only. The Financial
    # Analyst's Anthropic connection (an organisation credential that incurs cost) is administration (D-115).
    descriptions, grants = full_catalogue()
    assert set(grants) == {RoleCode.MEMBER, RoleCode.ADMINISTRATOR}
    admin_only = {Perm.ORG_MANAGE, Perm.USER_MANAGE, Perm.AGENT_MANAGE, Perm.SETTINGS_MANAGE, "financial_analyst.configure",
                  "financial_analyst.instructions.manage"}
    assert grants[RoleCode.MEMBER] == set(descriptions) - admin_only
    assert grants[RoleCode.ADMINISTRATOR] == set(descriptions)


def test_no_approval_permissions_exist():
    descriptions, _ = full_catalogue()
    assert not [p for p in descriptions if p.endswith((".approve", ".submit"))]


def test_agent_permissions_are_namespaced():
    descriptions, _ = full_catalogue()
    agent_perms = [p for p in descriptions if p.startswith("bank_reconciliation.")]
    assert len(agent_perms) == 12 and P.MATCH_REVERSE in agent_perms and P.COMPLETE in agent_perms


@pytest.mark.parametrize("role", ["administrator", "member"])
def test_any_user_can_create_bank_accounts(client, make_org, login, role):
    org, users = make_org()
    r = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", json=ACCOUNT, headers=login(users[role], org))
    assert r.status_code == 201, r.text


def test_members_cannot_manage_users_or_org(client, make_org, login):
    org, users = make_org()
    h = login(users["member"], org)
    assert client.post("/api/v1/users", headers=h, json={"email": "x@y.example.org", "full_name": "X Y",
                                                         "role_code": "member"}).status_code == 403
    assert client.patch("/api/v1/organisation", headers=h, json={"name": "Hacked"}).status_code == 403
    assert client.put("/api/v1/settings", headers=h, json={
        "key": "bank_reconciliation.matching.date_tolerance_days", "value": 5}).status_code == 403


def test_audit_trail_visible_to_everyone(client, make_org, login):
    org, users = make_org()
    for role in ("member", "administrator"):
        assert client.get("/api/v1/audit-logs", headers=login(users[role], org)).status_code == 200, role


def test_missing_org_header_is_rejected(client, make_org, login):
    _org, users = make_org()
    r = client.get("/api/v1/agents/bank-reconciliation/bank-accounts", headers=login(users["member"]))
    assert r.status_code == 403


def test_user_cannot_select_organisation_they_do_not_belong_to(client, make_org, login):
    _org_a, users_a = make_org("ORG-A", "Alpha")
    org_b, _ = make_org("ORG-B", "Bravo")
    h = login(users_a["administrator"], org_b)
    assert client.get("/api/v1/agents/bank-reconciliation/bank-accounts", headers=h).status_code == 404
    assert client.get("/api/v1/organisation", headers=h).status_code == 404


def test_organisation_data_isolation_for_bank_accounts(client, make_org, login):
    org_a, users_a = make_org("ORG-A", "Alpha")
    org_b, users_b = make_org("ORG-B", "Bravo")
    ha, hb = login(users_a["administrator"], org_a), login(users_b["administrator"], org_b)
    acct_a = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", json=ACCOUNT, headers=ha).json()
    # Same bank + number in another tenant is allowed (uniqueness is per organisation).
    assert client.post("/api/v1/agents/bank-reconciliation/bank-accounts", json=ACCOUNT, headers=hb).status_code == 201

    assert [a["id"] for a in client.get("/api/v1/agents/bank-reconciliation/bank-accounts", headers=ha).json()] == [acct_a["id"]]
    assert acct_a["id"] not in [a["id"] for a in client.get("/api/v1/agents/bank-reconciliation/bank-accounts", headers=hb).json()]
    # Direct access, update and delete across tenants all look like "not found".
    assert client.get(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct_a['id']}", headers=hb).status_code == 404
    assert client.patch(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct_a['id']}", headers=hb,
                        json={"account_name": "Stolen"}).status_code == 404
    assert client.post(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct_a['id']}/delete", headers=hb,
                       json={"reason": "malicious"}).status_code == 404
    assert client.get(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct_a['id']}", headers=ha).json()["account_name"] == "Ops"


def test_cannot_link_another_tenants_cashbook_account(client, make_org, login):
    org_a, users_a = make_org("ORG-A", "Alpha")
    org_b, users_b = make_org("ORG-B", "Bravo")
    ha, hb = login(users_a["administrator"], org_a), login(users_b["administrator"], org_b)
    cb_a = client.post("/api/v1/agents/bank-reconciliation/cashbook-accounts", headers=ha,
                       json={"gl_account_no": "20100", "name": "Bank GL", "currency": "KES"}).json()
    r = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=hb, json={**ACCOUNT, "cashbook_account_id": cb_a["id"]})
    assert r.status_code == 404


def test_audit_logs_are_isolated_per_organisation(client, make_org, login):
    org_a, users_a = make_org("ORG-A", "Alpha")
    org_b, users_b = make_org("ORG-B", "Bravo")
    client.post("/api/v1/agents/bank-reconciliation/bank-accounts", json=ACCOUNT, headers=login(users_a["administrator"], org_a))
    logs_b = client.get("/api/v1/audit-logs", headers=login(users_b["member"], org_b)).json()
    assert all(e["action"] != "bank_account.created" for e in logs_b)


def test_user_management_is_isolated(client, make_org, login):
    _org_a, users_a = make_org("ORG-A", "Alpha")
    org_b, users_b = make_org("ORG-B", "Bravo")
    hb = login(users_b["administrator"], org_b)
    r = client.patch(f"/api/v1/users/{users_a['member'].id}", headers=hb, json={"is_active": False})
    assert r.status_code == 404
    emails = {u["email"] for u in client.get("/api/v1/users", headers=hb).json()}
    assert users_a["member"].email not in emails


def test_deactivated_membership_loses_access(client, make_org, login):
    org, users = make_org()
    h_admin = login(users["administrator"], org)
    h_acc = login(users["member"], org)
    assert client.get("/api/v1/agents/bank-reconciliation/bank-accounts", headers=h_acc).status_code == 200
    client.patch(f"/api/v1/users/{users['member'].id}", headers=h_admin, json={"is_active": False})
    assert client.get("/api/v1/agents/bank-reconciliation/bank-accounts", headers=h_acc).status_code == 404
