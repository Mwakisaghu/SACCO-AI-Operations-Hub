# Project status — SACCO AI Operations Hub

_Last updated: 2026-12-06_

## Completed phases
- **Phase 1 — Project Foundation** ✅ (v0.1.0)
- **Platform restructure: Operations Hub** ✅ (v0.2.0)
- **Phase 2 — Import Foundation** ✅ (v0.2.0)
- **Phase 3 — Bank Statement Support** ✅ (v0.3.0), with **unverified** bank profiles (see Known limitations)
- **Phase 4 — Reconciliation Engine** ✅ (v0.4.0)

## Current phase
- **Phase 5 — Financial Reconciliation** (next): Decimal calculation engine (adjusted bank and cashbook balances), adjustments linked to evidence, supporting-document attachments, submit / approve / reject workflow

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
| **Matching engine** R1–R7 (exact ref/amount incl. cheque core numbers, amount tolerance, amount + date, amount + description, similar reference, split, consolidated), scoring, evidence, one allocation, deterministic | Done, tested (pure unit tests) |
| **Exception classification** C1–C9, long-outstanding flag, manual-only bank/cashbook errors | Done, tested |
| **Operation runs + job runner** (immutable finished runs via DB trigger; background / worker / inline; stale recovery) | Done, tested |
| **Reconciliations**: runs with history, carry-forward of open items, review (confirm / reject / reverse / manual match) carried into later runs | Done, tested |
| **Exception Centre**: filters, search, reclassify, resolve, reopen, notes (survive re-runs) | Done, tested |
| Frontend: Reconciliations list, workspace (inputs, run with progress, KPIs, Matches / Unmatched / Exceptions / History, evidence, exact-total manual matching), Exception Centre | Done, browser-tested |

## Test status
| Suite | Result |
|---|---|
| Backend pytest (PostgreSQL 16, migrations 0001→0004 applied fresh) | **223 passed** |
| Frontend Vitest | **34 passed** |
| `tsc` + `vite build` | Passing |
| Browser walkthrough: Bank Profiles page; scanned PDF → OCR → mapping → validated; MT940 validated without mapping and accepted | Passing, no console errors |
| Migration 0003 upgrade/downgrade/upgrade | Passing |
| Migration 0004 upgrade/downgrade/upgrade; `alembic check` clean | Passing |
| Browser walkthrough Phase 4: import → new reconciliation → run → evidence → unmatched → exception note → re-run → history (read-only) → Exception Centre search | Passing, no console errors |

Specification scenarios now also covered: **uncertain PDF extraction**, invalid and malformed files in every new format, XML entity attacks, bank and account mismatch, OCR provider disabled.

Phase 4 scenarios covered: exact matches, deposit in transit, unpresented payment, bank charges, direct bank credits, duplicate bank and cashbook transactions, same amount with different references, amount mismatch, date mismatch, split, consolidated, prior-period outstanding items, incorrect debit/credit direction, unauthorised reversal, organisation isolation, historical run immutability.

Lint: the new Phase 4 files pass `ruff check`. There are 72 earlier ruff findings (no project ruff configuration yet); they are cleaned up in Phase 8.

## Known limitations
1. **All four Kenyan bank profiles are unverified.** No real samples, and no web research (web search is not enabled for the account). They contain no bank-specific column layouts. The first file of each layout is mapped manually and then reused. BIC codes are unconfirmed. See docs/BANK_PROFILES.md §6.
2. **Business Central** mapping is based on Microsoft's documentation, not a customer export. Customised pages may need a one-time mapping.
3. OCR is tested on synthetic scans only. Real scan quality will vary; uncertain results are blocked by the balance checks.
4. Docker images not yet built in this environment (no Docker daemon). The Dockerfile now installs Tesseract.
5. SMTP email, S3 storage and the retention purge job are still pending (Phase 8).
6. No partial acceptance of imports with rejected rows (deliberate).
7. Phase 4 shows open exception values, not adjusted balances; the reconciliation calculation and approval arrive in Phase 5. Exception evidence attachments also arrive in Phase 5.
8. Classification word lists (charges, direct debits, credits) are generic English banking terms; tune them once real statements are available.
9. Group matching is bounded (max 5 items, 25 candidates by default); larger batches need a manual match.

## Inputs that would improve accuracy (when available)
- Anonymised statements from NCBA, KCB, Co-op and Equity (any format) to verify and version the profiles.
- One Business Central bank ledger export (columns only) to confirm the mapping.

## Next implementation steps (Phase 5)
1. Calculation engine (pure, Decimal): adjusted bank balance (statement closing + deposits in transit − unpresented payments ± bank errors) and adjusted cashbook balance (cashbook closing + unrecorded credits − unrecorded debits ± cashbook corrections), each component listed, remaining difference against `balance_precision`.
2. Adjustments linked to exceptions and evidence; no duplicate application; no journal posting.
3. Supporting-document attachments on exceptions and adjustments.
4. Submit → approve/reject workflow with segregation of duties (preparer ≠ approver); approved reconciliations lock.
