# SACCO AI Operations Hub

A SaaS or self-hosted platform that replaces repetitive Excel-based SACCO processes. Staff choose an operation, upload the relevant files, run a specialised AI-assisted **agent**, review the results and exceptions, and download clean, validated outputs ready to import into **Microsoft Dynamics 365 Business Central**.

**Agents:**
- **Bank Reconciliation** matches bank statements to the cashbook, investigates exceptions and produces the reconciliation statement and schedules.
- **Financial Analyst** (new in 1.2.0-rc.1): ask in plain language for performance analysis, budget variances, cash flow forecasts, three-statement models, SACCO health indicators, risk analysis or a board pack. Claude does the analysis from your imported data; results are checked, kept in a history, exportable to Excel and PDF, and can be scheduled. See [docs/agents/FINANCIAL_ANALYST.md](docs/agents/FINANCIAL_ANALYST.md).
- **Financial Reporting** (new in 1.1.0-rc.1) prepares the statements of financial position, comprehensive income, cash flows and changes in equity, the trial balance, supporting schedules, variance analysis and SACCO indicators from Business Central (or other) exports, with validation exceptions, Excel and PDF packs and editable AI commentary. See [docs/agents/FINANCIAL_REPORTING.md](docs/agents/FINANCIAL_REPORTING.md).

In every agent a deterministic Decimal engine computes every figure; Claude explains but is **never the source of truth for any figure**.

> **Status: v1.2.0-rc.1.** Release 3 adds the Financial Analyst agent (tested with a scripted stand-in for Claude; not yet run with a live key). Release 2 added the Financial Reporting agent (complete and tested with synthetic data; not yet tested with a real Business Central export). Release 1 (Bank Reconciliation) remains a candidate until its release checklist is done. Bank Reconciliation Phases 1–8 are complete:
> - imports: Excel, CSV, TXT, PDF with OCR, MT940, camt.053, OFX and XML
> - NCBA, KCB, Co-op and Equity profiles, all **unverified**
> - the deterministic matching engine and the Exception Centre
> - the reconciliation calculation (adjusted balances and difference), adjustments with evidence, supporting documents, and mark complete / reopen
> - AI assistance (optional, off by default): reconciliation summary, management commentary, long-outstanding analysis and questions, always beside the engine's own figures
> - production readiness: S3-compatible storage, SMTP email, the retention purge, a security review, Docker images and Compose tested, user and administrator guides. Final 1.0.0 follows the [release checklist](docs/RELEASE_CHECKLIST.md)
> - reports: the 13-sheet Excel workbook, PDF statement and exception report, and Business Central general journal files for accepted adjustments (never posted). See [docs/REPORTS.md](docs/REPORTS.md)
>
> v0.5 adds: two roles with no approval stages; Neon-ready database configuration; the AI layer foundation, with "Explain this exception". Loan Repayment (check-off) Reconciliation follows Financial Reporting. See [PROJECT_STATUS.md](PROJECT_STATUS.md) and [docs/ROADMAP.md](docs/ROADMAP.md).

## Repository layout

```
backend/app/platform/   shared services: auth, tenancy, permissions, audit, settings, agent registry, storage, ingestion, jobs, AI layer
backend/app/agents/     one package per agent (bank_reconciliation/, financial_reporting/)
frontend/src/agents/    each agent's UI manifest and pages
frontend/src/components shared UI incl. ingestion (mapping editor, validation report)
docs/                   architecture, roadmap, decisions, deployment, product PRDs
samples/                synthetic demo files (clearly labelled)
```

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript 7, Vite 8, Tailwind CSS 4, shadcn/ui-style components (Radix), React Router 7, TanStack Query 5, React Hook Form + Zod 4 |
| Backend | Python 3.12–3.14, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PostgreSQL 16, Decimal arithmetic, openpyxl, xlrd, ReportLab (PDF) |
| Statements | pdfplumber + layout engine, Tesseract OCR (pypdfium2 rendering), native MT940 / camt.053 / OFX parsers, defusedxml |
| AI | Anthropic Claude (optional) behind a provider interface |
| Later phases | Excel/PDF reporting, Business Central import templates |
| Ops | Docker, Docker Compose, nginx, structured JSON logging, pytest, Vitest |

## Quick start (development, with Neon)

Requirements: Python 3.12–3.14 (3.13 recommended; 3.15 is not supported yet), Node 22.22.2+ in the 22.x line, 24.15.0+ in the 24.x line, or 26+ (see `frontend/.nvmrc`), a Neon project (or any PostgreSQL
16), and Tesseract OCR (optional locally; included in the Docker image).

1. In Neon, create the databases `sacco_recon` and `sacco_recon_test`, and copy the connection
   strings. See [docs/NEON.md](docs/NEON.md).
2. Copy `backend/.env.example` to `backend/.env` and paste in the URLs. `backend/.env` is ignored by
   Git.
3. Then run:

```bash
cd backend
pip install -r requirements-dev.txt
python -m app.cli check-database      # connection, SSL and migration state (never prints the password)
alembic upgrade head
python -m app.cli sync-reference-data
python -m app.cli seed-sample         # clearly labelled SAMPLE organisation and users
uvicorn app.main:app --reload --port 8000

cd ../frontend && npm ci && npm run dev   # http://localhost:5173
```

With a local PostgreSQL instead, create the two databases (`createdb -U postgres sacco_recon` and
`createdb -U postgres sacco_recon_test`) and point the URLs at them.

Sample sign-ins (synthetic data only, password `Sample-Pass-2026`), all at `umoja-sample.example.org`:
- `officer@` and `accountant@` are Members: they can do all operational work.
- `admin@` is the Administrator: everything a Member can do, plus users, organisation, agents and
  settings.

Try an import: sign in as the accountant, open **Bank Reconciliation → Import Centre**, choose the
NCBA account and October 2026, then upload `samples/synthetic_bank_statement_2026-10.csv`. Next,
upload `samples/synthetic_cashbook_2026-10.csv` as a cashbook with opening balance 1,250,000.00 and
closing balance 1,489,350.00.

AI assistance is optional and off by default. To try it, set `AI_ENABLED=true` and
`ANTHROPIC_API_KEY` in `backend/.env`. See [docs/AI_INTEGRATION.md](docs/AI_INTEGRATION.md).

## Tests

```bash
cd backend && pytest -q        # uses TEST_DATABASE_URL (a database whose name contains "test"; it is wiped)
cd frontend && npm test && npm run build
```

GitHub Actions (`.github/workflows/ci.yml`) runs both suites on every push and pull request.
Against Neon, run only the tests you need: the full suite is slow over the internet (docs/NEON.md §3).

## Adding an agent

See [docs/ARCHITECTURE.md §4](docs/ARCHITECTURE.md#4-the-agent-contract). In short: add `backend/app/agents/<name>/` with a manifest, register it in `app/agents/registry.py`, add a migration, add its UI manifest to `frontend/src/agents/registry.ts`, then run `python -m app.cli sync-reference-data`.

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md): the monthly reconciliation and financial reporting, step by step, for finance staff
- [docs/agents/FINANCIAL_REPORTING.md](docs/agents/FINANCIAL_REPORTING.md): Financial Reporting agent: imports, mapping, template, calculation methods, checks, AI, reports, API
- [docs/agents/FINANCIAL_ANALYST.md](docs/agents/FINANCIAL_ANALYST.md): Claude financial analyst (FP&A): monitoring, indicators, budget analysis, three-statement forecasts, scenarios, AI tools, reports, API, scheduling
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): administrator guide: installation, configuration, S3, email, retention, backup and restore, operations
- [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md): what is done and what still needs your data before 1.0.0
- [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md): Phase 8 security review and residual risks
- [docs/TEST_MATRIX.md](docs/TEST_MATRIX.md): every specification test scenario and where it is tested
- [docs/REPORTS.md](docs/REPORTS.md): reports and Business Central journal files
- [docs/PLATFORM_UPDATE_v0.5.md](docs/PLATFORM_UPDATE_v0.5.md): v0.5 review and decisions (roles, Neon, AI)
- [docs/AI_INTEGRATION.md](docs/AI_INTEGRATION.md): the AI layer and how agents use it
- [docs/NEON.md](docs/NEON.md): Neon setup, testing and moving to self-hosted
- [docs/RECONCILIATION_ENGINE.md](docs/RECONCILIATION_ENGINE.md): matching rules, classification, review and history

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): platform/agent architecture, ingestion, tenancy, roles, AI, risks
- [docs/ROADMAP.md](docs/ROADMAP.md): phases and future agents
- [docs/BANK_PROFILES.md](docs/BANK_PROFILES.md): formats, bank profiles, **validation status and limitations**
- [docs/BUSINESS_CENTRAL_CASHBOOK.md](docs/BUSINESS_CENTRAL_CASHBOOK.md): Business Central export and mapping
- [docs/agents/LOAN_REPAYMENT_RECONCILIATION.md](docs/agents/LOAN_REPAYMENT_RECONCILIATION.md): next agent's scope
- [docs/DECISIONS.md](docs/DECISIONS.md): technical decisions
- [PROJECT_STATUS.md](PROJECT_STATUS.md) · [CHANGELOG.md](CHANGELOG.md)

## Principles

- Figures come from deterministic, Decimal-based, independently tested code. AI explains and never decides.
- Nothing is silently discarded. Every source row is kept with its status and reason.
- Bank profiles will be marked **unverified** until tested against real, legitimately obtained statements.
- No internet-banking credentials, PINs or OTPs are ever collected. No journals are posted.
