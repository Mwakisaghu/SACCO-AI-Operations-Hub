"""Phase 8 security review: checks for the findings fixed in this phase (docs/SECURITY_REVIEW.md)."""

from pathlib import Path

import pytest

from app.core import rate_limit
from app.core.config import get_settings
from app.platform.services.notifications import get_notifier

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 3)
    rate_limit.reset()
    yield
    rate_limit.reset()


def test_login_is_rate_limited_per_address(client, make_org, limit):
    _org, users = make_org("ORG-A", "Alpha SACCO")
    for _ in range(3):
        assert client.post("/api/v1/auth/login", json={"email": "x@y.org", "password": "wrong-password"}
                           ).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": users["member"].email, "password": "Correct-Horse-9"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    # other endpoint groups have their own budget
    assert client.post("/api/v1/auth/password-reset/request", json={"email": "x@y.org"}).status_code == 202


def test_reset_requests_and_token_guesses_are_rate_limited(client, limit):
    for _ in range(3):
        client.post("/api/v1/auth/password-reset/request", json={"email": "a@b.org"})
    assert client.post("/api/v1/auth/password-reset/request", json={"email": "a@b.org"}).status_code == 429
    for _ in range(3):
        client.post("/api/v1/auth/password-reset/confirm", json={"token": "guess", "new_password": "Brand-New-Pass-9"})
    r = client.post("/api/v1/auth/password-reset/confirm", json={"token": "guess", "new_password": "Brand-New-Pass-9"})
    assert r.status_code == 429


def test_reset_link_keeps_the_token_out_of_server_logs(client, make_org):
    _org, users = make_org("ORG-A", "Alpha SACCO")
    client.post("/api/v1/auth/password-reset/request", json={"email": users["member"].email})
    url = get_notifier().sent[-1][1]
    assert "/reset-password#token=" in url and "?token=" not in url


def test_api_security_headers(client):
    r = client.get("/health/live")
    h = r.headers
    assert h["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert "camera=()" in h["permissions-policy"] and h["x-frame-options"] == "DENY"
    assert "strict-transport-security" not in h                         # only in production


def test_nginx_headers_apply_to_every_location():
    conf = (REPO / "frontend" / "nginx.conf").read_text()
    snippet = (REPO / "frontend" / "security-headers.conf").read_text()
    assert "add_header Content-Security-Policy" not in conf               # only via the shared snippet
    assert conf.count("include /etc/nginx/snippets/security-headers.conf;") == 2
    for header in ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy",
                   "Strict-Transport-Security", "Content-Security-Policy"):
        assert header in snippet
    assert "$request_uri" not in conf and "noquery" in conf                # no query strings in access logs


def test_images_run_as_non_root_and_trust_configurable_proxies():
    backend = (REPO / "backend" / "Dockerfile").read_text()
    assert "USER appuser" in backend and 'ENV FORWARDED_ALLOW_IPS="*"' in backend
    assert '"--forwarded-allow-ips", "*"' not in backend
    assert "nginx-unprivileged" in (REPO / "frontend" / "Dockerfile").read_text()
    import yaml

    services = yaml.safe_load((REPO / "docker-compose.yml").read_text())["services"]
    assert set(services) == {"db", "backend", "maintenance", "scheduler", "frontend"}
    assert services["scheduler"]["command"] == ["python", "-m", "app.cli", "run-scheduler"]
    for name, svc in services.items():
        assert svc["security_opt"] == ["no-new-privileges:true"], name
        if name != "db":                                        # PostgreSQL needs its default capabilities
            assert svc["cap_drop"] == ["ALL"], name
    assert "ports" not in services["backend"]                  # the API is reached only through the web container
    assert "ports" not in services["scheduler"] and services["scheduler"]["command"][-1] == "run-scheduler"
