# Changelog

All notable changes are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/), versioning: SemVer.

## [1.2.0-rc.1] — 2026-12-09 — Release 3: Financial Analyst agent

### Added
- **Financial Analyst agent** (`financial_analyst`, enabled for existing organisations by migration 0012): Claude
  performs financial performance analysis, budget vs actual, cash flow forecasting, three-statement modelling, SACCO
  financial health, risk analysis and management reports / board packs from the organisation's data
  (docs/agents/FINANCIAL_ANALYST.md):
  - global instructions (`backend/financial-analyst/instructions/FINANCIAL_ANALYST.md`) and seven skills, each a
    `SKILL.md`, selected per request by quick action or keywords; SHA-256 of every file recorded on each run
  - Financial Data Provider: Financial Reporting's accepted imports read-only (fixed, organisation-scoped queries in a
    read-only transaction) plus the analyst's own uploads; loan data aggregated without loan or member numbers
  - Claude tool conversation with read-only data tools and a structured `submit_analysis` result
  - integrity checks (traceability, arithmetic, statement links, no balancing figures, completeness) with one
    revision round; issues shown in the app and in reports
  - scheduled analyses: once, daily, weekly, monthly; period rules; duplicate prevention; catch-up after downtime;
    skip or monitoring update when data is unchanged; retries after provider failures; execution history
  - web app: workspace with quick actions and live execution stages, results, three-statement workspace (seven
    tabs, editable assumptions and re-run), history with compare, schedules, data and uploads, settings
  - Anthropic settings: organisation API key encrypted at rest and never sent to the browser, model choice, on/off,
    connection test, usage
  - Excel workbook (up to 14 sheets) and PDF report, stored with checksums
  - **Instructions page**: view the global instructions and skills; administrators edit them in the app (checked
    before saving, change note, versions with history, compare with built-in, restore, reset, new skills, selection
    preview). Edits are per organisation (migration 0013, append-only); the shipped files stay the defaults
- Platform: tool conversations in the AI provider (D-111); platform scheduler with `run-scheduler` and a `scheduler`
  Compose service (D-112); `AIService.availability_for_agent`.

### Changed
- Hub version 1.2.0-rc.1. `financial_analyst.configure` is administrator-only (D-115).

### Integration
- The separate Financial Analyst agent is available alongside the Financial Reporting analyst.

### Financial Reporting analyst (Release 2.1)

#### Added
- **Financial analyst** in the Financial Reporting agent (agent version 1.1.0-rc.1, migration 0011; see `docs/agents/FINANCIAL_ANALYST.md`):
  - deterministic indicators with configurable definitions (ROA, ROE, net interest margin, yield, cost of funds, operating expense ratio, cost to income, loan to deposit, liquidity, institutional capital, PAR 30/90, NPL, provision coverage)
  - budget against actual with contributing accounts, year to date against an annual budget, year-end projection and balance-sheet budget
  - rule-based observations with evidence and configurable thresholds
  - integrated three-statement forecasts (monthly, quarterly, annual) prepared by the reporting engine from balanced postings; base, optimistic, pessimistic and management-defined scenarios; immutable versions; integrity checks per period
  - continuous monitoring: daily, weekly or monthly schedules, automatic analysis of new data, observation tracking (new, continuing, worsened, improved, resolved), `no_new_data` checks, optional email alerts
  - Claude analyst conversation with ten read-only tools; AI commentary on analyses (editable, labelled); forecast explanations
  - nine PDF management reports and two Excel workbooks (analysis, three-statement model)
  - web app: Financial Intelligence dashboard, Financial Analyst, Forecasts & Scenarios, Monitoring, analysis pages
- **Platform**: tool calling for AI tasks (`AITool`, `AI_MAX_TOOL_CALLS`); a scheduler with agent `periodic` hooks (`run-scheduler`; `run-worker` ticks it); `run-financial-analysis` command; `scheduler` Compose service.

#### Changed
- `RunService.plan()` gathers a run's inputs and fingerprint without saving (used to reuse identical runs); `create()` unchanged in behaviour.
- A failing AI tool is returned to the model as an error, never raised.
- Hub version 1.2.0-rc.1.
## [1.1.0-rc.1] — 2026-12-08 — Release 2: Financial Reporting agent

### Added
- **Financial Reporting agent** (`financial_reporting`, enabled for existing organisations by migration 0010):
  - imports: chart of accounts, trial balance (actual, comparative, opening balances or budget), G/L entries (with earlier entries or an opening dataset), fixed asset register, loan portfolio (no member names), account mappings; Excel and CSV; downloadable templates
  - account mapping with effective dates, rule-based suggestions with confidence, bulk confirmation, CSV export
  - versioned, validated reporting template; built-in SACCO IFRS-style default; loan classification and indicators marked unverified
  - Decimal engine: trial balance, statements of financial position, comprehensive income, cash flows (indirect) and changes in equity, 14 supporting schedules, comparatives, budget variance, year to date, indicators, segment analysis, dimension filters
  - 17 kinds of validation exception with amounts, source rows and investigation steps; review notes; immutable runs with input fingerprints; drill-down from any figure to the imported rows
  - Excel reporting pack (12 sheets) and seven PDF reports; PRELIMINARY marking; checksums
  - AI tasks: performance summary, significant movements, data quality review, draft management commentary, questions; editable commentary labelled by origin
  - web app: dashboard with trends, data imports, account mapping, reporting runs and workspace, validation centre, reports, template
- Synthetic sample files in `samples/financial_reporting/` (`python -m tests.make_fr_samples`).
- `DELETE` support in the web app's API client.

### Changed
- Every agent's web routes are mounted at `/agents/<slug>` (the shared `agents/:slug` pattern only reached the first agent).
- PDF, Excel-cell and import-template helpers moved to the platform; the bank agent uses them unchanged.
- The AI guardrail message about removed references no longer says "transaction".
- Hub version 1.1.0-rc.1.

## [1.0.0-rc.1] — 2026-12-07 — Phase 8: Production readiness (Release 1 candidate)

### Added
- **S3-compatible storage** (`STORAGE_BACKEND=s3`): AWS S3, MinIO, Wasabi, Cloudflare R2, Ceph; server-side encryption on by default; `check-storage` command; storage in `/health/ready`.
- **Email for password resets** over SMTP (STARTTLS, TLS or a local relay; optional private CA); HTML and text email; `send-test-email` command.
- **Retention purge** of stored source files past each organisation's retention period (`purge-retention`, with `--dry-run`), run daily by a new `maintenance` Compose service; audited; import pages show when an original was deleted (HTTP 410 for the file).
- **Rate limit** on sign-in and password-reset requests per address (`AUTH_RATE_LIMIT_PER_MINUTE`, default 20).
- **Documentation:** user guide, administrator guide (DEPLOYMENT.md rewritten), security review, scenario test matrix, release checklist.
- **CI:** lint, Python and npm dependency audits, and a Docker job that builds both images and starts the Compose stack.
- Test for the specification's "unauthorised approval" scenario with a reduced role.

### Changed
- Reset links put the token after `#` (old links still work); nginx no longer logs query strings.
- Security headers on every web response (they were missing on `/assets/`), plus HSTS, Permissions-Policy, and a strict CSP on API responses.
- Containers: `no-new-privileges`; dropped capabilities; configurable trusted proxies (`FORWARDED_ALLOW_IPS`); base images as build arguments; the Dockerfile syntax directive removed (builds work behind registry mirrors).
- Backup and restore commands rewritten and tested end to end (no extra images; run inside the containers).
- "Period end in the future" now ignores the server's time zone.
- Lint: a ruff configuration (pinned ruff 0.16.9) and all 79 earlier findings fixed.
- Migration `0009` adds `uploaded_files.purged_at`.
- Dependencies: `boto3==1.44.19`; development: `moto[s3]`, `aiosmtpd`, `pip-audit`, `ruff`, `PyYAML`.

## [0.8.0] — 2026-12-07 — Phase 7: Reports and Business Central outputs

### Added
- **Excel reconciliation workbook**, 13 sheets (01_Summary … 13_Audit_Log), each with the standard header (organisation, bank, account, currency, period, preparation date, run ID, preparation status, review and approval status). Amounts are numbers; dates are dates; text is protected against formula injection.
- **PDF reconciliation statement**: bank and cashbook sides with every reconciling item, the difference, blockers, a summary, optional AI commentary (labelled) and a paper sign-off block using the organisation's preparer and reviewer titles. Page x of y and run ID on every page.
- **PDF exception report** (landscape): open items by classification with counts and totals, then each group with ages, flags, adjustments and the latest note; resolved items last.
- **Business Central general journal** (Excel with a Read me sheet, or CSV) for accepted bank charges, direct debits, direct credits and cashbook corrections; completed reconciliations only; configurable columns, document numbers, balancing accounts and posting dates; repeated exports warned. **Never posted.**
- **Deliverables framework**: every file stored with its SHA-256, immutable history, checksum re-checked on download, generation and downloads audited, "out of date" marker.
- Reports for drafts are marked DRAFT in the file name, every sheet and every PDF page.
- UI: a **Reports** tab in the reconciliation workspace and a working **Reports** page (generate, journal dialog, history across the organisation).
- API: `POST/GET /reconciliations/{id}/reports`, `GET /reconciliations/{id}/reports/journal-defaults`, `GET /reports`, `GET /reports/{id}/download`.
- Migration `0008` adds `generated_reports` with an immutability trigger.
- Dependency: `reportlab==5.0.1` (pure Python).

## [0.7.0] — 2026-12-07 — Phase 6: AI assistance

### Added
- **AI assistance for a whole reconciliation** (new "AI assistance" tab in the workspace, and the **AI Assistant** page):
  - **Summary:** where the reconciliation stands, open issues by priority, next steps, evidence still needed
  - **Management commentary:** formal paragraphs for management or the board, risks and actions, with a "Copy text" button
  - **Long-outstanding items:** each item older than the threshold or carried from an earlier period, with an assessment, a likely cause (marked as not verified), a recommended action and a priority
  - **Ask a question:** conversations about one reconciliation, with earlier turns as context, suggested follow-up questions, and a clear flag when the data cannot answer
  - The engine's figures (statement closing, adjusted balances, difference) are always shown beside the AI, labelled "not from the AI"
- **Guardrails:**
  - amounts in an answer that are not in the reconciliation data are reported in a warning
  - text in descriptions, notes and questions is treated as data (prompt-injection rule)
  - answers are marked when the reconciliation has changed since they were written
  - nothing to analyse means no AI call
- **AI usage** under Administration: requests, failures and tokens by month, task and person; new organisation setting `ai.monthly_token_limit`.
- API: `question` and `thread_id` on `POST /api/v1/ai/tasks/{agent}/{task}`; `task`, `thread_id` and `limit` filters and a `stale` flag on `GET /api/v1/ai/analyses`; new `GET /api/v1/ai/threads` and `GET /api/v1/ai/usage`.
- Migration `0007` adds `question`, `thread_id` and `subject_fingerprint` to `ai_analyses`, with two indexes. Additive only.

### Changed
- The exception "Explain with AI" panel also shows when the item has changed since the explanation.

## [0.6.0] — 2026-12-07 — Phase 5: Financial reconciliation

### Added
- **Calculation engine** (pure, Decimal):
  - adjusted bank balance (statement closing + deposits in transit − unpresented payments ± bank errors)
  - adjusted cashbook balance (cashbook closing + unrecorded bank credits − unrecorded bank debits ± cashbook corrections)
  - each component shown with its items, and the remaining difference checked against `balance_precision`
  - statement and cashbook balances taken back to the period end when a source runs past it
- **Adjustments:**
  - proposed automatically from classified exceptions; unknown items are never assumed to be timing differences
  - accept (singly or all), reject with a reason, restore
  - manual adjustments, such as bank errors and cashbook corrections, need a linked transaction or a document
  - one active adjustment per transaction, enforced in the database
  - decisions survive re-runs
- **Supporting documents:** PDF, images, XLSX, DOCX, CSV and TXT, checked by content (macro and zip-bomb protection), with a SHA-256 hash checked on download. They attach to exceptions (surviving re-runs) and to adjustments, and are removed only with a reason.
- **Completion:**
  - any user marks a reconciliation complete once it balances and nothing awaits review
  - the reconciliation is then locked, with the calculation snapshot stored
  - reopening needs a reason, and both actions are audited
  - no approval stage (D-058, confirmed)
- **UI:**
  - a new **Reconciliation** tab: the bank and cashbook columns, the difference, what still blocks completion, unexplained items, adjustments with actions, the record-adjustment dialog, and completion history
  - documents in the exception dialog
  - the "Completed" status
- Migration `0006` adds `adjustments`, `supporting_documents` and `reconciliation_completions`, and the permissions `adjustment.manage` and `complete`.
- Python version check: the backend stops with a clear message outside 3.12–3.14.
- Docs: Phase 5 section in RECONCILIATION_ENGINE.md; decisions D-072 to D-081.

## [0.5.0] — 2026-12-07 — Platform update: simplified access, Neon, AI foundation

### Changed
- **Two roles: Member and Administrator.**
  - Members can do all operational work, including reversing matches. A reason is still required.
  - Administrators can also manage users, the organisation, agents and settings.
  - Migration `0005` moves existing Finance Officers, Accountants, Finance Supervisors and Internal Auditors to Member.
- **No approval stages.** The unused `submit` and `approve` permissions are removed. The audit trail still records who did what and when.
- **Database configuration works with Neon:**
  - URLs are accepted exactly as Neon shows them.
  - SSL and channel binding pass through to the driver.
  - Pooled hosts are handled.
  - `MIGRATION_DATABASE_URL` sets a separate URL for Alembic.
  - Passwords containing `%` work.
  - `.env` is read from the repository root and from `backend/`.
- Sample users are now `officer@` and `accountant@` (Members) and `admin@` (Administrator).
- `AI_MODEL` replaces `ANTHROPIC_MODEL`; the old name still works.
- Settings page: on/off settings use a switch, and the Phase 4 settings now have labels.

### Added
- **AI layer:**
  - a provider interface, with Anthropic and disabled providers
  - AI tasks that agents declare (`AgentManifest.ai_tasks`)
  - context builders that run in a read-only transaction
  - structured answers that separate facts from hypotheses
  - cited ids checked against the data sent
  - every request and answer stored in `ai_analyses`, with an audit entry
  - a server switch (`AI_ENABLED`) and an organisation switch (`ai.enabled`)
  - API: `/api/v1/ai/status`, `/api/v1/ai/tasks/{agent}/{task}` and `/api/v1/ai/analyses`
- **Bank Reconciliation: "Explain with AI"** in the exception dialog. This is the first AI task.
- `python -m app.cli check-database` reports the connection, SSL, server version and migration state. It never prints the password.
- The test suite refuses a database whose name doesn't contain "test", or that is the same as `DATABASE_URL`.
- `backend/.env.example` for development against Neon.
- **GitHub Actions CI:** backend tests on a disposable PostgreSQL, plus frontend tests and build.
- Frontend `engines`, `.nvmrc` and `engine-strict`: an unsupported Node version now fails immediately with a clear message.
- Docs: `PLATFORM_UPDATE_v0.5.md`, `AI_INTEGRATION.md`, `NEON.md`; decisions D-057 to D-071. D-009 is superseded.

### Fixed
- Alembic failed on database URLs containing `%`, such as URL-encoded passwords.

## [0.4.0] — 2026-12-06 — Phase 4: Reconciliation engine

### Added
- **Deterministic matching engine** (pure Python, Decimal): exact reference and amount (with cheque core numbers), reference with amount tolerance, exact amount and compatible date, amount and similar description (suggested only), similar reference, **split** and **consolidated** group matches; scores, amount/date differences, reference and description comparisons and evidence on every match; one allocation per transaction; deterministic under any input order.
- **Exception classification** (C1–C9): duplicates, amount and date discrepancies, prior-period items, bank charges, direct debits, direct credits, unpresented payments, deposits in transit (time-limited), unidentified items; long-outstanding flag; bank/cashbook errors manual only.
- **Platform operation runs and job runner**: `operation_runs` (immutable once finished, DB trigger), background / worker / inline modes, progress, stale-run recovery, `python -m app.cli run-worker`.
- **Reconciliations** per bank account and period, runs with history (`reconciliation_runs`), `reconciliation_matches`, `match_items`, `match_evidence`, `exceptions`, `investigation_notes`; carry-forward of open items from the previous reconciliation.
- Review: confirm, reject (reason), reverse (reason, Finance Supervisor), manual match (totals must agree); decisions carried into later runs.
- **Exception Centre**: filters, search, reclassify with reason, resolve and reopen, investigation notes.
- UI: Reconciliations list, reconciliation workspace (inputs, run matching with progress, KPIs, Matches / Unmatched / Exceptions / Run history tabs, evidence dialog, manual matching with exact totals), Exception Centre page.
- Settings: reference window, group window, reference similarity, auto-confirm exact, deposit-in-transit days, long-outstanding days.
- docs/RECONCILIATION_ENGINE.md; decisions D-045 to D-056. Migration `0004`.

### Changed
- `setup` test fixture moved to `conftest.py`; badges no longer wrap.

## [0.3.0] — 2026-12-04 — Phase 3: Bank statement formats

### Added
- Content-based detection and readers for **MT940** (envelope, multi-message continuity, reversals, structured field 86), **ISO 20022 camt.053**, **OFX/QFX** (SGML and XML), **record-based XML**, **fixed-width TXT**, **PDF with selectable text** (layout engine) and **scanned PDF via local Tesseract OCR** (pluggable provider; pypdfium2 rendering).
- Structured statements are validated without manual mapping; statement metadata (account, currency, file balances, period, BIC, extraction method and confidence) is shown on the import and stored on accepted statements.
- **Bank profiles** (versioned, `bank_profiles` table): NCBA, KCB, Co-operative Bank and Equity Bank, all **unverified** and defining no invented layouts, plus a generic profile; bank detection from the header and BIC; profile override at upload; Bank Profiles page.
- New checks: bank identified, format expected for the bank, statement currency, account in file, statement file notes, **Extraction verified** (PDF/OCR must be proven by the balances), OCR text confidence.
- **Business Central** cashbook support: bank ledger and G/L entry exports (Entry No., Document Type, Bank Account No., Reversed, Source Code), trailing-decimal amounts, reversed entries flagged, alternative account codes on cashbook GL accounts (`external_codes`, editable).
- Synthetic sample statements in every new format (`samples/statements/`) and a Business Central ledger sample.
- Docs: BANK_PROFILES, BUSINESS_CENTRAL_CASHBOOK, Loan Repayment Reconciliation agent scope; decisions D-032 to D-044.
- Migration `0003`; Tesseract in the backend Docker image; OCR settings in `.env.example`.

### Changed
- Headers in camelCase (e.g. `TransactionDate`) map automatically.
- Roadmap: Loan Repayment Reconciliation confirmed as the second agent.

### Fixed
- Bank detection could be confused by other banks named in transaction narratives (now header and BIC only).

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
