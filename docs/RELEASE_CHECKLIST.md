# Release checklist

Tick each item for every release. The **Status** column records v1.0.0-rc.1, built on 7 December
2026. "Done here" means done in the build environment; the other items need you, your systems or
your data.

## A. Build and test

| # | Item | Status (v1.0.0-rc.1) |
|---|---|---|
| A1 | Backend tests pass on PostgreSQL 16 (`pytest -q`) | Done here: 314 passed |
| A2 | Frontend tests and build (`npm test`, `npm run build`) | Done here: 49 passed; build OK |
| A3 | Lint clean (`ruff check app tests alembic`) | Done here: 0 findings |
| A4 | Dependency audits (`pip-audit -r requirements.txt`, `npm audit`) | Done here: none found |
| A5 | Migrations upgrade, downgrade and upgrade again; `alembic check` clean | Done here (0001 to 0009) |
| A6 | CI green on the release branch (backend, frontend, docker) | **You:** after pushing |
| A7 | Docker images build from the official base images | **CI** (`docker` job). Done here with stand-in bases, because Docker Hub is blocked in the build environment |
| A8 | Compose stack healthy in production mode; browser walkthrough; backup, wipe and restore; restart persistence | Done here (stand-in bases, S3 and SMTP test servers) |

## B. Configuration (each environment)

| # | Item |
|---|---|
| B1 | `SECRET_KEY` of 32 or more random characters, from a secret manager |
| B2 | `ENVIRONMENT=production`, `COOKIE_SECURE=true`, TLS in front, `FRONTEND_URL` and `CORS_ORIGINS` set to the HTTPS address |
| B3 | Strong `POSTGRES_PASSWORD`, or a managed database with `sslmode=require` (`check-database` passes) |
| B4 | Storage chosen; `check-storage` passes; for S3, encryption on and public access blocked |
| B5 | `EMAIL_BACKEND=smtp`; `send-test-email` arrives; the reset link opens the HTTPS site |
| B6 | `FORWARDED_ALLOW_IPS` restricted if the API is reachable other than through the web container |
| B7 | AI: off, or on with the key in a secret manager, the organisation switch reviewed, a monthly token limit set, and the data-protection check done |
| B8 | Retention period set for each organisation; `purge-retention --dry-run` reviewed |

## C. Data and acceptance (needs your files and people)

| # | Item | Status |
|---|---|---|
| C1 | One real (anonymised) statement per bank: NCBA, KCB, Co-op, Equity. Import it, confirm the mapping, and mark the profile verified in BANK_PROFILES.md | **Open:** no samples yet |
| C2 | One Business Central cashbook export imported without manual fixes | **Open** |
| C3 | One Business Central journal file brought in with Edit in Excel into a **test** company and checked (not posted) | **Open** |
| C4 | First connection and migration on your Neon database; the full test suite in CI | **Open** |
| C5 | Run on Windows as documented (installer script, PowerShell commands) | **Open:** your machine |
| C6 | Live Claude answers reviewed on synthetic data (summary, commentary, long-outstanding, questions) | **Open** |
| C7 | User acceptance test: one full month reconciled by a finance officer, beside the current Excel process, and the figures agree | **Open** |
| C8 | Independent security review or penetration test | **Open:** recommended before go-live |

## D. Go-live

| # | Item |
|---|---|
| D1 | Backups scheduled (database daily; storage or bucket versioning) and copied off the server; one restore tested |
| D2 | Monitoring and alerts (DEPLOYMENT.md §8) |
| D3 | Administrators created with `bootstrap`; staff invited; sample data never loaded in production (`seed-sample` is refused there) |
| D4 | Users have the user guide (docs/USER_GUIDE.md) |
| D5 | Release tagged; CHANGELOG updated; images tagged with `APP_VERSION` |
| D6 | Rollback plan: the pre-upgrade backup plus the previous release's images |

## Release 2: Financial Reporting (1.1.0-rc.1)

Built and tested here with synthetic data (backend and frontend suites, a browser walkthrough with a stand-in AI
provider). Before relying on the statements:

| # | Item | Status |
|---|---|---|
| R2-1 | Import your Business Central chart of accounts and a trial balance; save the column layouts | ⏳ Needs your export |
| R2-2 | Review and confirm every account mapping (suggestions are flagged until confirmed) | ⏳ Needs your team |
| R2-3 | Compare one quarter's statements, cash flow and schedules with your Excel workings | ⏳ Needs your team |
| R2-4 | Check the loan classification bands, non-performing classes, provision rates and indicators against current SASRA requirements; adjust the template | ⏳ Needs your team |
| R2-5 | Import a G/L entries export and confirm it gives the same statements as the trial balance | ⏳ Needs your export |
| R2-6 | Run the AI tasks with your Claude key and review the commentary | ⏳ Needs your key |
| R2-7 | Migration 0010 on your Neon database (`alembic upgrade head`) | ⏳ Needs your database |

## Release 3: Financial Analyst (1.2.0-rc.1)

- [ ] Migrations 0011–0013 applied; `sync-reference-data` run; administrators sign in again (new permissions)
- [ ] Settings: key saved, **Test connection** passes with the chosen model
- [ ] Each quick action run on real data; figures compared with your own workings; check issues reviewed
- [ ] Three-statement model: balance sheet balances, cash links; an assumption edited and re-run
- [ ] Excel and PDF opened and reviewed
- [ ] One schedule created; the scheduler service running; a run observed; a second tick with unchanged data skipped
- [ ] SASRA thresholds in `backend/financial-analyst/instructions/FINANCIAL_ANALYST.md` checked against current rules
- [ ] Data-protection review before sending real financial data to Anthropic
- [ ] Monthly token limit set (`ai.monthly_token_limit`) if cost control is needed
- [ ] Instructions page: an administrator edits a skill, checks, saves with a note; a member can read but not edit; reset works

## Release 2.1: Claude financial analyst (1.2.0-rc.1)

Built and tested here with synthetic data and a scripted stand-in for Claude. Before relying on it:

| # | Item | Status |
|---|---|---|
| R2.1-1 | Migrations through 0013 on your database (`alembic upgrade head`), then `python -m app.cli sync-reference-data` | ⏳ Needs your database |
| R2.1-2 | Run an analysis on your data; review the observations and adjust the thresholds in Settings (liquidity, capital, PAR, NPL are illustrative) | ⏳ Needs your team |
| R2.1-3 | Review the indicator definitions against your policies and current SASRA requirements | ⏳ Needs your team |
| R2.1-4 | Try the analyst conversation, commentary and forecast explanation with your Claude key (`AI_ENABLED=true`); check usage and the token limit | ⏳ Needs your key |
| R2.1-5 | Prepare a forecast; review every derived assumption and its basis; compare a projection with your own plan | ⏳ Needs your team |
| R2.1-6 | Run the scheduler (`run-scheduler`, `run-worker` or the Compose `scheduler` service) and switch on a weekly schedule | ⏳ Needs your server |
| R2.1-7 | Email alerts: configure SMTP, switch on `email_alerts`, confirm administrators receive a test alert | ⏳ Optional |
