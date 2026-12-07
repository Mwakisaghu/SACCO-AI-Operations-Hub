"""Operational commands.

  python -m app.cli sync-reference-data
      Create/refresh roles, permissions and default settings (idempotent; run after every migration).

  python -m app.cli bootstrap --org-name "Mwalimu SACCO" --org-code MWALIMU --email admin@example.org --name "Jane Admin"
      Create the first platform administrator and organisation (all registered agents enabled). Password is read from
      BOOTSTRAP_PASSWORD or prompted for; it is never printed.

  python -m app.cli check-database
      Connect with DATABASE_URL (and MIGRATION_DATABASE_URL) and report SSL, version, migration.

  python -m app.cli run-worker [--once]
      Execute queued operation runs (used when JOB_MODE=worker).

  python -m app.cli seed-sample
      Create a clearly labelled SAMPLE organisation with one synthetic user per role.
      Refuses to run when ENVIRONMENT=production.
"""

import argparse
import getpass
import os
import sys
from decimal import Decimal

from sqlalchemy import select

from app.core.config import get_settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, validate_password_strength
from app.db.session import SessionLocal
from app.platform.models import Organisation, Role, User, UserOrganisation
from app.agents.bank_reconciliation.services.bank_accounts import BankAccountService
from app.platform.services.context import Actor, OrgContext
from app.platform.services.organisation_service import OrganisationService
from app.platform.services.seed_service import sync_reference_data

SAMPLE_ORG_CODE = "SAMPLE-SACCO"
SAMPLE_PASSWORD = "Sample-Pass-2026"  # synthetic demo accounts only; never used in production
SAMPLE_USERS = [
    ("officer@umoja-sample.example.org", "Faith Officer (Sample)", RoleCode.MEMBER),
    ("accountant@umoja-sample.example.org", "Peter Accountant (Sample)", RoleCode.MEMBER),
    ("admin@umoja-sample.example.org", "Mary Admin (Sample)", RoleCode.ADMINISTRATOR),
]


def cmd_sync(_args) -> None:
    with SessionLocal() as db:
        sync_reference_data(db)
        db.commit()
    print("Reference data synchronised.")


def _password() -> str:
    pw = os.environ.get("BOOTSTRAP_PASSWORD") or getpass.getpass("Administrator password: ")
    problems = validate_password_strength(pw)
    if problems:
        sys.exit("Password " + "; ".join(problems))
    return pw


def cmd_bootstrap(args) -> None:
    with SessionLocal() as db:
        sync_reference_data(db)
        if db.scalars(select(User).where(User.email == args.email)).first():
            sys.exit(f"User {args.email} already exists")
        user = User(email=args.email, full_name=args.name, password_hash=hash_password(_password()),
                    is_platform_admin=True)
        db.add(user)
        db.flush()
        org = OrganisationService(db).create(Actor(user.id, user.email), name=args.org_name, code=args.org_code,
                                             base_currency=args.currency, time_zone=args.time_zone,
                                             admin_user_id=user.id)
        print(f"Created platform administrator {user.email} and organisation {org.code} ({org.id}).")


def cmd_seed_sample(_args) -> None:
    if get_settings().environment == "production":
        sys.exit("seed-sample is disabled in production")
    with SessionLocal() as db:
        sync_reference_data(db)
        db.commit()
        if db.scalars(select(Organisation).where(Organisation.code == SAMPLE_ORG_CODE)).first():
            print("Sample organisation already exists.")
            return
        roles = {r.code: r for r in db.scalars(select(Role))}
        users = []
        for email, name, role in SAMPLE_USERS:
            u = User(email=email, full_name=name, password_hash=hash_password(SAMPLE_PASSWORD),
                     is_platform_admin=(role == RoleCode.ADMINISTRATOR))
            db.add(u)
            users.append((u, role))
        db.flush()
        admin = users[-1][0]
        org = OrganisationService(db).create(
            Actor(admin.id, admin.email), name="Umoja Sample SACCO (SAMPLE DATA)", code=SAMPLE_ORG_CODE,
            is_sample_data=True, contact_email="finance@umoja-sample.example.org", admin_user_id=admin.id)
        for u, role in users[:-1]:
            db.add(UserOrganisation(user_id=u.id, organisation_id=org.id, role_id=roles[role.value].id))
        db.commit()
        ctx = OrgContext(Actor(admin.id, admin.email), org.id, RoleCode.ADMINISTRATOR.value)
        svc = BankAccountService(db, ctx)
        cb1 = svc.create_cashbook(gl_account_no="20100", name="NCBA Current Account (Sample)", currency="KES",
                                  source_system="Business Central")
        cb2 = svc.create_cashbook(gl_account_no="20200", name="KCB Collections Account (Sample)", currency="KES",
                                  source_system="Business Central")
        svc.create({"bank_name": "NCBA Bank", "bank_code": "NCBA", "branch": "Upper Hill (Sample)",
                    "account_name": "Umoja Sample SACCO - Operations", "account_number": "1000000001",
                    "currency": "KES", "cashbook_account_id": cb1.id, "opening_balance": Decimal("1250000.00"),
                    "description": "SAMPLE DATA - synthetic account for demonstration"})
        svc.create({"bank_name": "KCB Bank", "bank_code": "KCB", "branch": "Moi Avenue (Sample)",
                    "account_name": "Umoja Sample SACCO - Collections", "account_number": "1100000002",
                    "currency": "KES", "cashbook_account_id": cb2.id, "opening_balance": Decimal("480500.50"),
                    "description": "SAMPLE DATA - synthetic account for demonstration"})
    print(f"Sample organisation created. Users (password '{SAMPLE_PASSWORD}', sample data only):")
    for email, name, role in SAMPLE_USERS:
        print(f"  {role.value:20s} {email}")


def cmd_check_database(_args) -> None:
    """Connect with the configured settings and report what we reached. Never prints the password."""
    import time

    from sqlalchemy import create_engine, text

    from app.db.url import engine_kwargs, is_pooled, redacted

    s = get_settings()
    targets = [("DATABASE_URL", s.database_url)]
    if s.migration_database_url:
        targets.append(("MIGRATION_DATABASE_URL", s.migration_database_url))
    failed = False
    for label, url in targets:
        print(f"{label}: {redacted(url)}{'  (pooled)' if is_pooled(url) else ''}")
        try:
            t0 = time.monotonic()
            eng = create_engine(**engine_kwargs(url))
            with eng.connect() as c:
                version = c.execute(text("SHOW server_version")).scalar()
                ssl = c.execute(text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")).scalar()
                db_name = c.execute(text("SELECT current_database()")).scalar()
                try:
                    rev = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
                except Exception:  # noqa: BLE001 - table absent before the first migration
                    c.rollback()
                    rev = None
            eng.dispose()
            ms = int((time.monotonic() - t0) * 1000)
            print(f"  connected in {ms} ms | PostgreSQL {version} | database {db_name} | "
                  f"SSL {'on' if ssl else 'OFF'} | migration {rev or 'none (run: alembic upgrade head)'}")
            if not ssl and "localhost" not in url and "127.0.0.1" not in url and "host=/" not in url:
                print("  WARNING: the connection is not encrypted. Add ?sslmode=require to the URL.")
        except Exception as exc:  # noqa: BLE001 - report any connection problem plainly
            failed = True
            print(f"  FAILED: {exc.__class__.__name__}: {str(exc).splitlines()[0][:300]}")
    sys.exit(1 if failed else 0)


def cmd_worker(args) -> None:
    from app.platform.jobs import worker_loop

    n = worker_loop(once=args.once)
    print(f"Processed {n} run(s).")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync-reference-data").set_defaults(fn=cmd_sync)
    b = sub.add_parser("bootstrap")
    b.add_argument("--org-name", required=True)
    b.add_argument("--org-code", required=True)
    b.add_argument("--email", required=True)
    b.add_argument("--name", required=True)
    b.add_argument("--currency", default="KES")
    b.add_argument("--time-zone", default="Africa/Nairobi")
    b.set_defaults(fn=cmd_bootstrap)
    sub.add_parser("seed-sample").set_defaults(fn=cmd_seed_sample)
    sub.add_parser("check-database").set_defaults(fn=cmd_check_database)
    w = sub.add_parser("run-worker")
    w.add_argument("--once", action="store_true", help="process queued runs, then exit")
    w.set_defaults(fn=cmd_worker)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
