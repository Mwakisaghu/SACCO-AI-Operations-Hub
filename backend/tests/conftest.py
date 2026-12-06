"""Test harness: a real PostgreSQL database migrated with Alembic (no SQLite shortcuts).

Set TEST_DATABASE_URL to point at a disposable database. The schema is dropped
and rebuilt from migrations once per test session, so migrations are exercised
on every run.
"""

import os

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@/sacco_recon_test?host=/tmp")
os.environ["DATABASE_URL"] = TEST_DB
os.environ["ENVIRONMENT"] = "test"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["AI_ENABLED"] = "false"
os.environ["JOB_MODE"] = "inline"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["STORAGE_PATH"] = "/tmp/sacco-test-storage"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402

from app.core.permissions import RoleCode  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.platform.models import Organisation, Role, User, UserOrganisation
from app.platform.services.agent_service import AgentService  # noqa: E402
from app.platform.services.seed_service import sync_reference_data  # noqa: E402

PASSWORD = "Correct-Horse-42"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = {"alembic_version", "roles", "permissions", "role_permissions"}


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    eng = create_engine(TEST_DB)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.upgrade(cfg, "head")
    with SessionLocal() as db:
        sync_reference_data(db)
        db.commit()
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    with SessionLocal() as db:
        tables = [r[0] for r in db.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'")) if r[0] not in KEEP]
        db.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE"))
        db.commit()
        sync_reference_data(db)  # restore global default settings
        db.commit()


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def make_org(db):
    """Create an organisation with one user per role. Returns (org, {role_code: user})."""

    def _make(code: str = "ORG-A", name: str = "Alpha SACCO"):
        org = Organisation(name=name, code=code, base_currency="KES", time_zone="Africa/Nairobi",
                           reporting_config={})
        db.add(org)
        db.flush()
        AgentService(db).enable_all(org.id)
        roles = {r.code: r for r in db.scalars(select(Role))}
        users = {}
        for rc in RoleCode:
            u = User(email=f"{rc.value}@{code.lower()}.example.org", full_name=f"{rc.value} {code}",
                     password_hash=hash_password(PASSWORD))
            db.add(u)
            db.flush()
            db.add(UserOrganisation(user_id=u.id, organisation_id=org.id, role_id=roles[rc.value].id))
            users[rc.value] = u
        db.commit()
        return org, users

    return _make


@pytest.fixture
def login(client):
    def _login(user: User, org: Organisation | None = None) -> dict:
        r = client.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        if org is not None:
            h["X-Organisation-ID"] = str(org.id)
        return h

    return _login


BR_BASE = "/api/v1/agents/bank-reconciliation"


@pytest.fixture
def setup(client, make_org, login):
    org, users = make_org()
    admin = login(users["administrator"], org)
    cb = client.post(f"{BR_BASE}/cashbook-accounts", headers=admin,
                     json={"gl_account_no": "20100", "name": "NCBA Ops GL", "currency": "KES"}).json()
    acct = client.post(f"{BR_BASE}/bank-accounts", headers=admin, json={
        "bank_name": "NCBA Bank", "bank_code": "NCBA", "account_name": "Ops", "account_number": "1000000001",
        "currency": "KES", "opening_balance": "100000.00", "cashbook_account_id": cb["id"]}).json()
    return {"org": org, "users": users, "acct": acct, "h": login(users["accountant"], org), "admin": admin}
