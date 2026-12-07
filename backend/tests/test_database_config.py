"""Database URL handling for Neon and self-hosted PostgreSQL (no database needed)."""

import pytest

from app.db.url import (
    assert_safe_test_database,
    engine_kwargs,
    is_pooled,
    normalise_database_url,
    redacted,
    same_database,
)

NEON_POOLED = ("postgresql://alex:AbC123xyz@ep-cool-darkness-123456-pooler.eu-central-1.aws.neon.tech/sacco_recon"
               "?sslmode=require&channel_binding=require")
NEON_DIRECT = NEON_POOLED.replace("-pooler", "")


@pytest.mark.parametrize("given", [
    "postgres://u:p@h/db", "postgresql://u:p@h/db", "postgresql+psycopg2://u:p@h/db", "postgresql+psycopg://u:p@h/db",
    '  "postgresql://u:p@h/db"  ',
])
def test_any_postgres_url_form_uses_psycopg(given):
    assert normalise_database_url(given) == "postgresql+psycopg://u:p@h/db"


def test_neon_url_keeps_ssl_parameters():
    url = normalise_database_url(NEON_POOLED)
    assert url.startswith("postgresql+psycopg://alex:AbC123xyz@ep-cool-darkness")
    assert "sslmode=require" in url and "channel_binding=require" in url


@pytest.mark.parametrize("bad", ["", "mysql://u:p@h/db", "sqlite:///x.db"])
def test_non_postgres_urls_are_refused(bad):
    with pytest.raises(ValueError):
        normalise_database_url(bad)


def test_pooled_neon_disables_prepared_statements_direct_does_not():
    assert is_pooled(NEON_POOLED) and not is_pooled(NEON_DIRECT)
    pooled = engine_kwargs(NEON_POOLED)
    assert pooled["connect_args"] == {"connect_timeout": 15, "prepare_threshold": None}
    assert pooled["pool_pre_ping"] is True and pooled["pool_recycle"] == 300
    assert "prepare_threshold" not in engine_kwargs(NEON_DIRECT)["connect_args"]
    # explicit hint for other PgBouncer setups; the hint itself is not passed to libpq
    kw = engine_kwargs("postgresql://u:p@db.internal/app?pgbouncer=true&connect_timeout=5")
    assert kw["connect_args"] == {"prepare_threshold": None} and "pgbouncer" not in str(kw["url"])


def test_passwords_never_rendered():
    assert "AbC123xyz" not in redacted(NEON_POOLED) and "***" in redacted(NEON_POOLED)


def test_settings_normalise_and_prefer_migration_url(monkeypatch):
    from app.core.config import Settings

    s = Settings(database_url=NEON_POOLED, migration_database_url=NEON_DIRECT)
    assert s.database_url.startswith("postgresql+psycopg://") and "-pooler" in s.database_url
    assert "-pooler" not in s.alembic_database_url
    assert Settings(database_url=NEON_POOLED).alembic_database_url == s.database_url


def test_ai_model_accepts_old_variable_name(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
    assert Settings().ai_model == "claude-haiku-5-5"
    monkeypatch.setenv("AI_MODEL", "claude-opus-5-5")
    assert Settings().ai_model == "claude-opus-5-5"


def test_test_database_guard():
    assert_safe_test_database("postgresql://u:p@h/sacco_recon_test", ["postgresql://u:p@h/sacco_recon"])
    with pytest.raises(RuntimeError, match="contains 'test'"):
        assert_safe_test_database("postgresql://u:p@h/sacco_recon", [])
    with pytest.raises(RuntimeError, match="same database"):
        assert_safe_test_database("postgresql://u:p@h/x_test", ["postgres://other:pw@h:5432/x_test"])
    assert same_database("postgresql://a@h/db", "postgresql+psycopg://b:c@h:5432/db")
    assert not same_database("postgresql://a@h/db", "postgresql://a@h2/db")
