# Roadmap — SACCO AI Operations Hub

Goal: **replace repetitive Excel-based SACCO processes with specialised agents that produce clean, validated outputs ready to import into Microsoft Dynamics 365 Business Central.** Priority: a fully working Bank Reconciliation agent first, then Financial Reporting (built in 1.1.0-rc.1), then Loan Repayment (check-off) Reconciliation. Platform services are built alongside the agent phase that first needs them (see ARCHITECTURE.md §6). No approval workflows or elaborate roles (D-057, D-058).

## Release 1 — Bank Reconciliation agent

| Phase | Agent work | Platform work delivered with it | Status |
|---|---|---|---|
| 1 Foundation | Bank accounts, cashbook GL accounts | Auth, sessions, RBAC, tenancy, organisations, users, audit, settings, health, Docker | ✅ Done (v0.1.0) |
| 2 Import foundation | Bank statement + cashbook import, direction normalisation, balance proofs, templates, standard transaction tables | **Hub restructure** (platform/agent split, registry, enablement, Operations Centre), storage, ingestion framework, Mapping Studio, validation engine | ✅ Done (v0.2.0) |
| 3 Bank statement formats | NCBA, KCB, Co-op, Equity versioned profiles (**unverified**, see BANK_PROFILES.md), bank detection, extraction verification, Business Central cashbook support | PDF text + layout engine, local Tesseract OCR, MT940, camt.053, OFX/QFX, generic XML and fixed-width TXT as **platform readers** | ✅ Done (v0.3.0) |
| 4 Reconciliation engine | Deterministic matching rules, scoring, split/consolidated matches, exception classification, prior-period carry-forward | **Operation runs** (immutable once complete, config snapshot) + PostgreSQL-backed **job runner** with progress | ✅ Done (v0.4.0) |
| v0.5 Platform update | "Explain this exception" (first AI task) | **Two roles, no approvals**; **Neon-ready database configuration**; **AI layer foundation** (provider interface, agent AI tasks, guardrails, `ai_analyses`, switches); CI | ✅ Done (v0.5.0) |
| 5 Financial reconciliation | Decimal calculation engine (adjusted bank and cashbook balances, remaining difference), adjustments linked to exceptions and evidence, supporting-document attachments, **mark complete / reopen** (any user, audited; no approval stage) | Evidence-file safety (`platform/documents.py`) on the platform storage | ✅ Done (v0.6.0) |
| 6 AI assistance | Reconciliation summary, management commentary, long-outstanding analysis, questions about a reconciliation (conversations), AI Assistant page | Questions and conversations as AI tasks, amount checks on answers, staleness markers, monthly token limit, **usage reporting** | ✅ Done (v0.7.0) |
| 7 Reports and Business Central outputs | 13-sheet Excel workbook, PDF statement, PDF exception report, schedules; **Business Central import templates** (for example general journal lines for bank charges and direct credits; configurable columns; never posted automatically) | **Deliverables framework** (generated files, checksums, download audit, report history) | ✅ Done (v0.8.0) |
| 8 Production readiness | Full scenario test matrix, user and administrator guides, release checklist | Security review and fixes, **S3-compatible storage**, **SMTP email**, **retention purge**, Docker images built and Compose tested, CI audits | ✅ Done (v1.0.0-rc.1); final 1.0.0 after the release checklist's section C |

## Release 2 — Financial Reporting agent (v1.1.0-rc.1)

| Area | Delivered | Status |
|---|---|---|
| Imports | Chart of accounts, trial balance (actual, comparative, opening or budget), G/L entries (with history or an opening dataset), fixed asset register, loan portfolio, account mappings; Excel and CSV; saved layouts | ✅ Done |
| Mapping and template | Account-to-line mapping with effective dates, rule-based suggestions with confidence (reviewed by people), CSV export/import; versioned, validated reporting template (default SACCO IFRS-style structure) | ✅ Done |
| Engine | Trial balance, financial position, comprehensive income, cash flows (indirect), changes in equity, 14 schedules, comparatives, budget variance, year to date, indicators, segment analysis, dimension filters | ✅ Done |
| Validation | 17 exception categories with amounts, source rows and steps; review notes; runs immutable | ✅ Done |
| AI | Summary, movements, data quality, draft commentary (copied and edited by people, labelled by origin), questions | ✅ Done |
| Reports | 12-sheet Excel pack; PDF statements, pack, trial balance, schedules, variance, validation, commentary | ✅ Done |
| Web app | Dashboard, data imports, account mapping, runs and workspace, validation centre, reports, template | ✅ Done |
| Acceptance | A real Business Central export, SASRA definitions checked by your team, user acceptance | ⏳ Needs your data |

## Release 3 — Financial Analyst agent (v1.2.0-rc.1)
Claude-powered analysis, budget vs actual, cash flow forecasting, three-statement models, SACCO health, risks and
board packs; schedules; history and compare; Excel and PDF. See docs/agents/FINANCIAL_ANALYST.md. Next: acceptance
with a live key; possible additions: email delivery of scheduled results, more skills (loan product profitability,
dividend capacity), organisation-editable skills in the app.

## Release 4+ — further agents (each reuses the platform)

## Release 2.1 — Claude financial analyst (v1.2.0-rc.1)

| Area | Delivered | Status |
|---|---|---|
| Analysis | Configurable indicators (ROA, ROE, NIM, cost of funds, liquidity, PAR...), budget against actual with year to date and year-end projection, rule-based observations with evidence | ✅ Done |
| Modelling | Integrated three-statement forecasts from balanced postings through the reporting engine; base, optimistic, pessimistic and custom scenarios; versions | ✅ Done |
| Monitoring | Schedules (daily, weekly, monthly) on the job runner, automatic analysis of new data, observation tracking, "no new data" checks, email alerts | ✅ Done |
| Intelligence | Claude analyst with read-only tools; AI commentary (editable, labelled); nine PDF reports and two workbooks | ✅ Done |
| Acceptance | Your data, thresholds and assumptions reviewed; live Claude | ⏳ Needs your data and key |

## Release 3+ — further agents (each reuses the platform)

| Agent | Reuses | New work |
|---|---|---|
| **Loan Repayment Reconciliation / check-off (next)** | Ingestion (bank/M-Pesa/payroll check-off files), Mapping Studio, operation runs, job runner, matching patterns, reports, AI layer, Business Central templates | Loan ledger schema, allocation rules, check-off variance explanations |
| Data Migration and Data Quality | Ingestion and validation engine almost entirely, Business Central templates | Rule library for member and loan data; migration templates |
| SASRA Reporting Assistant | Financial Reporting datasets, template, loan classification and indicators, deliverables | Verified prudential return templates and checks |
| Loan Portfolio Monitoring | Ingestion, job runner, dashboards, AI | Arrears/PAR analytics |
| Audit Preparation | Deliverables, audit trail, outputs from other agents | Schedules and PBC tracking |

**Confirmed (2026-12-04): Loan Repayment Reconciliation**; on 2026-12-07 Financial Reporting was brought forward as Release 2, so Loan Repayment Reconciliation follows it. See [agents/LOAN_REPAYMENT_RECONCILIATION.md](agents/LOAN_REPAYMENT_RECONCILIATION.md). The order of the remaining agents is still to be confirmed.

## Platform backlog (when triggered)

- Approvals or narrower roles: only if a future need arises. Endpoints already check individual permissions, so this means declaring a new role and its grants, with no endpoint changes.
- In-app notifications for finished runs: when runs take long enough to need them (Phase 4 runs finish in seconds).
- Per-agent licensing or usage metering: when SaaS billing is defined.
