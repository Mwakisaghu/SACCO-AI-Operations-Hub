from datetime import UTC, datetime

from sqlalchemy import select

from app.platform.models import AuditLog, User
from app.platform.services.notifications import get_notifier
from tests.conftest import PASSWORD


def test_login_success_returns_token_memberships_and_refresh_cookie(client, make_org):
    org, users = make_org()
    r = client.post("/api/v1/auth/login", json={"email": users["accountant"].email, "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"]
    assert body["user"]["memberships"][0]["organisation_id"] == str(org.id)
    assert body["user"]["memberships"][0]["role_code"] == "accountant"
    assert "bank_reconciliation.match.review" in body["user"]["memberships"][0]["permissions"]
    assert "sbr_refresh" in r.cookies
    assert "password_hash" not in r.text


def test_login_email_is_case_insensitive(client, make_org):
    _, users = make_org()
    r = client.post("/api/v1/auth/login", json={"email": users["accountant"].email.upper(), "password": PASSWORD})
    assert r.status_code == 200


def test_login_wrong_password_and_unknown_user_give_same_message(client, make_org):
    _, users = make_org()
    a = client.post("/api/v1/auth/login", json={"email": users["accountant"].email, "password": "nope"})
    b = client.post("/api/v1/auth/login", json={"email": "ghost@nowhere.example.org", "password": "nope"})
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"]


def test_account_locks_after_repeated_failures(client, make_org, db):
    _, users = make_org()
    email = users["accountant"].email
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"})
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 401 and "locked" in r.json()["detail"].lower()
    assert db.scalars(select(AuditLog).where(AuditLog.action == "auth.account_locked")).first()


def test_inactive_user_cannot_log_in(client, make_org, db):
    _, users = make_org()
    u = db.get(User, users["accountant"].id)
    u.is_active = False
    db.commit()
    r = client.post("/api/v1/auth/login", json={"email": u.email, "password": PASSWORD})
    assert r.status_code == 401


def test_protected_endpoint_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_logout_revokes_session_immediately(client, make_org, login):
    _, users = make_org()
    h = login(users["accountant"])
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 204
    # Access token is still cryptographically valid but its session is revoked.
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_refresh_rotates_and_old_refresh_token_is_rejected(client, make_org):
    _, users = make_org()
    r = client.post("/api/v1/auth/login", json={"email": users["accountant"].email, "password": PASSWORD})
    old = r.cookies["sbr_refresh"]
    r2 = client.post("/api/v1/auth/refresh")
    assert r2.status_code == 200 and r2.json()["access_token"]
    client.cookies.clear()
    client.cookies.set("sbr_refresh", old, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_password_reset_flow(client, make_org):
    _, users = make_org()
    notifier = get_notifier()
    notifier.sent.clear()
    r = client.post("/api/v1/auth/password-reset/request", json={"email": users["accountant"].email})
    assert r.status_code == 202
    email, url = notifier.sent[-1]
    token = url.split("token=")[1]
    weak = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "short"})
    assert weak.status_code == 422
    ok = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "Brand-New-Pass-9"})
    assert ok.status_code == 204
    # Token is single-use.
    again = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "Another-Pass-77"})
    assert again.status_code == 422
    assert client.post("/api/v1/auth/login", json={"email": email, "password": "Brand-New-Pass-9"}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401


def test_password_reset_request_does_not_reveal_unknown_accounts(client):
    notifier = get_notifier()
    before = len(notifier.sent)
    r = client.post("/api/v1/auth/password-reset/request", json={"email": "ghost@nowhere.example.org"})
    assert r.status_code == 202
    assert len(notifier.sent) == before


def test_expired_reset_token_rejected(client, make_org, db):
    from app.platform.models import PasswordResetToken

    _, users = make_org()
    notifier = get_notifier()
    client.post("/api/v1/auth/password-reset/request", json={"email": users["accountant"].email})
    token = notifier.sent[-1][1].split("token=")[1]
    rec = db.scalars(select(PasswordResetToken)).first()
    rec.expires_at = datetime(2020, 1, 1, tzinfo=UTC)
    db.commit()
    r = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "Brand-New-Pass-9"})
    assert r.status_code == 422


def test_change_password_revokes_other_sessions(client, make_org, login):
    _, users = make_org()
    h1 = login(users["accountant"])
    h2 = login(users["accountant"])
    r = client.post("/api/v1/auth/password/change", headers=h1,
                    json={"current_password": PASSWORD, "new_password": "Changed-Pass-123"})
    assert r.status_code == 204
    assert client.get("/api/v1/auth/me", headers=h2).status_code == 401


def test_password_is_stored_hashed(db, make_org):
    _, users = make_org()
    u = db.get(User, users["accountant"].id)
    assert PASSWORD not in u.password_hash and u.password_hash.startswith("$2")
