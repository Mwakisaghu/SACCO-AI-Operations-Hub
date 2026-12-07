"""Phase 8: S3-compatible storage, SMTP email and the retention purge.

S3 runs against moto's in-memory S3; SMTP against a real local SMTP server (aiosmtpd), including
STARTTLS with a private certificate authority and login. No external service is contacted.
"""

import io
import json
import socket
import ssl
import uuid
from datetime import UTC, datetime, timedelta

import boto3
import pytest
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import text

from app.core.config import Settings
from app.platform import retention
from app.platform.services import notifications
from app.platform.services.notifications import SmtpNotifier, password_reset_message
from app.platform.storage import LocalStorage, S3Storage, get_storage, set_storage
from tests.test_reconciliation_api import BASE, OCT, cashbook, exc_map, upload

BUCKET = "sacco-test-bucket"


# --- configuration ------------------------------------------------------------------------------------------
def test_configuration_guards():
    for kw, msg in (({"storage_backend": "s3"}, "S3_BUCKET"),
                    ({"storage_backend": "s3", "s3_bucket": "b", "s3_server_side_encryption": "aws:kms"},
                     "S3_KMS_KEY_ID"),
                    ({"s3_access_key_id": "AKIA"}, "both S3_ACCESS_KEY_ID"),
                    ({"email_backend": "smtp"}, "SMTP_HOST and SMTP_FROM"),
                    ({"environment": "production", "secret_key": "x" * 40, "cookie_secure": True,
                      "email_backend": "smtp", "smtp_host": "m", "smtp_from": "a@b.c", "smtp_security": "none",
                      "smtp_username": "u"}, "unencrypted")):
        with pytest.raises(ValidationError, match=msg):
            Settings(_env_file=None, **kw)
    s = Settings(_env_file=None, storage_backend="s3", s3_bucket="b", email_backend="smtp", smtp_host="m",
                 smtp_from="no-reply@x.org")
    assert s.s3_server_side_encryption == "AES256" and s.smtp_security == "starttls" and s.smtp_port == 587


# --- S3 ---------------------------------------------------------------------------------------------------
@pytest.fixture
def s3():
    from moto import mock_aws

    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        st = S3Storage(Settings(_env_file=None, storage_backend="s3", s3_bucket=BUCKET, s3_region="us-east-1",
                                s3_prefix="hub/test/", s3_access_key_id="testing", s3_secret_access_key="testing"))
        previous = get_storage()
        set_storage(st)
        try:
            yield st
        finally:
            set_storage(previous)


def test_s3_storage_round_trip(s3):
    org = uuid.uuid4()
    key = s3.save(org, "pdf", b"%PDF-1.7 hello")
    assert key.startswith(f"{org}/") and key.endswith(".pdf")
    assert s3.read(key) == b"%PDF-1.7 hello"
    head = s3.client.head_object(Bucket=BUCKET, Key=f"hub/test/{key}")
    assert head["ServerSideEncryption"] == "AES256"
    acl = s3.client.get_object_acl(Bucket=BUCKET, Key=f"hub/test/{key}")
    assert all("AllUsers" not in str(g.get("Grantee")) for g in acl["Grants"])          # never public
    s3.check()
    s3.delete(key)
    with pytest.raises(FileNotFoundError):
        s3.read(key)
    for bad in ("../etc/passwd", "/abs/key", "a/../../b", ""):
        with pytest.raises(ValueError):
            s3.read(bad)
    with pytest.raises(ValueError):
        s3.save(org, "../x", b"")
    s3.bucket = "missing-bucket"
    with pytest.raises(Exception):  # noqa: B017 - any client error
        s3.check()


def test_whole_workflow_on_s3(client, october, s3):
    """Imports (done by the fixture before the switch), documents and reports work on S3 too."""
    s = october
    ex = list(exc_map(client, s["h"], s["rec"]["id"]).values())
    r = client.post(f"{BASE}/reconciliations/{s['rec']['id']}/documents", headers=s["h"],
                    files={"file": ("evidence.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
                    data={"description": "Bank confirmation", "exception_id": ex[0]["id"]})
    assert r.status_code == 201, r.text
    d = client.get(f"{BASE}/reconciliations/{s['rec']['id']}/documents/{r.json()['id']}/download", headers=s["h"])
    assert d.status_code == 200 and d.content.startswith(b"%PDF")
    rep = client.post(f"{BASE}/reconciliations/{s['rec']['id']}/reports", headers=s["h"],
                      json={"kind": "reconciliation_workbook"}).json()
    wb = load_workbook(io.BytesIO(client.get(f"{BASE}/reports/{rep['id']}/download", headers=s["h"]).content))
    assert len(wb.sheetnames) == 13
    keys = [o["Key"] for o in s3.client.list_objects_v2(Bucket=BUCKET)["Contents"]]
    assert len(keys) == 2 and all(k.startswith("hub/test/") for k in keys)
    ready = client.get("/health/ready").json()
    assert ready["checks"]["storage"] == {"status": "ok", "backend": "s3"}


# --- SMTP ---------------------------------------------------------------------------------------------------
class Inbox:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(envelope)
        return "250 OK"


def _self_signed(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(datetime.now(UTC) - timedelta(days=1))
            .not_valid_after(datetime.now(UTC) + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cert_file, key_file = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                           serialization.NoEncryption()))
    return cert_file, key_file


@pytest.fixture
def smtp_server(tmp_path):
    started = []

    def start(tls=False, auth=False):
        inbox = Inbox()
        kw = {}
        cert = None
        if tls:
            cert, key = _self_signed(tmp_path)
            ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            ctx.load_cert_chain(cert, key)
            kw.update(tls_context=ctx, require_starttls=True)
        if auth:
            def authenticator(server, session, envelope, mechanism, auth_data):
                return AuthResult(success=auth_data.login == b"mailer" and auth_data.password == b"s3cret")
            kw.update(authenticator=authenticator, auth_required=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        c = Controller(inbox, hostname="127.0.0.1", port=port, **kw)
        c.start()
        started.append(c)
        return inbox, port, cert

    yield start
    for c in started:
        c.stop()


def _smtp_settings(port, **kw):
    return Settings(_env_file=None, email_backend="smtp", smtp_host=kw.pop("host", "127.0.0.1"), smtp_port=port,
                    smtp_from="no-reply@umoja.example.org", smtp_from_name="Umoja SACCO", **kw)


def test_reset_email_through_api_with_plain_relay(client, make_org, smtp_server):
    inbox, port, _ = smtp_server()
    _org, users = make_org("ORG-A", "Alpha SACCO")
    notifications._notifier = SmtpNotifier(_smtp_settings(port, smtp_security="none"))
    try:
        r = client.post("/api/v1/auth/password-reset/request", json={"email": users["member"].email})
        unknown = client.post("/api/v1/auth/password-reset/request", json={"email": "ghost@nowhere.example.org"})
    finally:
        notifications.reset_notifier()
    assert r.status_code == unknown.status_code and r.json() == unknown.json()          # no account enumeration
    assert len(inbox.messages) == 1
    env = inbox.messages[0]
    assert env.rcpt_tos == [users["member"].email] and env.mail_from == "no-reply@umoja.example.org"
    body = env.content.decode()
    assert "Subject: Reset your password for SACCO AI Operations Hub" in body
    assert "/reset-password#token=" in body and "within 30 minutes" in body and "text/html" in body


def test_starttls_with_private_ca_and_login(smtp_server):
    inbox, port, cert = smtp_server(tls=True, auth=True)
    good = _smtp_settings(port, host="localhost", smtp_security="starttls", smtp_ca_file=str(cert),
                          smtp_username="mailer", smtp_password="s3cret")
    SmtpNotifier(good).send_password_reset("faith@umoja.example.org", "https://hub.example.org/reset-password?token=t")
    assert len(inbox.messages) == 1 and inbox.messages[0].rcpt_tos == ["faith@umoja.example.org"]

    # Without the CA the certificate is not trusted: nothing sent, no exception raised to the caller.
    SmtpNotifier(_smtp_settings(port, host="localhost", smtp_security="starttls", smtp_username="mailer",
                                smtp_password="s3cret")).send_password_reset("x@y.org", "https://h/r?token=1")
    # Wrong password: refused by the server, logged, not raised.
    SmtpNotifier(_smtp_settings(port, host="localhost", smtp_security="starttls", smtp_ca_file=str(cert),
                                smtp_username="mailer", smtp_password="wrong")).send_password_reset("x@y.org", "u")
    assert len(inbox.messages) == 1


def test_unreachable_mail_server_does_not_break_the_reset_request(client, make_org):
    _org, users = make_org("ORG-A", "Alpha SACCO")
    notifications._notifier = SmtpNotifier(_smtp_settings(1, smtp_timeout_seconds=2))   # nothing listens on port 1
    try:
        r = client.post("/api/v1/auth/password-reset/request", json={"email": users["member"].email})
    finally:
        notifications.reset_notifier()
    assert r.status_code in (200, 202)


def test_reset_message_escapes_html():
    msg = password_reset_message(_smtp_settings(25, app_name='Hub <script>'), "a@b.org", 'https://h/r?token=a"b')
    html_part = msg.get_body(("html",)).get_content()
    assert "<script>" not in html_part and "&lt;script&gt;" in html_part and 'token=a&quot;b' in html_part


# --- retention ----------------------------------------------------------------------------------------------
def _set_retention(client, admin_headers, days):
    r = client.put("/api/v1/settings", headers=admin_headers,
                   json={"key": "retention.source_files_days", "value": days, "reason": "Retention test"})
    assert r.status_code == 200, r.text


def test_retention_purge(client, october, db, make_org, login):
    s = october
    # An import still waiting for mapping is never purged.
    data, _ = cashbook([("31/10/2026", "RCPT-9", "X", "Waiting", "1.00")])
    pending = upload(client, s["h"], s["acct"]["id"], data, kind="cashbook", name="pending.csv", period=OCT)
    assert pending.status_code == 201
    _org_b, _users_b = make_org("ORG-B", "Beta SACCO")
    _set_retention(client, s["admin"], 30)
    files = db.execute(text("SELECT id, storage_key, organisation_id FROM uploaded_files ORDER BY created_at")).all()
    assert len(files) == 3
    later = datetime.now(UTC) + timedelta(days=31)
    calc_before = client.get(f"{BASE}/reconciliations/{s['rec']['id']}/calculation", headers=s["h"]).json()
    txns_before = db.execute(text("SELECT count(*) FROM bank_transactions")).scalar()

    dry = retention.purge(db, now=later, dry_run=True)
    a = next(r for r in dry if r.code == "ORG-A")
    assert len(a.purged) == 2 and a.skipped_open == 1
    assert db.execute(text("SELECT count(*) FROM uploaded_files WHERE purged_at IS NOT NULL")).scalar() == 0
    assert all(isinstance(get_storage().read(f.storage_key), bytes) for f in files)

    assert retention.purge(db, now=datetime.now(UTC) + timedelta(days=29))[0].purged == []   # not old enough
    res = {r.code: r for r in retention.purge(db, now=later)}
    assert len(res["ORG-A"].purged) == 2 and res["ORG-A"].errors == [] and res["ORG-B"].purged == []
    purged = {r[0] for r in db.execute(text("SELECT id FROM uploaded_files WHERE purged_at IS NOT NULL"))}
    assert purged == set(res["ORG-A"].purged)
    for f in files:
        if f.id in purged:
            with pytest.raises(FileNotFoundError):
                get_storage().read(f.storage_key)
        else:
            assert get_storage().read(f.storage_key)

    # Everything built from the files is kept and still works.
    assert db.execute(text("SELECT count(*) FROM bank_transactions")).scalar() == txns_before
    assert client.get(f"{BASE}/reconciliations/{s['rec']['id']}/calculation", headers=s["h"]).json() == calc_before
    assert client.post(f"{BASE}/reconciliations/{s['rec']['id']}/runs", headers=s["h"]).status_code == 202
    batches = client.get(f"{BASE}/imports", headers=s["h"]).json()["items"]
    accepted = next(b for b in batches if b["status"] == "accepted")
    r = client.get(f"{BASE}/imports/{accepted['id']}/file", headers=s["h"])
    assert r.status_code == 410 and "retention" in r.json()["detail"]

    log = [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in db.execute(
        text("SELECT details FROM audit_logs WHERE action = 'retention.files_purged'"))]
    assert len(log) == 1 and log[0]["count"] == 2 and log[0]["retention_days"] == 30
    assert retention.purge(db, now=later)[0].purged == []                                   # idempotent


def test_health_reports_storage(client, tmp_path):
    previous = get_storage()
    set_storage(LocalStorage(str(tmp_path)))
    try:
        assert client.get("/health/ready").json()["checks"]["storage"] == {"status": "ok", "backend": "local"}
        (tmp_path).chmod(0o500)
        r = client.get("/health/ready")
        if r.status_code == 503:                       # root can write anywhere; only meaningful as non-root
            assert r.json()["checks"]["storage"]["status"] == "error"
    finally:
        (tmp_path).chmod(0o700)
        set_storage(previous)
