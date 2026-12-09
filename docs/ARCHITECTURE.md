# Architecture — SACCO AI Operations Hub

## 1. Product direction

The SACCO AI Operations Hub is a SaaS or self-hosted platform that **replaces repetitive Excel-based SACCO processes**. SACCO staff sign in, choose an operation in the **Operations Centre**, upload the files it needs, run its **agent**, review results and exceptions (with AI assistance where it helps), and download clean, validated outputs, including files ready to **import into Microsoft Dynamics 365 Business Central**. Nothing is posted to Business Central automatically.

**Bank Reconciliation is the first agent.** Planned agents (Loan Repayment Reconciliation, Financial Reporting, Loan Portfolio Monitoring, SASRA Reporting Assistant, Audit Preparation, Data Quality and Validation) must be addable without rebuilding the platform. They are not a reason to delay the first agent.

Guiding rule: **build shared foundations only where they give immediate value to the first agent, or where postponing them would force an expensive rewrite later.**

## 2. Review of the Phase 1 implementation (December 2026)

Phase 1 was built as a standalone "SACCO Bank Reconciliation AI". Reviewed against the hub vision:

| Area | Finding | Risk if left | Action taken |
|---|---|---|---|
| Auth, sessions, password reset | Generic, agent-agnostic | None | Kept as a platform service |
| Tenancy (`organisation_id`, `TenantRepository`, 404 on cross-tenant access) | Generic | None | Kept as a platform service |
| Audit log (append-only DB trigger) | Generic | None | Kept as a platform service |
| Roles (5 finance roles) | Fine for finance agents; lending or compliance agents may need other roles later | Low: roles and permissions are already database rows | Kept. Agents add permissions, not roles |
| **Permission catalogue** | One flat enum mixing platform and reconciliation permissions (`reconciliation.approve`, `match.review`…) | High: every new agent would edit a central file, and names would collide | **Split.** Platform permissions stay central; each agent contributes namespaced permissions (`bank_reconciliation.*`) and role grants through its manifest |
| **Settings** | Global keys such as `matching.date_tolerance_days`, validated by hard-coded key lists | Medium: collisions, central edits | **Namespaced** (`bank_reconciliation.matching.*`); typed `SettingDef`s contributed by agents; migration moved existing overrides |
| **Code layout** | Bank accounts sat in core models, services and routes; the app was named after one product | High: every agent would grow in the same packages | **Split** into `app/platform` (shared) and `app/agents/<agent>` (own models, services, API, import rules) |
| **API layout** | `/api/v1/bank-accounts` at the top level | Medium: URL collisions between agents | Agent APIs under `/api/v1/agents/<slug>/` |
| **Frontend navigation** | Hard-coded single-product nav | Medium | Hub shell: Dashboard and Operations Centre, then one nav section per enabled agent, then platform services. Driven by the server's agent catalogue plus a frontend agent registry |
| **Planned file tables** (`uploaded_files`, `import_profiles`, `import_batches`) | Designed as bank-reconciliation tables | High: every agent needs uploads, mapping and validation | Built in Phase 2 as **platform ingestion services** used by agents through "target schemas" |
| Reconciliation runs (planned) | Would have been the only "run" concept | Medium | Generic `operation_runs` planned (see §6). Deferred until the reconciliation workflow is built in Phase 4/5, so it is designed against a real use |
| Repository layout | Code under `sacco-bank-recon/`, PDFs at the root | Low | Project moved to the repository root; PRDs to `docs/product/` |

Nothing that worked was discarded. Tables and data are unchanged apart from the setting-key rename and new tables (migration `0002`, tested forwards, backwards and against existing data).

## 3. Target architecture

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ React SPA — Hub shell                                                          │
│  Dashboard · Operations Centre · [Agent sections…] · Mapping Studio · Audit ·   │
│  Administration · Settings                                                     │
│  src/agents/registry.ts  ← each agent's UI manifest (nav + routes)             │
│  src/components/ingestion ← shared mapping editor and validation report        │
└──────────────────────────────────┬────────────────────────────────────────────┘
                                   │ same-origin /api
┌──────────────────────────────────▼────────────────────────────────────────────┐
│ FastAPI                                                                        │
│  /api/v1/auth, /organisation, /users, /agents, /mapping-profiles, /audit-logs… │
│  /api/v1/agents/<slug>/…   ← mounted from each agent manifest                  │
├────────────────────────────── PLATFORM (app/platform) ─────────────────────────┤
│ Identity & sessions · Organisations & tenancy · RBAC · Audit · Settings         │
│ Agent registry & enablement · Storage · Ingestion (detect → read → map →        │
│ validate → accept) · Mapping profiles · Email (SMTP) · Retention purge          │
│ Operation runs + job runner · AI layer · Deliverables (reports, checksums)      │
├────────────────────────────── AGENTS (app/agents/*) ───────────────────────────┤
│ bank_reconciliation/                                                           │
│   manifest.py     permissions, role grants, settings, routers, models, schemas  │
│   ingestion.py    bank statement + cashbook schemas, normalisation, checks     │
│   models.py       bank_accounts, statements, transactions…                     │
│   api/            bank accounts, imports, templates…                           │
│   domain/         matching, classification, calculation; pure, no I/O         │
│   ai.py           AI tasks (context builders, prompts, answer models)          │
│ loan_repayment_reconciliation/ … (future)                                      │
├────────────────────────────────────────────────────────────────────────────────┤
│ PostgreSQL (one schema; every tenant row has organisation_id) │ File storage     │
└────────────────────────────────────────────────────────────────────────────────┘
```

### Dependency rules

- **Agents may import platform modules. The platform never imports agent internals**, only manifests through `app/agents/registry.py`.
- **Agents never import each other.** Shared needs become platform services.
- Agent domain engines (matching, calculations) are pure Python with `Decimal`, independent of the database, HTTP and Claude.
- Claude is reached only through the platform AI layer (`app/platform/ai`), used by agents to *explain*. It receives minimised read-only data and never writes financial records.

## 4. The agent contract

An agent is a Python package with one `AgentManifest` (`app/agents/base.py`):

| Manifest field | Used by the platform for |
|---|---|
| `code`, `slug`, `name`, `summary`, `category`, `version`, `workflow` | Operations Centre catalogue and URLs |
| `permissions` (namespaced `code.*`) and optional `role_grants` (default: every role gets every permission) | Seeding `permissions`/`role_permissions`. Enforced per request |
| `entry_permission` | Whether a user can open the agent at all |
| `settings` (`SettingDef`: default, type, range) | Settings API, validation, organisation overrides |
| `routers` | Mounted at `/api/v1/agents/<slug>/` behind `require_agent()` (agent enabled for the organisation + permission) |
| `models_module` | Imported so Alembic sees the agent's tables |
| `register_ingestion` | Registers the agent's import target schemas |
| `jobs` | Background handlers for operation runs (e.g. matching) |
| `ai_tasks` (`AITask`) | AI assistance the agent offers: read-only context builder, prompt, answer model. Run by the platform AI service ([AI_INTEGRATION.md](AI_INTEGRATION.md)) |

On the frontend, an `AgentUiManifest` (`src/agents/<agent>/manifest.tsx`) supplies nav items and routes. The server catalogue (`GET /api/v1/agents`) decides whether the agent is shown, from the organisation's enablement and the user's permissions.

**Adding an agent:** create `app/agents/<name>/` with a manifest, add one line to `_MANIFEST_MODULES`, add an Alembic migration for its tables, add its UI manifest to `src/agents/registry.ts`, then run `sync-reference-data`. No platform code changes.

Per-organisation enablement (`organisation_agents`) supports SaaS packaging and lets self-hosted SACCOs switch off what they don't use. New organisations get all registered agents. A newly added agent is off for existing organisations until an administrator enables it.

## 5. Standard agent lifecycle

Every agent follows the same user flow, and the platform provides the parts in **bold**:

1. Select operation (**Operations Centre**)
2. Upload files (**storage + upload safety**)
3. Validate (**ingestion: detect → read → map → validate**, plus the agent's own checks)
4. Configure (**settings**, per-run options)
5. Execute (agent engine, through **operation runs + job runner**)
6. Review (agent screens, **validation report**, exceptions, **AI assistance** where the agent offers it)
7. Mark complete (any user; **audit** records who and when. No approval stage: see D-058)
8. Download results, including **Business Central import templates** (**deliverables framework**, Phase 7)

## 6. Platform services: built now vs. deferred

| Service | Status | Why now / why later |
|---|---|---|
| Identity, tenancy, RBAC, audit, settings | ✅ Built | Needed by everything |
| Agent registry, enablement, Operations Centre | ✅ Built (Phase 2) | Cheap now; retrofitting namespaced permissions, settings and URLs later is expensive |
| Storage abstraction (local and S3-compatible) | ✅ Built (S3 in v1.0) | Every agent uploads files. Server-side encryption on S3; retention purge for source files |
| **Ingestion framework** (upload safety, CSV/XLSX/XLS readers, Decimal and date parsing, mapping, versioned profiles, validation report, row preservation) | ✅ Built | The most reused component: loan repayment files, member files and GL extracts all go through it |
| Operation runs (`operation_runs`: agent, organisation, status, configuration snapshot, inputs, outputs) | ✅ Built (Phase 4) | Immutable once finished |
| Background job runner (progress, stale recovery) | ✅ Built (Phase 4) | PostgreSQL-backed; optional worker process |
| Deliverables framework (generated files: type, subject, storage key, checksum, download audit, out-of-date fingerprint) | ✅ Built (v0.8) | See [REPORTS.md](REPORTS.md). Reused by every agent that produces files |
| **AI layer** (provider interface, agent AI tasks, read-only context, guardrails, `ai_analyses`, switches) | ✅ Built (v0.5 foundation; v0.7 questions, conversations, amount checks, staleness, token limit, usage) | See [AI_INTEGRATION.md](AI_INTEGRATION.md) |
| Approval workflow | **Not planned** (D-058) | Not needed for the Excel-replacement goal. Permission checks on every endpoint make it possible to add later |
| Notifications (email) | ✅ SMTP (v1.0) | Password resets. In-app notifications when runs grow long enough to need them |

## 7. Ingestion framework (Phase 2)

```
upload ─► detect_tabular (magic bytes, extension agreement, macro and zip-bomb checks, size limit)
       ─► storage.save (original kept unchanged; SHA-256; retention date)
       ─► schema.resolve_context (agent: e.g. bank account belongs to org, valid period)
       ─► read_table (CSV/TXT/XLSX/XLS, header detection, preamble kept)
       ─► profile match by header fingerprint ─► (auto-apply) or needs_mapping
map    ─► apply_mapping (Decimal amounts in source terms, dates, required fields, direction checks,
                          duplicates, formula-text flags; blank/non-transaction rows kept as "skipped")
       ─► schema.normalise_row (agent meaning: signed amount, period, currency, GL filter)
       ─► schema.validate_batch (agent: running/opening/closing balances, duplicate file, overlaps…)
       ─► report (errors / warnings / info / passed) — blocking if any error or rejected row
accept ─► schema.commit (agent writes its business tables) — only when not blocking
```

Every source row is stored in `import_rows` with raw text, normalised values and issues, including rejected and skipped rows. A file is never silently accepted when it is incomplete or misread.

### Statement readers (Phase 3)

All readers return the same `RawTable` (rows + headers + statement metadata), so mapping, validation and the balance proofs are shared by every format:

`files.detect_file` (content-based) → `readers.read_table` → { CSV/TXT incl. fixed-width · XLSX · XLS · MT940 · camt.053 · OFX/QFX · record XML · PDF text → layout engine · scanned PDF → OCR provider (Tesseract) → layout engine }

Statement metadata (account, currency, opening and closing balances, period, BIC, extraction method and confidence, notes) is stored on the batch and used by the agent's checks. Bank profiles live in the agent (`bank_profiles.py`, `bank_profiles` table). See [BANK_PROFILES.md](BANK_PROFILES.md) and [BUSINESS_CENTRAL_CASHBOOK.md](BUSINESS_CENTRAL_CASHBOOK.md).

### Bank Reconciliation direction convention

`signed_amount` uses **+ = money into the bank, − = money out** on both sides:

- Bank statement: `credit − debit` (bank credit = deposit)
- Cashbook (bank GL): `debit − credit` (GL debit = increase in the bank asset)

A KES 50,000 deposit is therefore +50,000.00 on the statement and in the cashbook. The original debit and credit columns are kept as shown in each source document.

### Database portability (v0.5)

`app/db/url.py` normalises any PostgreSQL URL (Neon's included), switches off server-side prepared
statements on pooled endpoints, and gives Alembic its own `MIGRATION_DATABASE_URL`. Application
code never knows where the database runs. See [NEON.md](NEON.md).

### Reconciliation engine (Phase 4)

`agents/bank_reconciliation/domain/` holds the matching engine and classifier as pure functions
(no database, HTTP, settings or AI). `services/reconciliation.py` loads the in-scope transactions,
runs them, and persists the result as a new run through the platform job runner
(`platform/jobs.py`, `operation_runs`). Details: [RECONCILIATION_ENGINE.md](RECONCILIATION_ENGINE.md).

## 8. Tenant isolation, authentication and roles

- Every tenant table has `organisation_id`. All reads go through tenant-scoped repositories or
  filters, and cross-tenant access returns 404.
- Sessions use a short-lived in-memory JWT plus a rotating httpOnly refresh cookie, with
  server-side revocation.
- **Two roles (D-057, v0.5):**
  - **Member**: every operational permission. That covers bank accounts, imports, Mapping Studio,
    running agents, reviewing, reversing and manually matching (a reason is required), exceptions,
    reports, AI assistance and the audit trail.
  - **Administrator**: the same, plus `org.manage`, `user.manage`, `agent.manage` and
    `settings.manage`.
- **No approval stages** (D-058). The audit trail records who did what and when, with the reason
  where one is required.
- Every endpoint still checks a named permission (`require_agent(AGENT, P.RUN)` …). Granular access
  can be added later by declaring a role with fewer grants: no endpoint changes and no schema
  changes. An agent that declares no role grants gives all of its permissions to every role.

## 9. Data model

**Platform:** `organisations`, `users`, `roles`, `permissions`, `role_permissions`, `user_organisations`, `user_sessions`, `password_reset_tokens`, `audit_logs`, `system_settings`, `organisation_agents`, `uploaded_files`, `import_profiles`, `import_batches`, `import_rows`, `operation_runs`, `ai_analyses`, `generated_reports`.

**Bank Reconciliation agent:** `bank_accounts`, `cashbook_accounts`, `bank_profiles`, `bank_statements`, `cashbook_extracts`, `bank_transactions`, `cashbook_transactions`, `reconciliations`, `reconciliation_runs`, `reconciliation_matches`, `match_items`, `match_evidence`, `exceptions`, `investigation_notes`, `adjustments`, `supporting_documents`, `reconciliation_completions`. No `approvals` table (D-058).

Conventions: UUID keys, timestamps, soft delete on master data, `NUMERIC(20,2)` ↔ `Decimal` ↔ JSON strings, and one Alembic migration per schema change.

## 10. Technical risks

| # | Risk | Mitigation |
|---|---|---|
| R1 | No real NCBA/KCB/Co-op/Equity statement samples; no web research | Profiles are *unverified* and define no layouts. Every import must pass the balance proofs. Verification procedure in BANK_PROFILES.md §5 |
| R2 | PDF and OCR extraction errors | Layout engine plus mandatory balance proofs (`Extraction verified`), confidence scores, OCR low-confidence row flags |
| R3 | Agents drifting into each other | Dependency rules (§3), namespaced permissions and settings checked by `AgentManifest.validate()`, and tests |
| R4 | Over-building the platform | §6 lists what is deliberately deferred and the trigger for building each item |
| R5 | Large files (100k+ rows) | Batch inserts and the background job runner (Phase 4) |
| R6 | Shared Neon database is reached over the internet | Connection checks, recycling and timeouts; the test-database guard; the full test suite in CI. See [NEON.md](NEON.md) |
| R7 | AI answers that are wrong or invented | Facts and hypotheses kept separate; cited ids checked; read-only context; AI only suggests and people act. See [AI_INTEGRATION.md](AI_INTEGRATION.md) |
| R8 | Data protection (Kenya DPA 2019), especially when AI is enabled | Self-hosted option; AI off by default; minimised and masked context; every request stored for audit; organisation switch; configurable retention |
| R9 | Docker Hub unreachable from the build environment | Images built and the stack run with stand-in base images; CI builds from the official images on every push |

## 11. Financial Reporting agent (Release 2)

`backend/app/agents/financial_reporting/` follows the agent contract (§4) and adds no platform infrastructure of its own:

```
financial_reporting/
  manifest.py        permissions, 4 settings, routes, 6 import types, 5 AI tasks
  ingestion.py       import types on the platform pipeline (validate_batch, commit)
  models.py          fr_* tables (migration 0010)
  domain/            template.py (default template + validator), engine.py (statements, cash flow, equity, schedules,
                     indicators, segments), checks.py (validation exceptions), suggestions.py (mapping rules)
  services/          mappings, templates, runs, datasets (queries, drill-down, overview, periods), commentary, reports
  reports/           data.py (report pack from a run), workbook.py, pdf.py
  ai.py              read-only context builder and the five AI tasks
  api/               imports, data (datasets, mappings, template, overview), runs (exceptions, commentary), reports
```

Data flow: accepted imports become immutable **datasets** (`fr_datasets` + `fr_balances`, plus `fr_gl_entries`), each
balance pointing at its import row. A **run** reads a dataset (and optional comparative, budget, register,
portfolio), the mappings in force at each period end and the current template, calls the pure engine, and stores the
complete result with snapshots and an input fingerprint (`fr_runs`, immutable by trigger) plus its exceptions
(`fr_exceptions`). Reports and AI read only the stored run. Shared building blocks moved to the platform for both
agents: `platform/pdf.py`, `platform/xlsx.py`, `platform/ingestion/templates.py`. In the web app every agent's routes
are now mounted at `/agents/<its slug>` (they all used `agents/:slug` before, which only worked with one agent), and
the Financial Reporting pages load on first use.

Details: [agents/FINANCIAL_REPORTING.md](agents/FINANCIAL_REPORTING.md).

## 12. Financial Analyst agent (Release 3)

An independent agent (`app/agents/financial_analyst`, D-113) in which Claude performs the analysis. It shares the
platform (jobs, scheduler, AI provider, deliverables, storage, audit, settings) and imports no other agent's code.

| Module | Responsibility |
|---|---|
| `content.py` | Loads `backend/financial-analyst/instructions/FINANCIAL_ANALYST.md` and `skills/*/SKILL.md`; selects skills; builds the system prompt |
| `data_provider.py` | Financial Data Provider: fixed, organisation-scoped SQL over Financial Reporting's accepted tables and `analyst_uploads`, in a READ ONLY transaction; period rules; facts; data fingerprint; tool functions |
| `runner.py` | Claude tool conversation (read-only tools, `submit_analysis`), tool-call cap, revision round |
| `schema.py` | Pydantic schema of the result and the output contract |
| `checks.py` | Integrity checks (D-116) |
| `connection.py` | Encrypted organisation key, model, availability, connection test, usage (D-115) |
| `service.py` | Runs: create, execute (job handler with real stages), history, compare, re-run |
| `schedules.py` | Schedules and the scheduler hook (D-117) |
| `uploads.py`, `reports.py`, `api.py` | Uploads, Excel/PDF, HTTP API |

Platform additions: `converse()` tool conversations in the provider (D-111) and the scheduler (D-112). Data flow and
stages are described in docs/agents/FINANCIAL_ANALYST.md.

## 13. Financial analyst (Release 2.1)

A layer inside the Financial Reporting agent (`agents/financial_reporting/analyst/`): `domain/` (KPIs, analysis and observations, forecast: pure Decimal code), `services/` (data access, analysis snapshot, monitoring and schedules, forecasts, commentary, reports), `ai.py` (tasks and read-only tools), `api/`, `reports/`, `models.py` (`fa_*` tables, migration 0011).

Platform additions: **AI tool calling** (`AITool`, `AIService._run_with_tools`, `AnthropicProvider.converse`) and the **scheduler** (`AgentManifest.periodic`, `platform/scheduler.py`, `run-scheduler`). Forecast periods are prepared by the reporting engine itself from line-level postings, so actual and projected statements share one calculation path. See docs/agents/FINANCIAL_ANALYST.md and D-122 to D-129.
