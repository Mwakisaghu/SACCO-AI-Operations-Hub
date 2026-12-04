# Changelog

All notable changes are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/), versioning: SemVer.

## [0.2.0] — 2026-12-04 — SACCO AI Operations Hub restructure + Phase 2: Import foundation

### Changed
- The product is now the **SACCO AI Operations Hub**; Bank Reconciliation is its first agent.
- Repository: project moved from `sacco-bank-recon/` to the root; PRDs moved to `docs/product/`.
- Backend split into `app/platform` (shared services) and `app/agents/bank_reconciliation`.
- Permissions and settings namespaced per agent (`bank_reconciliation.*`); existing organisation overrides migrated.
- Bank account APIs moved to `/api/v1/agents/bank-reconciliation/…`.
- Frontend: hub navigation (Dashboard, Operations Centre, agent sections, Platform services), grouped settings.

### Added
- Agent contract (`AgentManifest`), code-based registry, per-organisation enablement (`organisation_agents`), Operations Centre API and page, agent admin panel.
- Platform ingestion: local storage, upload safety (content detection, size limit, macro and zip-bomb rejection), CSV/TXT/XLSX/XLS readers with header detection, Decimal amount and date parsers, mapping suggestions, versioned mapping profiles (Mapping Studio), validation reports, row-level preservation (`uploaded_files`, `import_profiles`, `import_batches`, `import_rows`).
- Bank Reconciliation imports: bank statements and cashbook extracts with direction normalisation, period/currency/reference/account checks, opening, running and closing balance proofs, duplicate-file and overlap detection, GL account filtering; `bank_statements`, `cashbook_extracts`, `bank_transactions`, `cashbook_transactions`; Excel and CSV templates; Import Centre and import review UI.
- Synthetic sample statement and cashbook in `samples/`.
- docs: ARCHITECTURE (hub architecture and Phase 1 review), ROADMAP, decisions D-017 to D-031.
- Migration `0002`.

### Fixed
- Bank account creation without an opening balance was rejected.
- A statement could be imported against the wrong bank account with only a warning.
- Dashboard showed stale data after an import was accepted.

## [0.1.0] — 2026-12-04 — Phase 1: Foundation

### Added
- FastAPI backend with environment configuration and production safety guards (strong secret, secure cookies).
- PostgreSQL schema via Alembic migration `0001`: organisations, users, roles, permissions, role_permissions, user_organisations, user_sessions, password_reset_tokens, bank_accounts, cashbook_accounts, audit_logs, system_settings.
- Authentication: bcrypt hashing, 15-minute access tokens, server-side sessions with rotating httpOnly refresh cookie, immediate logout revocation, account lockout, change password, self-service and admin-initiated password reset.
- Role-based access control: Finance Officer, Accountant, Finance Supervisor, Internal Auditor, Administrator; 20 permissions; backend enforcement with segregation of duties.
- Multi-organisation tenancy with strict isolation (tenant-scoped repositories, 404 on cross-tenant access).
- Organisation profile and reporting configuration; user management (add/invite, role change, deactivate, last-administrator guard).
- Bank account and cashbook GL account management with Decimal opening balances and soft delete with reason.
- Append-only audit trail enforced by a database trigger; audit API with filters.
- Matching and precision settings with organisation overrides.
- Health endpoints (`/health/live`, `/health/ready`), request IDs, security headers, structured logging with secret redaction.
- CLI: `sync-reference-data`, `bootstrap`, `seed-sample` (labelled sample data; blocked in production).
- React frontend: sign-in, forgot/reset password, permission-aware navigation (11 sections), dashboard, bank accounts, administration, audit trail, settings, sample-data banner, responsive layout.
- Dockerfiles (non-root), nginx reverse proxy with CSP, Docker Compose (self-hosted) and dev override, `.env.example`.
- Tests: 55 backend (PostgreSQL), 19 frontend, plus a browser smoke test.
