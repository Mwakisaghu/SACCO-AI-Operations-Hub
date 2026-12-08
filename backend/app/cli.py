"""Operational commands.

  python -m app.cli sync-reference-data
      Create/refresh roles, permissions and default settings (idempotent; run after every migration).

  python -m app.cli bootstrap --org-name "Mwalimu SACCO" --org-code MWALIMU --email admin@example.org --name "Jane Admin"
      Create the first platform administrator and organisation (all registered agents enabled). Password is read from
      BOOTSTRAP_PASSWORD or prompted for; it is never printed.

  python -m app.cli check-database
      Connect with DATABASE_URL (and MIGRATION_DATABASE_URL) and report SSL, version, migration.

  python -m app.cli run-worker [--once] [--no-scheduler]
      Execute queued operation runs (used when JOB_MODE=worker). Also ticks the scheduler once a minute.

  python -m app.cli run-scheduler [--once]
      Queue scheduled work that is due (scheduled financial analyses, analysis of newly imported data).
      With JOB_MODE=worker the runs wait for run-worker; otherwise this process executes them.

  python -m app.cli run-financial-analysis --organisation CODE [--email USER_EMAIL]
      Run the financial analyst's monitoring analysis for one organisation now (deterministic; adds AI
      commentary when AI is available and switched on).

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

from app.agents.bank_reconciliation.services.bank_accounts import BankAccountService
from app.core.config import get_settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, validate_password_strength
from app.db.session import SessionLocal
from app.platform.models import Organisation, Role, User, UserOrganisation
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

    n = worker_loop(once=args.once, scheduler=not args.no_scheduler)
    print(f"Processed {n} run(s).")


def cmd_scheduler(args) -> None:
    from app.platform.scheduler import scheduler_loop

    print(f"Scheduler {'(one tick)' if args.once else 'started (one tick a minute)'}", flush=True)
    n = scheduler_loop(interval_seconds=args.interval, once=args.once)
    print(f"Queued {n} run(s).")


def cmd_financial_analysis(args) -> None:
    from app.agents.financial_reporting.analyst.services.monitoring import run_for_organisation_code

    with SessionLocal() as db:
        try:
            out = run_for_organisation_code(db, args.organisation, args.email)
        except Exception as exc:  # noqa: BLE001 - report plainly
            sys.exit(f"FAILED: {getattr(exc, 'message', None) or exc}")
    print(out["message"])
    for line in out.get("lines", []):
        print("  " + line)


def cmd_check_storage(_args) -> None:
    """Write, read and delete a probe file in the configured storage."""
    import uuid as _uuid

    from app.core.config import get_settings
    from app.platform.storage import get_storage

    st = get_storage()
    s = get_settings()
    where = f"s3://{s.s3_bucket}/{s.s3_prefix}" if st.name == "s3" else s.storage_path
    print(f"Storage backend: {st.name} ({where})")
    try:
        st.check()
        key = st.save(_uuid.UUID(int=0), "txt", b"storage check")
        ok = st.read(key) == b"storage check"
        st.delete(key)
    except Exception as exc:  # noqa: BLE001 - report any storage failure
        print(f"  FAILED: {exc.__class__.__name__}: {str(exc).splitlines()[0][:300] if str(exc) else ''}")
        sys.exit(1)
    print("  write, read and delete: OK" if ok else "  FAILED: read back different content")
    sys.exit(0 if ok else 1)


def cmd_send_test_email(args) -> None:
    """Send a test email with the configured SMTP settings."""
    from email.message import EmailMessage

    from app.core.config import get_settings
    from app.platform.services.notifications import SmtpNotifier

    s = get_settings()
    if s.email_backend != "smtp":
        print(f"EMAIL_BACKEND is '{s.email_backend}', not 'smtp'. Nothing sent.")
        sys.exit(1)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = f"Test email from {s.app_name}", s.smtp_from, args.to
    msg.set_content("This is a test. Password reset emails will be sent the same way.")
    try:
        SmtpNotifier(s).send(msg)
    except Exception as exc:  # noqa: BLE001 - report any SMTP failure
        print(f"FAILED: {exc.__class__.__name__}: {exc}")
        sys.exit(1)
    print(f"Sent to {args.to} via {s.smtp_host}:{s.smtp_port} ({s.smtp_security}).")


def cmd_purge_retention(args) -> None:
    """Delete stored source files older than each organisation's retention period."""
    import time
    from datetime import UTC, datetime

    from app.platform.retention import purge

    while True:
        print(f"Retention purge {'(dry run) ' if args.dry_run else ''}at {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
              flush=True)
        with SessionLocal() as db:
            results = purge(db, dry_run=args.dry_run, organisation_code=args.organisation)
        for r in results:
            verb = "would delete" if args.dry_run else "deleted"
            print(f"{r.code}: retention {r.retention_days} days (files before {r.cutoff:%Y-%m-%d}): {verb} "
                  f"{len(r.purged)} file(s), {r.bytes_freed:,} bytes; {r.skipped_open} kept because an import is "
                  f"still open; {len(r.errors)} error(s)", flush=True)
        if not args.every_hours:
            break
        time.sleep(args.every_hours * 3600)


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
    w.add_argument("--no-scheduler", action="store_true", help="do not tick the scheduler")
    w.set_defaults(fn=cmd_worker)
    sc = sub.add_parser("run-scheduler")
    sc.add_argument("--once", action="store_true", help="one tick, then exit (for cron)")
    sc.add_argument("--interval", type=float, default=60.0, help="seconds between ticks")
    sc.set_defaults(fn=cmd_scheduler)
    fa = sub.add_parser("run-financial-analysis")
    fa.add_argument("--organisation", required=True, help="organisation code")
    fa.add_argument("--email", help="run as this member (default: the person who set up monitoring)")
    fa.set_defaults(fn=cmd_financial_analysis)
    sub.add_parser("check-storage").set_defaults(fn=cmd_check_storage)
    e = sub.add_parser("send-test-email")
    e.add_argument("--to", required=True)
    e.set_defaults(fn=cmd_send_test_email)
    r = sub.add_parser("purge-retention")
    r.add_argument("--dry-run", action="store_true", help="list what would be deleted; change nothing")
    r.add_argument("--organisation", help="only this organisation code")
    r.add_argument("--every-hours", type=float, default=0, help="keep running and repeat every N hours")
    r.set_defaults(fn=cmd_purge_retention)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
