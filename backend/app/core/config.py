"""Environment-based configuration.

Every setting is read from environment variables (or a local .env file in
development). Secrets have no usable defaults in production: the app refuses to
start with the development secret key when ENVIRONMENT=production.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-insecure-secret-change-me-0123456789"
BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
# .env files, later ones win: the repository root (shared with Docker Compose), then backend/.env.
ENV_FILES = (REPO_ROOT / ".env", BACKEND_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILES, env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SACCO AI Operations Hub"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = False

    # Any PostgreSQL URL, e.g. the Neon connection string as shown in the Neon console
    # (postgresql://user:password@ep-xxx-pooler.region.aws.neon.tech/dbname?sslmode=require).
    database_url: str = "postgresql+psycopg://postgres@localhost:5432/sacco_recon"
    # Optional direct (non-pooled) URL used only by Alembic migrations. Neon recommends running
    # migrations on the direct host; falls back to DATABASE_URL.
    migration_database_url: str | None = None

    # Auth
    secret_key: str = DEV_SECRET
    bcrypt_rounds: int = Field(default=12, ge=4, le=16)  # tests use 4 for speed
    access_token_minutes: int = 15
    session_days: int = 7
    password_reset_minutes: int = 30
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    password_min_length: int = 10
    refresh_cookie_name: str = "sbr_refresh"
    cookie_secure: bool = False  # must be True behind HTTPS in production

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # File storage (used from Phase 2)
    storage_backend: Literal["local"] = "local"  # S3-compatible backend planned
    storage_path: str = "./storage"
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    max_import_rows: int = Field(default=200_000, ge=100)
    max_pdf_pages: int = Field(default=200, ge=1, le=2000)

    # Background jobs (operation runs). background: run in the API process after the response;
    # worker: leave queued for `python -m app.cli run-worker`; inline: run during the request.
    job_mode: Literal["background", "worker", "inline"] = "background"
    job_stale_minutes: int = Field(default=30, ge=1)

    # OCR for scanned PDF statements. Default: local Tesseract (no data leaves the server).
    ocr_provider: Literal["tesseract", "disabled"] = "tesseract"
    ocr_language: str = "eng"
    ocr_dpi: int = Field(default=300, ge=150, le=600)
    ocr_page_timeout_seconds: int = Field(default=120, ge=10, le=600)

    # AI assistance (Anthropic Claude). Optional: every core feature works without it. Organisation
    # administrators can also switch it off per organisation (setting platform.ai.enabled).
    ai_enabled: bool = False
    anthropic_api_key: str | None = None
    ai_model: str = Field(default="claude-sonnet-5-5", validation_alias=AliasChoices("AI_MODEL", "ANTHROPIC_MODEL"))
    ai_timeout_seconds: int = Field(default=60, ge=5, le=300)
    ai_max_output_tokens: int = Field(default=2000, ge=256, le=8000)

    # Email delivery for password resets: "console" logs that a reset was issued
    # (never the token itself outside development); "smtp" is configured later.
    email_backend: Literal["console", "smtp", "disabled"] = "console"
    frontend_url: str = "http://localhost:5173"

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def _normalise_db_url(cls, v: str | None) -> str | None:
        from app.db.url import normalise_database_url

        return normalise_database_url(v) if v else None

    @property
    def alembic_database_url(self) -> str:
        return self.migration_database_url or self.database_url

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key == DEV_SECRET or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be set to a strong value (>=32 chars) in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        if self.ai_enabled and not self.anthropic_api_key:
            raise ValueError("AI_ENABLED=true requires ANTHROPIC_API_KEY")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
