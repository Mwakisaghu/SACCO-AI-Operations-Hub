# Deployment and administration guide

One codebase and the same two images serve both deployment models: self-hosted with Docker Compose,
and cloud. All configuration is through environment variables: `.env.example` lists every one,
with comments.

## 1. Self-hosted with Docker Compose

### Requirements
- A Linux server with Docker Engine 24+ and the Compose plugin; 2 CPUs, 4 GB RAM and 20 GB of disk
  are enough for one SACCO.
- A DNS name and a TLS certificate. The app must be served over HTTPS (`COOKIE_SECURE=true`).
- An SMTP server or relay for password-reset emails.

### Install
Run these from the folder that holds `docker-compose.yml`:

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"      # paste as SECRET_KEY
# Edit .env: POSTGRES_PASSWORD, SECRET_KEY, FRONTEND_URL, CORS_ORIGINS, SMTP_* (section 3)
docker compose up -d --build --wait db backend frontend
docker compose up -d --no-deps maintenance scheduler
docker compose exec backend python -m app.cli check-database
docker compose exec backend python -m app.cli check-storage
docker compose exec backend python -m app.cli send-test-email --to you@yoursacco.co.ke
# First administrator and organisation (the password is prompted for and never echoed):
docker compose exec backend python -m app.cli bootstrap \
  --org-name "Your SACCO Society Ltd" --org-code YOURSACCO \
  --email finance.admin@yoursacco.co.ke --name "Finance Administrator"
```

Services:

The maintenance and scheduler processes have no HTTP healthcheck, so start them separately from
the services checked with `--wait`.

| Service | Purpose |
|---|---|
| `db` | PostgreSQL 16. The database must use UTF-8 encoding, which the official image and every managed provider do by default |
| `backend` | The API, on port 8000 inside the Compose network only. It applies migrations and refreshes reference data on start (`RUN_MIGRATIONS=false` turns this off) |
| `maintenance` | Runs the retention purge every 24 hours (section 5) |
| `frontend` | nginx, serving the web app and passing `/api` to the backend, on `WEB_PORT` (default 8080) |

Put TLS in front of port 8080 (Caddy, Traefik, nginx or your load balancer), forwarding
`X-Forwarded-For` and `X-Forwarded-Proto`.

**Images from a mirror or internal registry.** If your servers cannot reach Docker Hub, set
`PYTHON_IMAGE`, `NODE_IMAGE`, `NGINX_IMAGE` and `POSTGRES_IMAGE` in `.env` to the same images in your
registry. Nothing else changes.

**Hardening built in:** both application images run as non-root users; every container has
`no-new-privileges`; the backend, maintenance and web containers drop all Linux capabilities; the API
is not published outside the Compose network.

### Upgrade
```bash
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > backups/pre-upgrade_$(date +%F).dump
git pull                     # or unpack the new release
docker compose up -d --build --wait db backend frontend
docker compose up -d --no-deps maintenance scheduler
curl -fsS http://localhost:8080/health/ready
```
Migrations run automatically when the backend starts. They are additive. To go back, restore the
pre-upgrade backup together with the previous release.

## 2. Cloud

- **Images:** build `backend/` and `frontend/` and push them to your registry. Both run as non-root.
  CI builds them on every push (`.github/workflows/ci.yml`, job `docker`).
- **Database:** managed PostgreSQL 16 (Neon, Azure Database for PostgreSQL, Amazon RDS, Cloud SQL).
  Set `DATABASE_URL` to the provider's connection string as shown (`postgresql://…?sslmode=require`;
  the driver is added automatically). If the provider has a pooler, set `MIGRATION_DATABASE_URL` to
  the direct, non-pooled host. See [NEON.md](NEON.md). Turn on automated backups and point-in-time
  recovery (35 days or more).
- **Storage:** `STORAGE_BACKEND=s3` (section 4).
- **Secrets:** inject `SECRET_KEY`, `DATABASE_URL`, `SMTP_PASSWORD`, `S3_SECRET_ACCESS_KEY` and
  `ANTHROPIC_API_KEY` from your secret manager. Never bake them into images.
- **Several API replicas:** set `RUN_MIGRATIONS=false` on them and run
  `alembic upgrade head && python -m app.cli sync-reference-data` as a release job; set
  `JOB_MODE=worker` and run `python -m app.cli run-worker` (section 7); run one maintenance container;
  and add a rate limit on sign-in at the load balancer, because the built-in limit is per process.
- **Tenancy:** one deployment serves many organisations with row-level isolation. For a SACCO that
  needs physical separation, run one deployment for it.

## 3. Email (password resets)

| Variable | Meaning |
|---|---|
| `EMAIL_BACKEND` | `smtp` sends email; `console` only logs (the link appears in logs outside production only); `disabled` sends nothing |
| `SMTP_HOST`, `SMTP_PORT` | Your mail server: 587 with `starttls`, 465 with `ssl`, 25 for a local relay |
| `SMTP_SECURITY` | `starttls`, `ssl`, or `none`. Production refuses `none` together with a password |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Optional login |
| `SMTP_FROM`, `SMTP_FROM_NAME` | The sender |
| `SMTP_CA_FILE` | Only for a mail server with a private certificate |

Check the settings with `python -m app.cli send-test-email --to <address>`. Delivery failures are
logged (`password_reset_email_failed`) and never shown to the person asking, so the page cannot be
used to discover which addresses have accounts. The reset link expires after
`PASSWORD_RESET_MINUTES` and works once. The token is placed after `#`, so it never reaches web-server
logs.

## 4. File storage

Uploaded statements and cashbooks, evidence documents and generated reports all live in one store.

- **Local** (`STORAGE_BACKEND=local`): the `storage` Docker volume (`STORAGE_PATH`). Files are written
  with mode 0600.
- **S3-compatible** (`STORAGE_BACKEND=s3`): AWS S3, MinIO, Wasabi, Cloudflare R2 or Ceph.
  - Set `S3_BUCKET`, and optionally `S3_PREFIX`, `S3_REGION` and `S3_ENDPOINT_URL`. The endpoint is
    empty for AWS; MinIO usually also needs `S3_ADDRESSING_STYLE=path`.
  - Credentials come from `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`, or from the standard AWS
    chain (instance role, environment, profile).
  - Objects are written with server-side encryption: `S3_SERVER_SIDE_ENCRYPTION=AES256` by default,
    or `aws:kms` with `S3_KMS_KEY_ID`.
  - Block public access on the bucket.
  - The application needs only `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` and `s3:ListBucket`
    (for the health check's `HeadBucket`).

Check with `python -m app.cli check-storage`. `GET /health/ready` reports the storage status. Every
file's SHA-256 is kept in the database, and evidence and report downloads are refused if the stored
bytes no longer match.

Moving from local storage to S3: copy the volume's contents into the bucket under the same keys (for
example `aws s3 sync`), then switch `STORAGE_BACKEND`.

## 5. Retention

`retention.source_files_days` is an organisation setting (Settings page; default 2555 days, about 7
years; minimum 30). The `maintenance` service runs `python -m app.cli purge-retention --every-hours 24`.

- **Deleted:** stored source files (bank statements and cashbook exports) older than the
  organisation's current retention period, unless an import made from them is still waiting for
  mapping or acceptance.
- **Kept:** the file's record (name, size, SHA-256, who uploaded it, when it was purged), every
  imported row with its raw text, and all transactions, reconciliations, evidence documents,
  generated reports, AI analyses and audit logs.
- **Audit:** each run records `retention.files_purged` per organisation, with the count and file IDs.
- **Preview:** `docker compose exec backend python -m app.cli purge-retention --dry-run` lists what
  would be deleted and changes nothing.

After purging, the import page says when the original was deleted instead of offering a download.

## 6. Backup and restore

These commands were tested end to end on this release (a backup, a deliberate wipe, a restore, and
checksum verification of every report). Run them from the folder that holds `docker-compose.yml`.
Create the `backups` folder first (`mkdir -p backups`).

### Backup
```bash
# Database (daily)
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > backups/sacco_recon_$(date +%F).dump
# Local file storage (skip when STORAGE_BACKEND=s3; use bucket versioning or replication instead)
docker compose run --rm --no-deps -T --entrypoint tar backend czf - -C /data/storage . > backups/storage_$(date +%F).tgz
```
Copy backups off the server, encrypted, and keep them according to your policy. Test a restore at
least every quarter.

### Restore
```bash
docker compose stop backend frontend maintenance
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < backups/sacco_recon_YYYY-MM-DD.dump
docker compose run --rm --no-deps -T --entrypoint tar backend xzf - -C /data/storage < backups/storage_YYYY-MM-DD.tgz
docker compose start backend frontend maintenance
curl -fsS http://localhost:8080/health/ready
```
The storage restore extracts over the volume. Files added since the backup stay, which is harmless:
nothing in the restored database refers to them.

## 7. Background jobs (matching runs)

- **One API container (default):** `JOB_MODE=background`; runs execute in the API process.
- **Several API replicas, or long runs:** set `JOB_MODE=worker` and add workers from the same image:

  ```yaml
  worker:
    image: sacco-hub-backend:${APP_VERSION:-latest}
    command: ["python", "-m", "app.cli", "run-worker"]
    env_file: .env
    environment: {RUN_MIGRATIONS: "false"}
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    depends_on: {backend: {condition: service_healthy}}
  ```
  Workers claim runs with `SELECT … FOR UPDATE SKIP LOCKED`, so any number can run. A run without a
  heartbeat for `JOB_STALE_MINUTES` is marked failed and can be started again.

### Scheduled financial analysis (v1.2)

The financial analyst's schedules and "analyse new data" need the scheduler:
- Compose: the `scheduler` service (`python -m app.cli run-scheduler`) is included.
- Without Compose: run `python -m app.cli run-scheduler` as a service, or `run-scheduler --once` every few minutes from cron / Task Scheduler.
- With `JOB_MODE=worker`, `run-worker` also ticks the scheduler (disable with `--no-scheduler`).

## 8. Operations

- **Health:** liveness `GET /health/live`; readiness `GET /health/ready` (database, migration,
  storage; 503 when either is unavailable). Email and AI are reported, but never make the app unready.
- **Logs:** `LOG_JSON=true` gives one JSON line per request (method, path, status, duration,
  `request_id`, which is also returned as `X-Request-ID`). Secrets and tokens are redacted; web access
  logs omit query strings.
- **Alert on:** readiness failures, the 5xx rate, `password_reset_email_failed`, `auth.account_locked`
  spikes, HTTP 429 spikes, `retention_purge` errors, and database and disk usage.
- **Sign-in protection:** an account locks after `MAX_FAILED_LOGINS` failures for `LOCKOUT_MINUTES`.
  Each address may make `AUTH_RATE_LIMIT_PER_MINUTE` sign-in or reset attempts a minute. The address
  comes from `X-Forwarded-For` only when it is set by a proxy listed in `FORWARDED_ALLOW_IPS`
  (default `*`, which suits Compose, where only the web container reaches the API).
- **OCR:** Tesseract is in the backend image (`OCR_PROVIDER`, `OCR_LANGUAGE`, `OCR_DPI`,
  `OCR_PAGE_TIMEOUT_SECONDS`). Document data never leaves the server.
- **AI (optional):** off unless `AI_ENABLED=true` and `ANTHROPIC_API_KEY` are set; it needs outbound
  HTTPS to `api.anthropic.com`. Every request and answer is kept in `ai_analyses`. See
  [AI_INTEGRATION.md](AI_INTEGRATION.md), and check data-protection obligations before enabling it on
  real member data.

## 9. Useful commands

| Command (inside the backend container) | Purpose |
|---|---|
| `python -m app.cli check-database` | Connect, check SSL and the migration revision |
| `python -m app.cli check-storage` | Write, read and delete a probe file |
| `python -m app.cli send-test-email --to <address>` | Send a test email with the SMTP settings |
| `python -m app.cli purge-retention [--dry-run] [--organisation CODE]` | Run the retention purge once |
| `python -m app.cli bootstrap …` | Create the first administrator and organisation |
| `python -m app.cli sync-reference-data` | Refresh roles, permissions and default settings |
| `python -m app.cli run-worker [--once]` | Process queued matching runs |

## 10. Financial Analyst (Release 3)

- Migrations 0011–0013 run with the others (the container entrypoint runs them; then `sync-reference-data`).
- Schedules need the scheduler: the `scheduler` service in `docker-compose.yml` (`python -m app.cli run-scheduler`),
  or `run-worker` when `JOB_MODE=worker` (it also ticks), or `python -m app.cli run-scheduler --once` from cron every
  minute. Without one, manual analyses still work and schedules wait.
- An Anthropic key: either an administrator stores one in the app (encrypted with `SECRET_KEY`; keep `SECRET_KEY`
  stable and backed up) or set `AI_ENABLED=true` and `ANTHROPIC_API_KEY` on the server.
- Optional: `FINANCIAL_ANALYST_MODELS`, `FINANCIAL_ANALYST_TIMEOUT_SECONDS`, `FINANCIAL_ANALYST_MAX_OUTPUT_TOKENS`,
  `FINANCIAL_ANALYST_MAX_TOOL_CALLS`, `FINANCIAL_ANALYST_CONTENT_DIR` (see `.env.example`).
- Outbound HTTPS to `api.anthropic.com` must be allowed from the backend and scheduler containers.
