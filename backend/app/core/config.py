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
    # Per-address limit on sign-in and password-reset requests (0 switches it off). See core/rate_limit.py.
    auth_rate_limit_per_minute: int = Field(default=20, ge=0, le=10_000)
    refresh_cookie_name: str = "sbr_refresh"
    cookie_secure: bool = False  # must be True behind HTTPS in production

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # File storage: "local" (a directory or Docker volume) or "s3" (AWS S3 or any S3-compatible
    # service such as MinIO, Wasabi, Cloudflare R2 or Ceph).
    storage_backend: Literal["local", "s3"] = "local"
    storage_path: str = "./storage"
    s3_bucket: str | None = None
    s3_prefix: str = ""                       # optional key prefix, e.g. "sacco-hub/prod"
    s3_region: str | None = None
    s3_endpoint_url: str | None = None        # leave empty for AWS; set for MinIO, Wasabi, R2…
    s3_access_key_id: str | None = None       # leave empty to use the standard AWS credential chain
    s3_secret_access_key: str | None = None
    s3_addressing_style: Literal["auto", "path", "virtual"] = "auto"   # MinIO usually needs "path"
    s3_server_side_encryption: Literal["AES256", "aws:kms", "none"] = "AES256"
    s3_kms_key_id: str | None = None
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
    # Financial Analyst agent (Claude performs the analysis; D-113)
    financial_analyst_content_dir: str = ""      # instructions and skills; default: <backend>/financial-analyst
    financial_analyst_models: str = "claude-opus-5-5,claude-sonnet-5-5,claude-haiku-5-5"
    financial_analyst_timeout_seconds: int = Field(default=300, ge=30, le=900)
    financial_analyst_max_output_tokens: int = Field(default=16000, ge=2000, le=20000)
    financial_analyst_max_tool_calls: int = Field(default=10, ge=0, le=30)
    ai_max_output_tokens: int = Field(default=2000, ge=256, le=8000)
    ai_max_tool_calls: int = Field(default=8, ge=1, le=20)  # tool calls per AI answer (financial analyst)

    # Email delivery for password resets: "console" logs that a reset was issued (the link only
    # outside production); "smtp" sends it through your mail server; "disabled" sends nothing.
    email_backend: Literal["console", "smtp", "disabled"] = "console"
    frontend_url: str = "http://localhost:5173"
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None              # e.g. no-reply@yoursacco.co.ke
    smtp_from_name: str = "SACCO AI Operations Hub"
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=120)
    smtp_ca_file: str | None = None           # CA bundle for a mail server with a private certificate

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
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("STORAGE_BACKEND=s3 requires S3_BUCKET")
        if self.s3_server_side_encryption == "aws:kms" and self.storage_backend == "s3" and not self.s3_kms_key_id:
            raise ValueError("S3_SERVER_SIDE_ENCRYPTION=aws:kms requires S3_KMS_KEY_ID")
        if bool(self.s3_access_key_id) != bool(self.s3_secret_access_key):
            raise ValueError("Set both S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY, or neither")
        if self.email_backend == "smtp" and not (self.smtp_host and self.smtp_from):
            raise ValueError("EMAIL_BACKEND=smtp requires SMTP_HOST and SMTP_FROM")
        if self.environment == "production" and self.email_backend == "smtp" and self.smtp_security == "none" \
                and self.smtp_username:
            raise ValueError("SMTP_SECURITY=none would send the SMTP password unencrypted; use starttls or ssl")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
