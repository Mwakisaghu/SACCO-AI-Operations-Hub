# Roadmap — SACCO AI Operations Hub

Priority: **a fully working Bank Reconciliation agent first.** Platform services are built alongside the agent phase that first needs them (see ARCHITECTURE.md §6).

## Release 1 — Bank Reconciliation agent

| Phase | Agent work | Platform work delivered with it | Status |
|---|---|---|---|
| 1 Foundation | Bank accounts, cashbook GL accounts | Auth, sessions, RBAC, tenancy, organisations, users, audit, settings, health, Docker | ✅ Done (v0.1.0) |
| 2 Import foundation | Bank statement + cashbook import, direction normalisation, balance proofs, templates, standard transaction tables | **Hub restructure** (platform/agent split, registry, enablement, Operations Centre), storage, ingestion framework, Mapping Studio, validation engine | ✅ Done (v0.2.0) |
| 3 Bank statement formats | NCBA, KCB, Co-op, Equity versioned profiles (**unverified**, see BANK_PROFILES.md), bank detection, extraction verification, Business Central cashbook support | PDF text + layout engine, local Tesseract OCR, MT940, camt.053, OFX/QFX, generic XML and fixed-width TXT as **platform readers** | ✅ Done (v0.3.0) |
| 4 Reconciliation engine | Deterministic matching rules, scoring, split/consolidated matches, exception classification, prior-period carry-forward | **Operation runs** (immutable once complete, config snapshot) + PostgreSQL-backed **job runner** with progress | ✅ Done (v0.4.0) |
| 5 Financial reconciliation | Decimal calculation engine, adjustments with evidence, reconciliation workspace, submit/approve | Approval actions on operation runs (generalisable) | Next |
| 6 Claude AI | Exception explanations, summaries, management commentary, Q&A | **AI provider service** (minimisation, structured output, failure fallback, usage log) | Planned |
| 7 Reports | 13-sheet Excel workbook, PDF statement, PDF exception report, schedules | **Deliverables framework** (generated files, checksums, download audit, report history) | Planned |
| 8 Production readiness | Full scenario test matrix, user guides | Security review, SMTP notifications, S3-compatible storage, Docker image build + compose test, release checklist | Planned |

## Release 2+ — further agents (each reuses the platform)

| Agent | Reuses | New work |
|---|---|---|
| **Loan Repayment Reconciliation (confirmed 2nd)** | Ingestion (bank/M-Pesa/payroll check-off files), Mapping Studio, operation runs, job runner, matching patterns, reports, AI | Loan ledger schema, allocation rules |
| Data Quality and Validation | Ingestion and validation engine almost entirely | Rule library for member and loan data |
| Financial Reporting | Ingestion (trial balance/GL), deliverables, approvals, AI commentary | Statement mapping, period close |
| SASRA Reporting Assistant | Financial Reporting outputs, deliverables, approvals | Prudential return templates and checks |
| Loan Portfolio Monitoring | Ingestion, job runner, dashboards, AI | Arrears/PAR analytics |
| Audit Preparation | Deliverables, audit trail, outputs from other agents | Schedules and PBC tracking |

**Confirmed (2026-12-04): Loan Repayment Reconciliation is the second agent**, starting after Release 1. See [agents/LOAN_REPAYMENT_RECONCILIATION.md](agents/LOAN_REPAYMENT_RECONCILIATION.md). The order of the remaining agents is still to be confirmed.

## Platform backlog (when triggered)

- Generic approval workflow: when the second agent needs approvals.
- Custom roles per organisation: when a non-finance agent (e.g. lending) needs roles beyond the five finance roles. The database already supports it.
- In-app notifications for finished runs: when runs take long enough to need them (Phase 4 runs finish in seconds).
- Per-agent licensing or usage metering: when SaaS billing is defined.
