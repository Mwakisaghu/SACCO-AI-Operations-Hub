# SACCO AI Operations Hub

A SaaS or self-hosted platform where SACCO staff choose an operation, upload the relevant files, run a specialised AI-assisted **agent**, review the results and exceptions, approve where required, and download the outputs.

**First agent: Bank Reconciliation.** It matches bank statements to the cashbook, investigates exceptions and produces the reconciliation statement and schedules. A deterministic engine computes every figure, and Claude explains but is **never the source of truth for any figure**.

> **Status: Bank Reconciliation Phase 2 of 8 complete** (imports, Mapping Studio, validation), on a platform restructured for multiple agents. See [PROJECT_STATUS.md](PROJECT_STATUS.md) and [docs/ROADMAP.md](docs/ROADMAP.md).

## Repository layout

```
backend/app/platform/   shared services: auth, tenancy, RBAC, audit, settings, agent registry, storage, ingestion
backend/app/agents/     one package per agent (bank_reconciliation/ today)
frontend/src/agents/    each agent's UI manifest and pages
frontend/src/components shared UI incl. ingestion (mapping editor, validation report)
docs/                   architecture, roadmap, decisions, deployment, product PRDs
samples/                synthetic demo files (clearly labelled)
```

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript 7, Vite 8, Tailwind CSS 4, shadcn/ui-style components (Radix), React Router 7, TanStack Query 5, React Hook Form + Zod 4 |
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PostgreSQL 16, Decimal arithmetic, openpyxl, xlrd |
| Later phases | pdfplumber/PyMuPDF, OCR provider, MT940/CAMT/OFX readers, Anthropic Claude API |
| Ops | Docker, Docker Compose, nginx, structured JSON logging, pytest, Vitest |

## Quick start (development)

Requirements: Python 3.12+, Node 22+, PostgreSQL 16.

```bash
createdb sacco_recon && createdb sacco_recon_test

cd backend
pip install -r requirements-dev.txt
export DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/sacco_recon"
alembic upgrade head
python -m app.cli seed-sample          # clearly labelled SAMPLE organisation + one user per role
uvicorn app.main:app --reload --port 8000

cd ../frontend && npm ci && npm run dev   # http://localhost:5173
```

Sample sign-ins (synthetic data only, password `Sample-Pass-2026`): `officer@`, `accountant@`, `supervisor@`, `auditor@`, `admin@` + `umoja-sample.example.org`.

Try an import: sign in as the accountant, open **Bank Reconciliation → Import Centre**, choose the NCBA account and October 2026, then upload `samples/synthetic_bank_statement_2026-10.csv`. Next, upload `samples/synthetic_cashbook_2026-10.csv` as a cashbook with opening balance 1,250,000.00 and closing balance 1,489,350.00.

## Tests

```bash
cd backend && TEST_DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/sacco_recon_test" pytest
cd frontend && npm test && npm run build
```

## Adding an agent

See [docs/ARCHITECTURE.md §4](docs/ARCHITECTURE.md#4-the-agent-contract). In short: add `backend/app/agents/<name>/` with a manifest, register it in `app/agents/registry.py`, add a migration, add its UI manifest to `frontend/src/agents/registry.ts`, then run `python -m app.cli sync-reference-data`.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): platform/agent architecture, Phase 1 review, ingestion, tenancy, roles, risks
- [docs/ROADMAP.md](docs/ROADMAP.md): phases and future agents
- [docs/DECISIONS.md](docs/DECISIONS.md): technical decisions
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): self-hosted, cloud, backup and restore
- [PROJECT_STATUS.md](PROJECT_STATUS.md) · [CHANGELOG.md](CHANGELOG.md)

## Principles

- Figures come from deterministic, Decimal-based, independently tested code. AI explains and never decides.
- Nothing is silently discarded. Every source row is kept with its status and reason.
- Bank profiles will be marked **unverified** until tested against real, legitimately obtained statements.
- No internet-banking credentials, PINs or OTPs are ever collected. No journals are posted.
