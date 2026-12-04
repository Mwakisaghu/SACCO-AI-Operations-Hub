# SACCO Bank Reconciliation AI

A standalone, multi-tenant bank reconciliation application for SACCOs and financial institutions. Finance teams upload bank statements and cashbook exports. A deterministic engine matches transactions and computes the reconciliation, and Claude explains exceptions and drafts commentary. **Claude is never the source of truth for any figure.**

> **Status: Phase 1 of 8 complete** (foundation: auth, roles, tenants, bank accounts, audit, deployment). Imports, matching, reconciliation, AI and reports come in later phases. See [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript 7, Vite 8, Tailwind CSS 4, shadcn/ui-style components (Radix), React Router 7, TanStack Query 5, React Hook Form + Zod 4, Recharts |
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PostgreSQL 16, Decimal arithmetic |
| Later phases | Pandas, OpenPyXL, pdfplumber/PyMuPDF, OCR provider, MT940/CAMT/OFX parsers, Anthropic Claude API |
| Ops | Docker, Docker Compose, nginx, structured JSON logging, pytest, Vitest |

## Quick start (development)

Requirements: Python 3.12+, Node 22+, PostgreSQL 16.

```bash
# Database
createdb sacco_recon && createdb sacco_recon_test

# Backend
cd backend
pip install -r requirements-dev.txt
export DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/sacco_recon"
alembic upgrade head
python -m app.cli seed-sample          # clearly labelled SAMPLE organisation + one user per role
uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm ci
npm run dev                            # http://localhost:5173 (proxies /api to :8000)
```

Sample sign-ins (synthetic data only, password `Sample-Pass-2026`):

| Role | Email |
|---|---|
| Finance Officer | officer@umoja-sample.example.org |
| Accountant | accountant@umoja-sample.example.org |
| Finance Supervisor | supervisor@umoja-sample.example.org |
| Internal Auditor | auditor@umoja-sample.example.org |
| Administrator | admin@umoja-sample.example.org |

`seed-sample` refuses to run when `ENVIRONMENT=production`. For real deployments use `python -m app.cli bootstrap` (see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

API documentation (non-production only): http://localhost:8000/api/docs

## Tests

```bash
cd backend && TEST_DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/sacco_recon_test" pytest
cd frontend && npm test && npm run build
```

The backend suite drops and rebuilds the test schema from Alembic migrations on every run.

## Deployment

Self-hosted (Docker Compose) and cloud: see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). Environment variables: [.env.example](.env.example).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): architecture, tenant isolation, roles, data model, implementation checklist, risks
- [docs/DECISIONS.md](docs/DECISIONS.md): technical decisions
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): self-hosted, cloud, backup and restore
- [PROJECT_STATUS.md](PROJECT_STATUS.md): progress, test status, known issues
- [CHANGELOG.md](CHANGELOG.md)

## Principles

- Reconciliation, matching and calculations are deterministic, use `Decimal`, and are testable without the API, the UI or Claude.
- Nothing is silently discarded. Rejected rows are kept with reasons, and every match keeps its evidence.
- Bank profiles (NCBA, KCB, Co-op, Equity) will be marked **unverified** until tested against real, legitimately obtained sample statements.
- The application never collects internet-banking credentials, PINs or OTPs, and never posts journals.
