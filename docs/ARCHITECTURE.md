# Architecture — SACCO Bank Reconciliation AI

## 1. Starting point

The workspace was empty at the start of Phase 1 (no repository, no prior code). Everything here is new. The product requirements come from the *Master Build Prompt* and the *SACCO AI Operations Hub V2* PRD.

## 2. Target architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│ React + TypeScript SPA (Vite, Tailwind, shadcn-style UI, TanStack Query)  │
│ Dashboard · Reconciliation workspace · Import Centre · Mapping Studio ... │
└──────────────────────────────┬───────────────────────────────────────────┘
                               │ same-origin /api (nginx reverse proxy)
┌──────────────────────────────▼───────────────────────────────────────────┐
│ FastAPI — API layer (app/api)                                             │
│   auth deps · tenant resolution (X-Organisation-ID) · permission checks   │
├───────────────────────────────────────────────────────────────────────────┤
│ Application services (app/platform/services)                                       │
│   Auth · Organisation · User · BankAccount · Settings · Audit             │
│   Import* · Mapping* · Validation* · Reconciliation* · Report* · AI*      │
├──────────────┬──────────────────┬───────────────────┬────────────────────┤
│ Import       │ Domain engines   │ Claude service*   │ Reporting*         │
│ adapters*    │ (pure Python,    │ (explain only;    │ (OpenPyXL, PDF)    │
│ Excel/CSV/   │  Decimal, no IO) │  optional)        │                    │
│ PDF/OCR/XML/ │ normalisation*   │                   │                    │
│ MT940/OFX/   │ matching*        │                   │                    │
│ CAMT.053     │ calculation*     │                   │                    │
├──────────────┴──────────────────┴───────────────────┴────────────────────┤
│ Repositories (app/repositories) — TenantRepository always filters org    │
├───────────────────────────────────────────────────────────────────────────┤
│ PostgreSQL (SQLAlchemy 2 + Alembic)       │ File storage abstraction*     │
│ append-only audit_logs (DB trigger)       │ local volume / S3-compatible  │
└───────────────────────────────────────────┴───────────────────────────────┘
                                            * = later phase
```

### Dependency rules

| Layer | May depend on | Must never depend on |
|---|---|---|
| `app/domain/*` (matching, calculation, normalisation — Phase 4/5) | Python stdlib, `decimal` | DB, HTTP, Claude, bank profiles |
| `app/imports/*` adapters (Phase 2/3) | parsing libraries, domain types | matching engine, Claude |
| `app/platform/services/*` | domain, repositories, adapters | FastAPI request objects |
| `app/ai/*` (Phase 6) | read-only DTOs of results | repositories that write financial data |
| `app/api/*` | services, schemas | ORM queries directly (except trivial lookups) |

Claude receives a read-only, minimised copy of results and returns text stored in `ai_analyses`. No code path lets AI output write to transactions, matches, adjustments, balances or approvals; Phase 6 adds a test that proves calculated figures are byte-identical with and without AI.

### Tenant isolation

1. Every tenant-owned table has `organisation_id` (FK, indexed).
2. The client sends `X-Organisation-ID`; `get_org_context` checks for an active membership and loads that role's permissions from the database.
3. Services receive an `OrgContext` and read through `TenantRepository`, which always adds `organisation_id = :ctx_org` and excludes soft-deleted rows.
4. Another tenant's row returns **404**, never 403, so its existence is not revealed.
5. Uniqueness (bank account number, GL account) is per organisation.
6. Tests cover read, update, delete, cross-tenant foreign keys, user management and audit visibility.

### Authentication

- bcrypt (cost 12; SHA-256 pre-hash so long passphrases are not truncated at 72 bytes).
- 15-minute JWT access token held only in browser memory; includes the session id.
- Server-side `user_sessions` row; the refresh token is an opaque random value, stored only as a SHA-256 hash and sent as an httpOnly `SameSite=Strict` cookie scoped to `/api/v1/auth`. It **rotates** on every refresh.
- Every request checks that the session has not been revoked, so logout takes effect immediately.
- Lockout after 5 failures for 15 minutes. Unknown users and wrong passwords get the same message and similar timing.
- Password reset: single-use hashed token with a 30-minute expiry. The request endpoint does not reveal whether an account exists. Completing a reset revokes all sessions.

### Roles (segregation of duties)

| Permission area | Finance Officer | Accountant | Finance Supervisor | Internal Auditor | Administrator |
|---|:-:|:-:|:-:|:-:|:-:|
| View org, accounts, reconciliations, reports | ✓ | ✓ | ✓ | ✓ | ✓ |
| Upload files, manage mappings | ✓ | ✓ | | | mappings |
| Run reconciliations, manage exceptions | ✓ | ✓ | exceptions | | |
| Review / confirm matches | | ✓ | ✓ | | |
| Reverse matches (with reason) | | | ✓ | | |
| Submit for review | ✓ | ✓ | | | |
| **Approve / reject** | | | **✓** | | |
| Audit trail | | | ✓ | ✓ | ✓ |
| Users, organisation, bank accounts, settings | | | view users | view users | ✓ |
| AI assistant | ✓ | ✓ | ✓ | ✓ | |

Roles and permissions are kept in the database (`roles`, `permissions`, `role_permissions`), seeded from `app/core/permissions.py`. Enforcement reads the database.

## 3. Data model

Phase 1 tables: `organisations`, `users`, `roles`, `permissions`, `role_permissions`, `user_organisations`, `user_sessions`, `password_reset_tokens`, `bank_accounts`, `cashbook_accounts`, `audit_logs`, `system_settings`.

Planned (from the specification): `import_profiles`, `bank_profiles`, `uploaded_files`, `import_batches`, `bank_transactions`, `cashbook_transactions`, `rejected_rows`, `reconciliations`, `reconciliation_runs` (immutable once complete; stores the configuration snapshot), `reconciliation_matches`, `match_evidence`, `exceptions`, `adjustments`, `investigation_notes`, `supporting_documents`, `approvals`, `ai_analyses`, `report_files`.

Conventions: UUID primary keys; `created_at` and `updated_at`; `deleted_at` soft delete on master data; money stored as `NUMERIC(20,2)` and handled as `Decimal` in Python and as strings in JSON; every schema change goes through an Alembic migration.

## 4. Implementation checklist

### Phase 1 — Foundation ✅
- [x] Repository structure, pinned dependencies, git
- [x] FastAPI app, configuration from environment, production guards
- [x] PostgreSQL schema and Alembic migration 0001 (tested up, down and up again)
- [x] Authentication: login, logout, refresh rotation, lockout, change password, reset workflow
- [x] RBAC (5 roles, 20 permissions) enforced on the backend
- [x] Organisation management, multi-tenant isolation
- [x] User management (add/invite, change role, deactivate, keep at least one admin)
- [x] Bank account and cashbook GL account management
- [x] Append-only audit log (database trigger)
- [x] Matching/precision settings with organisation overrides
- [x] Health checks (liveness and readiness)
- [x] Structured logging with secret redaction, security headers
- [x] Frontend shell: login, reset, navigation, dashboard, bank accounts, administration, audit trail, settings
- [x] Dockerfiles, compose (self-hosted + dev override), nginx
- [x] 55 backend + 19 frontend tests; browser smoke test

### Phase 2 — Import foundation
- [ ] Storage abstraction (local + S3-compatible), upload service with size, MIME and magic-byte checks, SHA-256 dedupe, original file retention
- [ ] Spreadsheet safety: no macro execution (`.xlsm` rejected or read data-only), formula-injection neutralisation on import and export
- [ ] Standard transaction model + `bank_transactions` / `cashbook_transactions` / `rejected_rows`
- [ ] Excel/CSV readers (encodings, delimiters, date formats, numeric conventions such as `1,234.50`, `(1,234.50)`, `1.234,50`, `CR/DR` suffixes)
- [ ] Cashbook import with debit/credit or signed-amount conventions; downloadable templates
- [ ] Mapping Studio: auto-suggest, preview, versioned reusable profiles, auto-apply on header fingerprint match
- [ ] Validation engine and validation report (errors, warnings, passed checks)

### Phase 3 — Bank statement support
- [ ] Adapter interface + registry + format detection with confidence
- [ ] PDF text (pdfplumber/PyMuPDF), OCR provider interface (Tesseract default), XML, MT940, OFX/QFX, CAMT.053, TXT fixed-width
- [ ] Versioned NCBA, KCB, Co-op, Equity profiles with synthetic fixtures, validation status documented as **unverified until real samples are tested**
- [ ] Running-balance reconciliation of extracted rows; uncertain extraction requires user confirmation

### Phase 4 — Reconciliation engine
- [ ] Direction normalisation (bank CR = cashbook DR = +inflow)
- [ ] Rule pipeline (exact ref+amount → amount+date → amount+description → reference similarity → tolerance → split → consolidated) with scores and evidence
- [ ] One-allocation guarantee, group matching limits, Exception classification, prior-period carry-forward

### Phase 5 — Financial reconciliation
- [ ] Decimal calculation engine (adjusted bank / adjusted cashbook), adjustments linked to evidence, double-application guard
- [ ] Workspace UI, submit → approve/reject workflow, immutable completed runs

### Phase 6 — Claude AI
- [ ] Provider interface, minimised payloads, structured outputs, timeouts and fallback; tests for "AI unavailable" and "AI cannot change results"

### Phase 7 — Reports
- [ ] 13-sheet Excel workbook, PDF statement, PDF exception report, schedules, report history

### Phase 8 — Production readiness
- [ ] Full scenario test matrix, security review, Docker image build and compose test, user guides, release checklist

## 5. Technical risks and dependencies

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | **No real bank statement samples** for NCBA, KCB, Co-op, Equity | Profiles may not parse real files | Synthetic fixtures + generic mapping fallback; profiles flagged `validation_status=unverified` until tested against legitimately obtained, anonymised samples. **Needs input from you.** |
| R2 | PDF layouts vary and change; scanned PDFs need OCR | Wrong or missing rows | Deterministic extraction + running-balance check + confidence scores + mandatory user confirmation; never Claude-based extraction |
| R3 | OCR engine choice (Tesseract vs. cloud OCR) affects data residency | Compliance | Pluggable provider; default local Tesseract so self-hosted deployments keep data on site |
| R4 | MT940 dialects (field 86 formats differ by bank) | Description/reference parsing | Bank-specific field-86 rules in the profile, not in the engine |
| R5 | Matching false positives on same-amount transactions | Wrong reconciliations | Description-only matches never auto-confirm; one-allocation constraint; human review of suggestions |
| R6 | Docker daemon unavailable in this build environment | Images not built here | Dockerfiles and compose validated statically; production entrypoint exercised without Docker; image build is a Phase 8 checklist item |
| R7 | Email delivery (SMTP) not configured | Reset links only logged in dev | `console` notifier now; SMTP adapter before go-live |
| R8 | Data protection (Kenya Data Protection Act 2019) for member data in narrations | Legal | Minimise data sent to Claude; configurable retention; self-hosted option; AI off by default |
| R9 | Very large statements (100k+ rows) | Performance | Batch inserts, indexed matching keys, background jobs (Phase 4 decision) |
