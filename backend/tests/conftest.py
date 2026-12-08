"""Test harness: a real PostgreSQL database migrated with Alembic (no SQLite shortcuts).

Set TEST_DATABASE_URL to point at a disposable database. The schema is dropped
and rebuilt from migrations once per test session, so migrations are exercised
on every run.
"""

import os

from dotenv import dotenv_values

from app.core.config import ENV_FILES
from app.db.url import assert_safe_test_database, normalise_database_url

# TEST_DATABASE_URL comes from the environment, else from .env (repository root, then backend/).
_env_files = {}
for _f in ENV_FILES:
    if _f.exists():
        _env_files.update({k: v for k, v in dotenv_values(_f).items() if v})
TEST_DB = normalise_database_url(
    os.environ.get("TEST_DATABASE_URL") or _env_files.get("TEST_DATABASE_URL")
    or "postgresql+psycopg://postgres@/sacco_recon_test?host=/tmp")
# Safety: the suite drops the whole schema of TEST_DB. Refuse a database that could hold real data:
# its name must contain "test", and it must differ from the working DATABASE_URL (environment or .env).
_working = [os.environ.get("DATABASE_URL", ""), os.environ.get("MIGRATION_DATABASE_URL", ""),
            _env_files.get("DATABASE_URL", ""), _env_files.get("MIGRATION_DATABASE_URL", "")]
assert_safe_test_database(TEST_DB, [w for w in _working if w])

os.environ["DATABASE_URL"] = TEST_DB
os.environ.pop("MIGRATION_DATABASE_URL", None)
os.environ["ENVIRONMENT"] = "test"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["AI_ENABLED"] = "false"
os.environ["JOB_MODE"] = "inline"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["STORAGE_PATH"] = "/tmp/sacco-test-storage"
os.environ["COOKIE_SECURE"] = "false"           # a production .env on the machine must not change tests
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "0"   # tests sign in often; test_security turns it on

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from alembic import command
from app.core.permissions import RoleCode
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.platform.models import Organisation, Role, User, UserOrganisation
from app.platform.services.agent_service import AgentService
from app.platform.services.seed_service import sync_reference_data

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
    cfg.set_main_option("sqlalchemy.url", TEST_DB.replace("%", "%%"))  # ConfigParser escaping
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
    """Create an organisation with an administrator and two members. Returns (org, {key: user})."""

    def _make(code: str = "ORG-A", name: str = "Alpha SACCO"):
        org = Organisation(name=name, code=code, base_currency="KES", time_zone="Africa/Nairobi",
                           reporting_config={})
        db.add(org)
        db.flush()
        AgentService(db).enable_all(org.id)
        roles = {r.code: r for r in db.scalars(select(Role))}
        users = {}
        for key, rc in (("administrator", RoleCode.ADMINISTRATOR), ("member", RoleCode.MEMBER),
                        ("member2", RoleCode.MEMBER)):
            u = User(email=f"{key}@{code.lower()}.example.org", full_name=f"{key} {code}",
                     password_hash=hash_password(PASSWORD))
            db.add(u)
            db.flush()
            db.add(UserOrganisation(user_id=u.id, organisation_id=org.id, role_id=roles[rc.value].id))
            users[key] = u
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
    return {"org": org, "users": users, "acct": acct, "h": login(users["member"], org), "admin": admin}


@pytest.fixture
def october(client, setup):
    """October sample reconciliation, matched (see tests/test_reconciliation_api.py)."""
    from tests.test_reconciliation_api import build_october

    return build_october(client, setup)


@pytest.fixture
def fr(client, make_org, login):
    """An organisation with the synthetic Financial Reporting data imported (tests/fr_fixtures.py)."""
    from tests.fr_helpers import build_fr

    return build_fr(client, make_org, login)
