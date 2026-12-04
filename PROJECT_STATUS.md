# Project status — SACCO AI Operations Hub

_Last updated: 2026-12-04_

## Completed phases
- **Phase 1 — Project Foundation** ✅ (v0.1.0)
- **Platform restructure: Operations Hub** ✅ (v0.2.0): platform/agent split, agent registry, Operations Centre
- **Phase 2 — Import Foundation** ✅ (v0.2.0)

## Current phase
- **Phase 3 — Bank Statement Support** (next): PDF/OCR/MT940/CAMT/OFX/XML readers and NCBA, KCB, Co-op and Equity profiles

## Implemented features
| Area | Status |
|---|---|
| Auth, sessions, RBAC, tenancy, organisations, users, audit, health | Done, tested (Phase 1) |
| Platform/agent architecture: `app/platform`, `app/agents/bank_reconciliation`, manifests, registry | Done, tested |
| Agent-namespaced permissions and settings; per-organisation agent enablement; Operations Centre API + UI | Done, tested |
| Storage abstraction (local), upload safety (magic bytes, extension agreement, size limit, macro and zip-bomb rejection) | Done, tested |
| Readers: CSV/TXT (encoding + delimiter detection), XLSX, XLS; header detection; preamble capture | Done, tested |
| Decimal amount parsing (separators, brackets, trailing minus, CR/DR, currency prefixes, comma decimals) and date parsing | Done, tested |
| Standard transaction model: `bank_transactions`, `cashbook_transactions` (source file, row, original + normalised values, signed amount) | Done, tested |
| Cashbook import (debit/credit, signed, or indicator layouts; GL account filtering) with Excel and CSV templates | Done, tested |
| Mapping Studio: suggestions, header fingerprints, versioned reusable profiles, auto-apply, retire/restore | Done, tested |
| Validation engine and report: required fields, dates, amounts, direction, incomplete and duplicate rows, formula text, currency, period, references, account number, duplicate file, overlap, opening/running/closing balances | Done, tested |
| Rejected and skipped rows preserved with reasons; original file downloadable byte-for-byte | Done, tested |
| Frontend: hub shell, Operations Centre, Import Centre, import review (mapping, report, row explorer), Mapping Studio, agent admin, grouped settings | Done, tested |
| Docker images + Compose | Written and statically validated; **image build not yet run** (no Docker daemon here) |

Reconciliations, Exception Centre, Reports and AI Assistant under Bank Reconciliation show a labelled "Planned for Phase N" page with no actions.

## Test status
| Suite | Result |
|---|---|
| Backend pytest (PostgreSQL 16, migrations 0001→0002 applied fresh) | **151 passed** |
| Frontend Vitest | **28 passed** |
| `tsc` typecheck + `vite build` | Passing |
| Browser walkthrough: accountant uploads, maps, validates and accepts a statement and a cashbook; duplicate re-upload blocked; Mapping Studio; dashboard | Passing, no console errors |
| Migration 0002 on a database with Phase 1 data (upgrade, downgrade, upgrade) | Passing |

Specification scenarios now covered: invalid opening balance, invalid statement period, incorrect debit/credit direction, invalid file formats, malformed files, duplicate source rows, organisation data isolation, unauthorised access (role catalogue: only Finance Supervisors hold `bank_reconciliation.approve`; the endpoint test follows in Phase 5). The matching, calculation, AI and PDF scenarios belong to Phases 3–6.

### Bugs found and fixed during Phase 2
- Creating a bank account without an opening balance failed (integer default rejected). Fixed with a regression test.
- The upload form pre-selected the first account, so a statement could be filed against the wrong account with only a warning. There is now no default account, and a header showing a different account number is a blocking error.
- The dashboard showed stale statement data after accepting an import. Fixed with cache invalidation.

## Known issues
1. **Docker images not built in this environment.** Run `docker compose up --build` on a Docker host (release checklist).
2. **Password-reset email** uses the console notifier. SMTP is needed before go-live.
3. **S3-compatible storage** not yet implemented. Use a persistent volume for `STORAGE_PATH`.
4. **No partial acceptance:** one rejected row blocks the whole import (deliberate, D-025). Users fix the file or mapping and validate again.
5. **Retention purge job** not yet implemented. `retention_until` is recorded on every upload.
6. Frontend bundle is 595 kB minified (181 kB gzipped). Route-level code splitting is planned for Phase 5.
7. Files with formulas but no cached values read as empty cells (formulas are never evaluated by design). Required-field checks catch this.

## Inputs needed from you
- **Representative bank statement samples** (anonymised or synthetic copies of the real layouts) for NCBA, KCB, Co-operative Bank and Equity, in each format you receive. Without them, Phase 3 profiles will be marked *unverified*.
- A **Business Central bank ledger export layout** (columns only) to confirm the cashbook template and aliases.
- **OCR choice:** local Tesseract (default, data stays on site) or a cloud OCR service.
- **Second agent:** confirm the order of future agents (Loan Repayment Reconciliation is proposed as the second).

## Next implementation steps
1. Phase 3: platform readers for PDF text (pdfplumber/PyMuPDF), OCR provider interface, MT940, CAMT.053, OFX/QFX and XML, all producing the same RawTable/row model.
2. `bank_profiles` with versioned NCBA, KCB, Co-op and Equity profiles, synthetic fixtures and a documented validation status.
3. Profile auto-detection with confidence. Uncertain extraction goes to the Mapping Studio.
