# Project status — SACCO AI Operations Hub

_Last updated: 2026-12-04_

## Completed phases
- **Phase 1 — Project Foundation** ✅ (v0.1.0)
- **Platform restructure: Operations Hub** ✅ (v0.2.0)
- **Phase 2 — Import Foundation** ✅ (v0.2.0)
- **Phase 3 — Bank Statement Support** ✅ (v0.3.0), with **unverified** bank profiles (see Known limitations)

## Current phase
- **Phase 4 — Reconciliation Engine** (next): operation runs + job runner, deterministic matching rules, scoring, group matching, exception classification, prior-period carry-forward

## Product decisions recorded (2026-12-04)
| Decision | Outcome |
|---|---|
| Bank statement samples | Not available. Profiles built from published standards and the specification, marked **unverified**, no invented layouts |
| Business Central export layout | Not available. Designed from Microsoft Learn documentation; flexible alias mapping and saved profiles |
| OCR | **Local Tesseract** is the default provider |
| Second agent | **Loan Repayment Reconciliation**, after Bank Reconciliation Release 1 |

## Implemented features
| Area | Status |
|---|---|
| Auth, RBAC, tenancy, organisations, users, audit, settings, health | Done, tested |
| Platform/agent architecture, agent registry, Operations Centre | Done, tested |
| Ingestion: storage, upload safety, CSV/TXT/XLSX/XLS, mapping, Mapping Studio, validation, row preservation | Done, tested |
| **Format detection** by content for every supported format | Done, tested |
| **MT940** parser (envelope, multi-message continuity, RC/RD reversals, `?NN` field 86) | Done, tested (synthetic) |
| **camt.053** parser (OPBD/PRCD/CLBD, booked entries only, pending reported) | Done, tested (synthetic) |
| **OFX/QFX** (SGML + XML) | Done, tested (synthetic) |
| **Record-based XML** (generic) and **fixed-width TXT** | Done, tested (synthetic) |
| **PDF text** layout engine (column positions, wrapped narration, repeated headings, not-imported lines kept) | Done, tested (synthetic) |
| **Scanned PDF OCR** with local Tesseract (noise cleaning, confidence, review flags) | Done, tested (synthetic scan) |
| **Extraction verified** rule: PDF/OCR accepted only when the balance proofs pass | Done, tested |
| **Bank profiles** NCBA/KCB/Co-op/Equity (unverified) + generic; detection, override, Bank Profiles page | Done, tested |
| **Business Central** cashbook: bank ledger and G/L exports, alternative account codes, reversals, trailing decimals | Done, tested (synthetic) |
| Frontend: statement source panel, profile selector, Bank Profiles page, GL alternative codes | Done, tested |

## Test status
| Suite | Result |
|---|---|
| Backend pytest (PostgreSQL 16, migrations 0001→0003 applied fresh) | **187 passed** |
| Frontend Vitest | **30 passed** |
| `tsc` + `vite build` | Passing |
| Browser walkthrough: Bank Profiles page; scanned PDF → OCR → mapping → validated; MT940 validated without mapping and accepted | Passing, no console errors |
| Migration 0003 upgrade/downgrade/upgrade | Passing |

Specification scenarios now also covered: **uncertain PDF extraction**, invalid and malformed files in every new format, XML entity attacks, bank and account mismatch, OCR provider disabled.

## Known limitations
1. **All four Kenyan bank profiles are unverified.** No real samples, and no web research (web search is not enabled for the account). They contain no bank-specific column layouts. The first file of each layout is mapped manually and then reused. BIC codes are unconfirmed. See docs/BANK_PROFILES.md §6.
2. **Business Central** mapping is based on Microsoft's documentation, not a customer export. Customised pages may need a one-time mapping.
3. OCR is tested on synthetic scans only. Real scan quality will vary; uncertain results are blocked by the balance checks.
4. Docker images not yet built in this environment (no Docker daemon). The Dockerfile now installs Tesseract.
5. SMTP email, S3 storage and the retention purge job are still pending (Phase 8).
6. No partial acceptance of imports with rejected rows (deliberate).

## Inputs that would improve accuracy (when available)
- Anonymised statements from NCBA, KCB, Co-op and Equity (any format) to verify and version the profiles.
- One Business Central bank ledger export (columns only) to confirm the mapping.

## Next implementation steps (Phase 4)
1. Platform `operation_runs` (immutable completed runs, configuration snapshot) and a PostgreSQL-backed job runner with progress.
2. Bank Reconciliation `reconciliations` + matching engine (pure Python, Decimal): exact reference + amount → amount + date tolerance → amount + description similarity (suggested only) → reference similarity → split and consolidated groups.
3. Match evidence, one-allocation guarantee, reversal with audit reason; exception classification and prior-period carry-forward.
