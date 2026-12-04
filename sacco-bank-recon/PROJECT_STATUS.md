# Project status

_Last updated: 2026-12-04_

## Completed phases
- **Phase 1 — Project Foundation** ✅ (v0.1.0)

## Current phase
- **Phase 2 — Import Foundation** (next)

## Implemented features
| Area | Status |
|---|---|
| Project structure, pinned dependencies, git | Done |
| PostgreSQL + Alembic (migration 0001, reversible) | Done, tested |
| Authentication (login/logout/refresh rotation/lockout/reset/change password) | Done, tested |
| RBAC: 5 roles, 20 permissions, backend-enforced | Done, tested |
| Organisation management + multi-tenant isolation | Done, tested |
| User management | Done, tested |
| Bank accounts + cashbook GL accounts | Done, tested |
| Append-only audit trail (DB trigger) | Done, tested |
| Settings (global defaults + org overrides) | Done, tested |
| Health checks, structured logging, security headers | Done, tested |
| Frontend: auth pages, shell, dashboard, bank accounts, admin, audit, settings | Done, tested |
| Docker images + Compose | Written and statically validated; **image build not yet run** (see known issues) |

Navigation entries for Reconciliations, Import Centre, Mapping Studio, Exception Centre, Reports and AI Assistant show a labelled "Planned for Phase N" page. They perform no actions.

## Test status
| Suite | Result |
|---|---|
| Backend pytest (PostgreSQL 16, migrations applied fresh) | **55 passed** |
| Frontend Vitest | **19 passed** |
| `tsc` typecheck + `vite build` | Passing |
| Browser smoke test (admin and auditor flows, mobile viewport) | Passing |
| Production entrypoint on a fresh DB (migrate → seed reference data → serve) | Passing |
| `docker compose config` (base + dev) | Valid |

Specification test scenarios covered so far: **Unauthorised approval** (role catalogue: only Finance Supervisor holds `reconciliation.approve`; endpoint test follows in Phase 5) and **Organisation data isolation**. The remaining scenarios belong to Phases 2–6.

## Known issues
1. **Docker images not built in the build environment** (no Docker daemon). Run `docker compose up --build` on a Docker host and record the result. This is a Phase 8 release-checklist item.
2. **Password-reset email** uses the `console` notifier (link logged in development; only the event logged in production). An SMTP adapter is needed before go-live.
3. The frontend JavaScript bundle is 548 kB minified (169 kB gzipped), which triggers a Vite size warning. Route-level code splitting is planned for Phase 5, when the workspace grows.
4. The specification's `user_organisations` table holds one role per membership. Multiple roles per user per organisation are not supported, by design (segregation of duties).

## Outstanding tasks (next)
1. Storage abstraction (local + S3-compatible) and secure upload service (size, MIME, magic bytes, hash, retention).
2. Standard transaction model and tables, plus rejected-row preservation.
3. Excel/CSV readers handling Kenyan numeric and date conventions; spreadsheet macro and formula-injection protection.
4. Cashbook import + downloadable Excel/CSV templates.
5. Mapping Studio (backend profiles + UI) with versioning and automatic reuse.
6. Validation engine + validation report.

## Inputs needed from you
- **Representative bank statement samples** (anonymised or synthetic copies in the real layouts) for NCBA, KCB, Co-operative Bank and Equity Bank, in whichever formats you receive (Excel/CSV/PDF/MT940/XML). Without them the profiles will be built from documentation and marked *unverified*.
- A **sample Business Central bank ledger / cashbook export** (column layout only; synthetic values are fine) to shape the default cashbook template.
- Preferred **OCR approach**: local Tesseract (keeps data on-site; default) or a cloud OCR service.

## Next implementation steps
Start Phase 2 with the storage and upload service, then the transaction model and Excel/CSV readers, then the Mapping Studio and validation engine, with tests written alongside each.
