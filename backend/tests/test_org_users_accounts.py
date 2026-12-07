from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.agents.bank_reconciliation.models import BankAccount
from app.platform.models import AuditLog
from app.platform.services.notifications import get_notifier

ACCOUNT = {"bank_name": "KCB Bank", "bank_code": "KCB", "account_name": "Collections",
           "account_number": "1100000002", "currency": "KES", "opening_balance": "480500.50"}


def test_admin_updates_organisation_and_change_is_audited(client, make_org, login, db):
    org, users = make_org()
    h = login(users["administrator"], org)
    r = client.patch("/api/v1/organisation", headers=h, json={
        "name": "Alpha SACCO Ltd", "time_zone": "Africa/Kampala", "contact_email": "fin@alpha.example.org",
        "reporting_config": {"preparer_title": "Finance Officer", "reviewer_title": "Finance Manager"}})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Alpha SACCO Ltd" and r.json()["time_zone"] == "Africa/Kampala"
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "organisation.updated")).one()
    assert entry.details["before"]["name"] == "Alpha SACCO" and entry.actor_user_id == users["administrator"].id


@pytest.mark.parametrize("payload", [{"time_zone": "Mars/Olympus"}, {"base_currency": "kes"}])
def test_organisation_validation(client, make_org, login, payload):
    org, users = make_org()
    assert client.patch("/api/v1/organisation", headers=login(users["administrator"], org),
                        json=payload).status_code == 422


def test_platform_admin_creates_organisation(client, make_org, login, db):
    from app.platform.models import User

    _org, users = make_org()
    u = db.get(User, users["administrator"].id)
    u.is_platform_admin = True
    db.commit()
    h = login(u)
    r = client.post("/api/v1/organisations", headers=h, json={"name": "Bravo SACCO", "code": "bravo"})
    assert r.status_code == 201 and r.json()["code"] == "BRAVO"
    assert client.post("/api/v1/organisations", headers=h, json={"name": "Dup", "code": "BRAVO"}).status_code == 409
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert {m["organisation_code"] for m in me["memberships"]} == {"ORG-A", "BRAVO"}


def test_non_platform_admin_cannot_create_organisation(client, make_org, login):
    _org, users = make_org()
    r = client.post("/api/v1/organisations", headers=login(users["administrator"]),
                    json={"name": "Rogue", "code": "ROGUE"})
    assert r.status_code == 403


def test_admin_adds_user_with_invite_link(client, make_org, login):
    org, users = make_org()
    h = login(users["administrator"], org)
    notifier = get_notifier()
    before = len(notifier.sent)
    r = client.post("/api/v1/users", headers=h, json={"email": "new.officer@alpha.example.org", "full_name": "New Officer",
                                                      "role_code": "member"})
    assert r.status_code == 201, r.text
    assert r.json()["invite_sent"] is True and len(notifier.sent) == before + 1
    assert client.post("/api/v1/users", headers=h, json={"email": "NEW.officer@alpha.example.org", "full_name": "Dup",
                                                         "role_code": "member"}).status_code == 409
    assert client.post("/api/v1/users", headers=h, json={"email": "a@b.example.org", "full_name": "Bad Role",
                                                         "role_code": "god"}).status_code == 422


def test_admin_changes_role(client, make_org, login):
    org, users = make_org()
    h = login(users["administrator"], org)
    r = client.patch(f"/api/v1/users/{users['member'].id}", headers=h, json={"role_code": "administrator"})
    assert r.status_code == 200 and r.json()["role_code"] == "administrator"
    me = client.get("/api/v1/auth/me", headers=login(users["member"])).json()
    assert me["memberships"][0]["role_code"] == "administrator"
    assert "user.manage" in me["memberships"][0]["permissions"]


def test_cannot_remove_last_administrator(client, make_org, login):
    org, users = make_org()
    h = login(users["administrator"], org)
    r = client.patch(f"/api/v1/users/{users['administrator'].id}", headers=h, json={"role_code": "member"})
    assert r.status_code == 422
    assert "Administrator" in r.json()["detail"]


def test_bank_account_lifecycle(client, make_org, login, db):
    org, users = make_org()
    h = login(users["administrator"], org)
    cb = client.post("/api/v1/agents/bank-reconciliation/cashbook-accounts", headers=h,
                     json={"gl_account_no": "20200", "name": "KCB Bank GL", "currency": "KES",
                           "source_system": "Business Central"}).json()
    r = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=h, json={**ACCOUNT, "cashbook_account_id": cb["id"]})
    assert r.status_code == 201, r.text
    acct = r.json()
    assert acct["opening_balance"] == "480500.50"  # money is serialised as an exact string
    assert acct["cashbook_account"]["gl_account_no"] == "20200"
    stored = db.get(BankAccount, acct["id"])
    assert isinstance(stored.opening_balance, Decimal) and stored.opening_balance == Decimal("480500.50")

    assert client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=h, json=ACCOUNT).status_code == 409

    upd = client.patch(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct['id']}", headers=h, json={"status": "inactive",
                                                                               "branch": "Moi Avenue"})
    assert upd.status_code == 200 and upd.json()["status"] == "inactive"

    assert client.post(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct['id']}/delete", headers=h, json={"reason": ""}).status_code == 422
    assert client.post(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct['id']}/delete", headers=h,
                       json={"reason": "Account closed by bank"}).status_code == 204
    assert client.get(f"/api/v1/agents/bank-reconciliation/bank-accounts/{acct['id']}", headers=h).status_code == 404
    # Soft delete: the row and its history remain.
    db.expire_all()
    assert db.get(BankAccount, acct["id"]).deleted_at is not None
    actions = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_id == acct["id"]))]
    assert {"bank_account.created", "bank_account.updated", "bank_account.deleted"} <= set(actions)


@pytest.mark.parametrize("bad", [
    {"currency": "kes"}, {"currency": "KESH"}, {"opening_balance": "12.345"}, {"bank_code": "BARCLAYS"},
    {"account_number": "12;DROP"}, {"status": "frozen"},
])
def test_bank_account_validation(client, make_org, login, bad):
    org, users = make_org()
    r = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=login(users["administrator"], org), json={**ACCOUNT, **bad})
    assert r.status_code == 422, r.text


def test_opening_balance_defaults_to_zero(client, make_org, login):
    org, users = make_org()
    body = {k: v for k, v in ACCOUNT.items() if k != "opening_balance"}
    r = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=login(users["administrator"], org),
                    json=body)
    assert r.status_code == 201 and r.json()["opening_balance"] == "0.00"


def test_cashbook_currency_must_match_bank_account(client, make_org, login):
    org, users = make_org()
    h = login(users["administrator"], org)
    cb = client.post("/api/v1/agents/bank-reconciliation/cashbook-accounts", headers=h,
                     json={"gl_account_no": "20900", "name": "USD GL", "currency": "USD"}).json()
    r = client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=h, json={**ACCOUNT, "cashbook_account_id": cb["id"]})
    assert r.status_code == 422


def test_audit_log_is_append_only_at_database_level(client, make_org, login, db):
    org, users = make_org()
    client.post("/api/v1/agents/bank-reconciliation/bank-accounts", headers=login(users["administrator"], org), json=ACCOUNT)
    entry = db.scalars(select(AuditLog)).first()
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE audit_logs SET action='tampered' WHERE id=:i"), {"i": entry.id})
        db.commit()
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_logs WHERE id=:i"), {"i": entry.id})
        db.commit()
    db.rollback()


def test_settings_defaults_and_org_override(client, make_org, login):
    org, users = make_org()
    s = client.get("/api/v1/settings", headers=login(users["member"], org)).json()
    assert s["bank_reconciliation.matching.date_tolerance_days"]["value"] == 3 and not s["bank_reconciliation.matching.date_tolerance_days"]["overridden"]
    h = login(users["administrator"], org)
    r = client.put("/api/v1/settings", headers=h, json={"key": "bank_reconciliation.matching.date_tolerance_days", "value": 5,
                                                         "reason": "NCBA value dates lag"})
    tol = r.json()["bank_reconciliation.matching.date_tolerance_days"]
    assert r.status_code == 200 and tol["value"] == 5 and tol["overridden"] is True
    assert client.put("/api/v1/settings", headers=h, json={"key": "bank_reconciliation.matching.date_tolerance_days",
                                                            "value": 999}).status_code == 422
    assert client.put("/api/v1/settings", headers=h, json={"key": "bank_reconciliation.matching.amount_tolerance",
                                                            "value": "abc"}).status_code == 422
    assert client.put("/api/v1/settings", headers=h, json={"key": "unknown", "value": 1}).status_code == 422
    assert client.put("/api/v1/settings", headers=login(users["member"], org),
                      json={"key": "bank_reconciliation.matching.date_tolerance_days", "value": 9}).status_code == 403


def test_health_endpoints(client):
    assert client.get("/health/live").json()["status"] == "ok"
    r = client.get("/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["checks"]["database"]["migration"] == "0009"
    assert body["checks"]["ai"] == {"status": "disabled", "required": False}


def test_security_headers_present(client):
    r = client.get("/health/live")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in r.headers
