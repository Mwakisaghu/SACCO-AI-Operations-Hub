# Deployment

The same images serve both deployment models. Configuration is entirely through environment variables (see `.env.example`).

## Self-hosted (Docker Compose)

```bash
cp .env.example .env
# Required: POSTGRES_PASSWORD, SECRET_KEY (>= 32 chars), FRONTEND_URL, CORS_ORIGINS
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # for SECRET_KEY
docker compose up -d --build
# First administrator and organisation (password prompted, never echoed):
docker compose exec backend python -m app.cli bootstrap \
  --org-name "Your SACCO Society Ltd" --org-code YOURSACCO \
  --email finance.admin@yoursacco.co.ke --name "Finance Administrator"
```

The web app listens on `WEB_PORT` (default 8080). **Put TLS in front of it** (Caddy, Traefik, nginx or your load balancer). `COOKIE_SECURE=true` is required in production, so the app only works over HTTPS.

The backend container runs `alembic upgrade head` and `sync-reference-data` on start. Set `RUN_MIGRATIONS=false` to run migrations as a separate release step instead.

OCR for scanned PDF statements uses **Tesseract, installed in the backend image** (`tesseract-ocr`, English). Settings: `OCR_PROVIDER` (`tesseract` or `disabled`), `OCR_LANGUAGE`, `OCR_DPI` and `OCR_PAGE_TIMEOUT_SECONDS`. Document data never leaves the server. For other languages, add the matching `tesseract-ocr-<lang>` package to the Dockerfile.

The AI assistant is off by default (`AI_ENABLED=false`). All reconciliation functions work without it.

### Backup

```bash
# Database (daily, keep per your retention policy)
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > backups/sacco_recon_$(date +%F).dump
# Uploaded source files and generated reports
docker run --rm -v sacco-ai-operations-hub_storage:/data -v "$PWD/backups":/b alpine tar czf /b/storage_$(date +%F).tgz -C /data .
```

Store backups off the host and encrypted. Test a restore at least quarterly.

### Restore

```bash
docker compose stop backend frontend
docker compose exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists < backups/sacco_recon_YYYY-MM-DD.dump
docker run --rm -v sacco-ai-operations-hub_storage:/data -v "$PWD/backups":/b alpine sh -c "rm -rf /data/* && tar xzf /b/storage_YYYY-MM-DD.tgz -C /data"
docker compose start backend frontend
curl -fsS http://localhost:8080/health/ready
```

## Cloud

- **Images:** build `backend/` and `frontend/` and push to your registry. Both run as non-root.
- **Database:** managed PostgreSQL 16 (Neon, Azure Database for PostgreSQL, Amazon RDS, Cloud SQL). Set `DATABASE_URL` to the provider's connection string as shown (`postgresql://…?sslmode=require`; the driver is added automatically), and `MIGRATION_DATABASE_URL` to the direct, non-pooled host if the provider has a pooler. See [NEON.md](NEON.md). Enable automated backups and point-in-time recovery (retain ≥ 35 days; longer per policy).
- **Secrets:** inject `SECRET_KEY`, `DATABASE_URL` and `ANTHROPIC_API_KEY` from your secret manager (Key Vault, Secrets Manager, Secret Manager). Never bake them into images.
- **Storage:** `STORAGE_BACKEND=s3` (S3-compatible object storage, encrypted at rest). The adapter arrives in Phase 2; until then use a persistent volume for `STORAGE_PATH`.
- **Tenancy:** a single deployment serves many organisations with row-level isolation (see ARCHITECTURE.md). For SACCOs that need physical separation, run one deployment per SACCO.
- **Health checks:** liveness `GET /health/live`; readiness `GET /health/ready` (503 when the database is unreachable). AI status is reported but never makes the app unready.
- **Logging/monitoring:** set `LOG_JSON=true`. Every request logs method, path, status, duration and `request_id` (also returned as `X-Request-ID`). Secrets and tokens are redacted. Alert on readiness failures, 5xx rate, `auth.account_locked` spikes and database storage.
- **Migrations:** run `alembic upgrade head && python -m app.cli sync-reference-data` as a release job with `RUN_MIGRATIONS=false` on the app containers when running more than one replica.

## Retention

`retention.source_files_days` (default 2555 days ≈ 7 years) is stored per organisation. The purge job that enforces it is delivered with file uploads in Phase 2. Audit logs are never purged by the application.

## Background jobs (reconciliation runs)

Matching runs execute through the platform job runner.

- **Single API container (default):** `JOB_MODE=background`. Runs execute in the API process
  after the request returns.
- **Several API replicas, or long runs:** set `JOB_MODE=worker` on the API, and run one or more
  workers from the same image:

  ```yaml
  worker:
    image: <backend image>
    command: python -m app.cli run-worker
    env_file: .env
    depends_on: [db]
  ```

  Workers claim queued runs with `SELECT … FOR UPDATE SKIP LOCKED`, so any number can run safely.
  A run whose worker stops sending heartbeats for `JOB_STALE_MINUTES` is marked failed and can be
  started again from the workspace.

## AI assistance (optional)

- Off unless `AI_ENABLED=true` and `ANTHROPIC_API_KEY` are set. Inject the key from your secret
  manager. Administrators can also switch AI off per organisation (Settings → AI assistance).
- The backend needs outbound HTTPS to `api.anthropic.com`. When it can't reach it, AI panels show
  "not available" and everything else works.
- Every request and answer is stored in `ai_analyses`, and what was sent is recorded with a hash.
  Include this table in backups and retention reviews. See [AI_INTEGRATION.md](AI_INTEGRATION.md)
  and check data-protection obligations before enabling AI on real member data.

## Supporting documents (v0.6)

Evidence files attached to exceptions and adjustments, and generated reports (workbooks, PDFs and
Business Central journal files, v0.8), are kept in the same file storage as
uploaded statements (`STORAGE_PATH`, or the cloud storage backend). **Back up the storage volume
together with the database.** The database holds each document's SHA-256 hash, and downloads are
refused if a restored file doesn't match it. Removing a document in the app keeps the stored file
for the audit trail; files are only deleted under the retention policy.

