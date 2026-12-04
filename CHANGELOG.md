# Changelog

All notable changes are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/), versioning: SemVer.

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
