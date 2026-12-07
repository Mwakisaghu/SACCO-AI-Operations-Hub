"""Database URL handling: Neon today, any PostgreSQL later, same code (D-059 to D-062).

- Accepts URLs exactly as providers show them (``postgres://`` / ``postgresql://``) and selects
  the psycopg 3 driver. Query parameters such as ``sslmode=require`` and
  ``channel_binding=require`` pass straight to libpq.
- Neon pooled hosts (``…-pooler.…``) run PgBouncer in transaction mode. psycopg's automatic
  server-side prepared statements are disabled for them.
- Connections are pre-pinged and recycled, which survives Neon's scale-to-zero and idle
  disconnects.
"""

from __future__ import annotations

from sqlalchemy.engine import URL, make_url

DRIVER = "postgresql+psycopg"


def normalise_database_url(url: str) -> str:
    """Return the URL with the psycopg driver, leaving everything else (credentials, params) intact."""
    url = (url or "").strip().strip('"').strip("'")
    if not url:
        raise ValueError("DATABASE_URL is empty")
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return DRIVER + "://" + url[len(prefix):]
    raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql://user:password@host/dbname)")


def parsed(url: str) -> URL:
    return make_url(normalise_database_url(url))


def is_pooled(url: str) -> bool:
    """Neon (and similar) pooled endpoints, or an explicit ?pgbouncer=true."""
    u = parsed(url)
    return "-pooler" in (u.host or "") or str(u.query.get("pgbouncer", "")).lower() == "true"


def engine_kwargs(url: str) -> dict:
    u = parsed(url)
    connect_args: dict = {}
    if "connect_timeout" not in u.query:
        connect_args["connect_timeout"] = 15  # Neon may take a few seconds to wake a suspended compute
    if is_pooled(url):
        connect_args["prepare_threshold"] = None  # no server-side prepared statements through PgBouncer
    # 'pgbouncer' is our own hint, not a libpq parameter
    clean = u.difference_update_query(["pgbouncer"]) if "pgbouncer" in u.query else u
    return {"url": clean, "pool_pre_ping": True, "pool_recycle": 300, "connect_args": connect_args,
            "future": True}


def redacted(url: str) -> str:
    """Safe for logs and console output: never prints the password."""
    try:
        return parsed(url).render_as_string(hide_password=True)
    except ValueError:
        return "(invalid URL)"


def database_name(url: str) -> str:
    return parsed(url).database or ""


def same_database(a: str, b: str) -> bool:
    ua, ub = parsed(a), parsed(b)
    return (ua.host or "", ua.port or 5432, ua.database or "") == (ub.host or "", ub.port or 5432, ub.database or "")


def assert_safe_test_database(test_url: str, working_urls: list[str]) -> None:
    """The test suite drops and rebuilds the schema. Refuse anything that could be real data."""
    name = database_name(test_url)
    if "test" not in name.lower():
        raise RuntimeError(
            f"Refusing to run tests against database '{name}': the test suite deletes everything in it. "
            "Use a separate database whose name contains 'test' (for example sacco_recon_test) and set "
            "TEST_DATABASE_URL to it.")
    for w in working_urls:
        if w and same_database(test_url, w):
            raise RuntimeError(
                "TEST_DATABASE_URL points at the same database as DATABASE_URL. The test suite would delete "
                "your working data. Create a separate test database.")
