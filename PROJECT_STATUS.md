# Project status — SACCO AI Operations Hub

_Last updated: 2026-12-07_

## Completed phases
- **Phase 1 — Project Foundation** ✅ (v0.1.0)
- **Platform restructure: Operations Hub** ✅ (v0.2.0)
- **Phase 2 — Import Foundation** ✅ (v0.2.0)
- **Phase 3 — Bank Statement Support** ✅ (v0.3.0), with **unverified** bank profiles (see Known limitations)
- **Phase 4 — Reconciliation Engine** ✅ (v0.4.0)
- **Platform update v0.5** ✅ (v0.5.0): two roles with no approvals, Neon-ready database configuration, AI layer foundation (see docs/PLATFORM_UPDATE_v0.5.md)
- **Phase 5 — Financial Reconciliation** ✅ (v0.6.0)
- **Phase 6 — AI assistance** ✅ (v0.7.0)
- **Phase 7 — Reports and Business Central outputs** ✅ (v0.8.0)

## Current phase
- **Phase 8 — Production readiness** (next): full scenario test matrix, security review, Docker image build and compose test, S3-compatible storage, SMTP, user guides, release checklist

## Product decisions recorded (2026-12-07)
| Decision | Outcome |
|---|---|
| Roles and approvals | Two roles (Member, Administrator). No maker-checker or approval stages. Audit trail kept (D-057, D-058) |
| Database | Neon PostgreSQL as the shared development database; portable to self-hosted (D-059 to D-062) |
| Product focus | Replace Excel processes; outputs ready to import into Business Central; nothing posted automatically (D-069) |
| AI | Platform AI layer from now on; agents declare tasks; AI explains, never changes figures (D-063 to D-068) |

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
| **Two roles** (Member, Administrator); approvals removed; migration of existing users | Done, tested |
| **Neon-ready database** (URL normalisation, SSL, pooled hosts, migration URL, `check-database`, test-database guard) | Done, tested against local PostgreSQL with SSL, password authentication and channel binding; **live Neon not yet tested** |
| **AI layer** (provider interface, agent AI tasks, read-only context, id scrubbing, `ai_analyses`, switches) + "Explain with AI" for exceptions | Done, tested with a fake provider and a mocked Anthropic client; **no live Claude call made yet** |
| **Calculation engine** (adjusted balances, components, difference vs precision, period-end balances) | Done, tested (pure unit tests) |
| **Adjustments** (system proposals from exceptions, accept/reject/restore, manual with evidence, one per transaction, kept through re-runs) | Done, tested |
| **Supporting documents** (content-checked uploads, SHA-256, attachment downloads, removal with reason) | Done, tested |
| **Completion** (blockers, lock, snapshot, reopen with reason; no approval stage) | Done, tested |
| Frontend: Reconciliation tab, adjustments, documents, complete/reopen | Done, browser-tested |
| **AI assistance** (summary, management commentary, long-outstanding analysis, questions in conversations; engine figures beside every answer; amount checks; staleness; monthly token limit; usage report) | Done, tested with a fake provider and browser-tested with a stand-in provider; **no live Claude call made yet** |
| **Reports** (13-sheet workbook, PDF statement, PDF exception report; DRAFT marking; formula-injection protection) | Done, tested; PDFs checked visually; browser-tested with downloads opened |
| **Business Central general journal** (completed reconciliations, accepted cashbook adjustments, configurable columns, xlsx/csv, repeated-export warning; never posted) | Done, tested against Microsoft Learn's field and sign rules; **not tried in a customer's Business Central** |
| **Deliverables framework** (stored files with SHA-256, immutable history, checked downloads, audit, out-of-date marker) | Done, tested |
| CI (GitHub Actions) | Added; first runs on GitHub after you push (not run from here) |
| Frontend: Reconciliations list, workspace (inputs, run with progress, KPIs, Matches / Unmatched / Exceptions / History, evidence, exact-total manual matching), Exception Centre | Done, browser-tested |

## Test status
| Suite | Result |
|---|---|
| Backend pytest (PostgreSQL 16, migrations 0001→0008 applied fresh) | **298 passed** |
| Backend pytest over SSL + password authentication + channel binding (Neon-like local database) | **241 passed**; 13,253 SQL statements, 53 s |
| Frontend Vitest | **49 passed** |
| `tsc` + `vite build` | Passing |
| Browser walkthrough: Bank Profiles page; scanned PDF → OCR → mapping → validated; MT940 validated without mapping and accepted | Passing, no console errors |
| Migration 0003 upgrade/downgrade/upgrade | Passing |
| Migration 0004 upgrade/downgrade/upgrade; `alembic check` clean | Passing |
| Migration 0005 upgrade/downgrade/upgrade; `alembic check` clean | Passing |
| Migration 0006 upgrade/downgrade/upgrade; `alembic check` clean | Passing |
| Migration 0007 upgrade/downgrade/upgrade; `alembic check` clean | Passing |
| Migration 0008 upgrade/downgrade/upgrade; `alembic check` clean; immutability trigger refuses updates | Passing |
| Browser walkthrough v0.8: draft workbook (13 sheets) and PDFs downloaded and opened → complete → journal dialog → journal downloaded (4 lines on the sample month) → final statement without DRAFT → Reports page | Passing, no console errors |
| Browser walkthrough v0.7 (stand-in AI provider): summary beside engine figures → commentary → long-outstanding "nothing to analyse" → two-turn conversation → accept proposals → summary marked as changed → AI Assistant page → administrator sees AI usage | Passing; the only console entry is the expected 422 for "nothing to analyse" |
| Browser walkthrough v0.6: run → blockers → exception document → accept proposals → sample month balances at 1,550,052.50 → complete (locked) → reopen with reason → manual adjustment needs evidence | Passing, no console errors |
| Browser walkthrough v0.5: a Member runs a reconciliation and sees Reverse; "Explain with AI" with a stand-in provider; Administrator switches AI off in Settings | Passing, no console errors |
| Browser walkthrough Phase 4: import → new reconciliation → run → evidence → unmatched → exception note → re-run → history (read-only) → Exception Centre search | Passing, no console errors |

Specification scenarios now also covered: **uncertain PDF extraction**, invalid and malformed files in every new format, XML entity attacks, bank and account mismatch, OCR provider disabled.

Phase 4 scenarios covered: exact matches, deposit in transit, unpresented payment, bank charges, direct bank credits, duplicate bank and cashbook transactions, same amount with different references, amount mismatch, date mismatch, split, consolidated, prior-period outstanding items, incorrect debit/credit direction, reversal requires a reason (and is audited), organisation isolation, historical run immutability.

Phase 5 scenarios covered: **reconciliation difference** (blocks completion), calculation engine tested on its own, duplicate adjustment refused, evidence required, sign rules, period-end balances, completion lock and reopen, document safety (bad type, fake PDF, macros, path names), documents surviving re-runs, isolation, **AI cannot change the calculation**, source amounts unchanged.

Phase 6 scenarios covered: AI figures come from the engine; invented ids removed and invented amounts reported; earlier AI answers not used as a source of figures; staleness; question validation; conversations bound to one reconciliation; long-outstanding selection and setting; earlier periods from completion snapshots; monthly token limit; usage report (administrators only); **AI provider unavailable**; isolation; **no AI task can change transactions, matches, exceptions, adjustments or the calculation**.

Phase 7 scenarios covered: 13 sheets with the header on each; figures equal to the engine; schedules by classification; formula injection from user notes; PDF content, orientation and DRAFT marking; completed reports final; journal only when completed, option validation, signs, document numbers, categories, balancing-account warning, excluded items, CSV with BOM and all columns, repeated-export warning, prior-period items dated in the period, nothing to journal refused; history, out of date, immutable rows, tampered file refused, audit; isolation; AI commentary only while current.

v0.5 scenarios covered: two-role catalogue, any user can import, run, review and reverse; only administrators manage users, organisation and settings; migration of existing roles; Neon URL forms, pooled-host settings, `%` passwords, test-database guard; **AI provider unavailable**; **AI cannot change calculation results**; AI id scrubbing, minimisation, read-only context, organisation switch and isolation.

Lint: the new Phase 4, v0.5, Phase 5, Phase 6 and Phase 7 files pass `ruff check`. There are 79 earlier ruff findings (no project ruff configuration yet); they are cleaned up in Phase 8.

## Known limitations
1. **All four Kenyan bank profiles are unverified.** No real samples, and no web research (web search is not enabled for the account). They contain no bank-specific column layouts. The first file of each layout is mapped manually and then reused. BIC codes are unconfirmed. See docs/BANK_PROFILES.md §6.
2. **Business Central** mapping is based on Microsoft's documentation, not a customer export. Customised pages may need a one-time mapping.
3. OCR is tested on synthetic scans only. Real scan quality will vary; uncertain results are blocked by the balance checks.
4. Docker images not yet built in this environment (no Docker daemon). The Dockerfile now installs Tesseract.
5. SMTP email, S3 storage and the retention purge job are still pending (Phase 8).
6. No partial acceptance of imports with rejected rows (deliberate).
7. Adjustments explain the reconciliation but post nothing. The Business Central journal file is produced for a person to review and import; its layout follows Microsoft Learn but has not been tried in a customer's Business Central.
8. Classification word lists (charges, direct debits, credits) are generic English banking terms; tune them once real statements are available.
9. Group matching is bounded (max 5 items, 25 candidates by default); larger batches need a manual match.
10. Neon was not reachable from the build environment: the first live Neon connection and migration are yours to run (docs/NEON.md). Pooled-connection handling is unit-tested only (no PgBouncer available).
11. No live Claude call has been made; the Anthropic provider is tested against a mocked client, and the Phase 6 prompts have not yet been tried on the real model. Check data-protection obligations before enabling AI on real member data.
12. Running the full test suite against Neon is slow (est. 25–55 minutes); CI runs it instead.
13. PDFs use the standard PDF fonts: characters outside Western European text print as "?".

## Inputs that would improve accuracy (when available)
- Anonymised statements from NCBA, KCB, Co-op and Equity (any format) to verify and version the profiles.
- One Business Central bank ledger export (columns only) to confirm the mapping.

## Next implementation steps (Phase 8)
1. Full scenario test matrix and a security review (dependency audit, headers, rate limits, upload limits).
2. Docker image build and compose test; S3-compatible storage adapter; SMTP for password resets.
3. Retention purge job for source files; user guides; release checklist.
4. Clean up the 79 earlier lint findings and add a project ruff configuration.
