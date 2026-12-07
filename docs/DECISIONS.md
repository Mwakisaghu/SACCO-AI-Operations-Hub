# Technical decisions

| ID | Decision | Why |
|---|---|---|
| D-001 | Monorepo with `backend/` (FastAPI) and `frontend/` (Vite SPA) | One version and one release for both; matches the specified stack |
| D-002 | PostgreSQL for development **and** tests (no SQLite) | JSONB, partial unique indexes, triggers and NUMERIC behaviour must match production; tests run real migrations |
| D-003 | Money as `NUMERIC(20,2)` ↔ `Decimal` ↔ JSON **string** | No binary floats anywhere. The frontend formats amounts by string manipulation |
| D-004 | Dependencies pinned to exact versions (requirements.txt, `--save-exact`) | Reproducible builds; upgrades are deliberate |
| D-005 | Short-lived JWT access token in memory + rotating opaque refresh token in an httpOnly SameSite=Strict cookie + server-side sessions | XSS cannot steal a long-lived token; logout and password changes revoke immediately |
| D-006 | Tenant chosen per request via `X-Organisation-ID`, verified against membership | Users can belong to several SACCOs; one role per organisation |
| D-007 | shadcn/ui components written in-repo (Radix + CVA + Tailwind) instead of the shadcn CLI | The CLI downloads from a remote registry that this environment cannot reach; same API and conventions, so CLI components can replace them later |
| D-008 | Audit log is append-only via a PostgreSQL trigger, not just application convention | Integrity of audit evidence even against application bugs or direct SQL |
| D-009 | ~~Administrators cannot run or approve reconciliations; only Finance Supervisors approve; auditors are read-only~~ **Superseded by D-057/D-058 (v0.5)** | Segregation of duties expected by internal audit and SASRA |
| D-010 | Cross-tenant access returns 404 | Doesn't confirm that another tenant's record exists |
| D-011 | Settings = global defaults + organisation overrides in `system_settings`; every run will snapshot its configuration | Reproducibility of historical reconciliations |
| D-012 | Python 3.12 in the Docker image; development here ran on 3.13 | 3.12 is the specified minimum; code avoids 3.13-only features. Tests pass on 3.13 |
| D-013 | TypeScript 7 (native compiler) | Current maintained release when pinned; `baseUrl` removed per TS 7 rules |
| D-014 | Synthetic emails use `example.org` domains | `.test` is rejected by the email validator as a special-use domain |
| D-015 | Reconciliation KPIs show "—" rather than 0 until the engine exists | A zero difference would wrongly suggest a balanced reconciliation |
| D-016 | Bank-account deletion is a soft delete via `POST …/delete` with a mandatory reason | The reason travels in the body and is recorded in the audit trail |
| D-017 | The product is the **SACCO AI Operations Hub**; Bank Reconciliation is its first agent | Product direction (Dec 2026). Avoids rebuilding when further agents arrive |
| D-018 | Code split into `app/platform` (shared services) and `app/agents/<agent>`; agents never import each other and the platform reaches agents only through manifests | Independent agents on shared services |
| D-019 | Agents registered in code (`_MANIFEST_MODULES`), not loaded as runtime plugins | Reproducible, reviewable deployments; no plugin security surface |
| D-020 | Agent permissions and settings are namespaced by agent code and validated at start-up | No collisions or central edits when agents are added |
| D-021 | Per-organisation agent enablement (`organisation_agents`); new agents are off for existing organisations until enabled | SaaS packaging; self-hosted SACCOs switch off what they don't use |
| D-022 | Agent APIs under `/api/v1/agents/<slug>/`; Phase 1 bank-account URLs moved there | Clear ownership, no URL collisions. No external clients existed yet |
| D-023 | Ingestion is a platform service; agents plug in "target schemas" with context, normalisation, batch-check and commit hooks | Upload, mapping and validation are needed by almost every planned agent |
| D-024 | Mapping converts money to non-negative debit/credit **in the source document's own terms**; agents apply accounting meaning (signed amount) | Keeps the shared engine neutral; bank vs GL direction is agent knowledge |
| D-025 | A batch with any error check or rejected row cannot be accepted (no partial acceptance in Phase 2) | "Never silently accept an incomplete statement". Partial acceptance with supervisor override can be added if users need it |
| D-026 | Every source row is kept in `import_rows` (raw text, normalised values, issues), including skipped and rejected rows | Traceability; rejected records are preserved with reasons |
| D-027 | Statement balance proofs: opening (entered vs opening row vs derived vs previous statement), row-by-row running balance, closing (entered vs closing row vs last balance vs computed) | Detects missing or misread transactions deterministically, before reconciliation |
| D-028 | Overlapping statement periods and re-imports of an accepted file are errors | Prevent duplicated transactions |
| D-029 | A statement header that names a different account number is an error; a missing account number is a warning | Found in browser testing: the wrong account could be selected silently |
| D-030 | Macro-enabled workbooks (`.xlsm`, `.xlsb`, embedded `vbaProject.bin`, legacy XLS with VBA) are rejected; formulas are never evaluated (cached values only) | Spreadsheet security requirement |
| D-031 | `operation_runs`, job runner, deliverables framework and AI provider are deferred to the phases that first need them | Avoid over-engineering; designed against real use |
| D-032 | Bank profiles for NCBA, KCB, Co-op and Equity are `unverified` and define no bank-specific column layouts | No samples; web research unavailable. Engineering rule: never invent layouts or claim untested support |
| D-033 | Bank detection uses only the statement header and structured identifiers (BIC), not transaction narratives | Narratives often name other banks ("transfer to NCBA"); found in browser testing |
| D-034 | A BIC mismatch with the account's bank is an error; a bank-name mismatch is a warning | A BIC is a strong structured signal; header text is weaker |
| D-035 | PDF/OCR imports must be proven by the running balance and the closing balance (`Extraction verified`); otherwise blocked | "Never silently accept an incomplete or incorrectly extracted statement"; covers "uncertain PDF extraction" |
| D-036 | OCR default is local Tesseract (`OCR_PROVIDER=tesseract`) behind a provider interface | Product owner decision; data stays on site; a cloud provider can be added later |
| D-037 | OCR rows with any word below 75% confidence are flagged for review (warning) | Balance proofs verify amounts, not references or descriptions |
| D-038 | PDF pages are rendered for OCR with pypdfium2 (Apache/BSD); PyMuPDF (AGPL-3.0) is a test-only dependency | Avoid AGPL obligations in a hosted SaaS |
| D-039 | Structured formats (MT940, camt.053, OFX) are validated without manual mapping; other formats use the Mapping Studio | Fixed fields; less user effort |
| D-040 | XML is parsed with defusedxml; DTDs and entities are refused | XXE / entity-expansion protection |
| D-041 | Text lines outside the PDF transaction table are not imported but are listed (page and text) in the extraction details | Nothing disappears silently; footers and disclaimers are not transactions |
| D-042 | Cashbook GL accounts carry alternative codes (e.g. the Business Central bank account code) used for account filtering | Business Central bank ledger exports show the bank account code, not the G/L number |
| D-043 | Single-column Business Central amounts default to positive = debit; trailing decimal symbols are accepted | Business Central conventions documented on Microsoft Learn |
| D-044 | Loan Repayment Reconciliation is the confirmed second agent, built after Bank Reconciliation Release 1 | Product owner decision (2026-12-04) |
| D-045 | Matching and classification live in a pure `domain` package (no DB, HTTP, settings or AI imports; Decimal only; float amounts refused) | Deterministic, independently testable; Claude can never influence a match |
| D-046 | Only exact matches are confirmed automatically (setting `auto_confirm_exact`); R2 is exact only for a unique same-date pair; description similarity is never sufficient | "Do not automatically confirm a match solely because its description is similar" |
| D-047 | Cashbook matching reference is External Document No. only; Document No. is display and search only | Internal voucher numbers otherwise read as conflicting references and block amount/date matching (found in API testing) |
| D-048 | One allocation per transaction enforced twice: in the engine and by partial unique indexes on active `match_items` | A transaction can never be in two active matches, even under concurrent manual matching |
| D-049 | Every execution is a new run; completed/failed `operation_runs` are immutable (DB trigger); review actions only on the current run | "Do not overwrite a completed historical run" |
| D-050 | Reviewer decisions carry into later runs: confirmed matches are locked, rejected and reversed pairs are excluded | Re-running after a new import must not undo review work |
| D-051 | Manual matches require bank and cashbook totals to agree within the amount tolerance | A manual match must not hide an amount discrepancy |
| D-052 | Exceptions are refreshed incrementally after each review action; items matched later become `cleared`, not deleted | Traceability |
| D-053 | Carry-forward takes the open exceptions of the previous reconciliation's current run; a gap between periods is reported | Prior-period outstanding items without silent loss |
| D-054 | A run requires an accepted statement or cashbook covering the period; carried items alone are not enough | Found in API testing: a period with no imports would otherwise "reconcile" only old items |
| D-055 | Job runner: FastAPI background tasks by default, optional `run-worker` with `SKIP LOCKED`, stale-heartbeat recovery | No extra infrastructure (Redis/Celery) for Release 1; scales to several workers when needed |
| D-056 | Bank and Cashbook Errors are manual classifications only | Diagnosing an error needs investigation; the system must not guess |
| D-057 | Two roles: **Member** (all operational permissions) and **Administrator** (plus users, organisation, agents, settings). The four finance roles were merged into Member by migration 0005 | Product direction (2026-12-07): any authorised user performs the whole process; no elaborate role restrictions |
| D-058 | No approval or maker-checker stages. `submit`/`approve` permissions removed. Reconciliations are marked complete by any user, with an audit entry | Simplifies the Excel-replacement workflow. Per-endpoint permission checks keep granular access possible later without code changes |
| D-059 | Neon PostgreSQL is the temporary shared development database; nothing in the application depends on it | Avoids running a local server; moving to self-hosted means changing URLs only |
| D-060 | Accept database URLs exactly as providers show them and add the psycopg driver automatically; turn off server-side prepared statements on pooled (`-pooler`) hosts; pre-ping, recycle every 300 s, connect timeout 15 s | PgBouncer transaction pooling and scale-to-zero behaviour on Neon |
| D-061 | `MIGRATION_DATABASE_URL` (direct host) for Alembic, falling back to `DATABASE_URL`; `%` escaped for Alembic's ConfigParser | Migrations should not run through a transaction pooler; URL-encoded passwords broke Alembic (found in testing) |
| D-062 | The test harness refuses a database whose name lacks "test" or that equals `DATABASE_URL`; `.env` is read from the repository root and `backend/` | The suite drops the schema, and one wrong URL against a shared Neon database would destroy real work |
| D-063 | AI vendors sit behind an `AIProvider` interface; only `anthropic_provider.py` imports the SDK | Provider can change (Azure-hosted Claude, local models) without touching agents |
| D-064 | Agents offer AI through declared `AITask`s (read-only context builder, prompt, answer model); the platform service runs them | Agents never call AI directly; one place for authorisation, switches, guardrails and audit |
| D-065 | AI output is stored only in `ai_analyses` and never written to financial tables. Context builders run in a `READ ONLY` transaction | "Claude must never change transactions or balances", enforced by the database rather than by convention |
| D-066 | Structured answers through a forced tool; facts, hypotheses with a likelihood, and missing evidence are separate fields; cited ids not in the context are removed with a warning | Distinguish facts from hypotheses; no invented transactions |
| D-067 | AI is off by default (`AI_ENABLED`), with a per-organisation switch (`ai.enabled`); provider errors are stored as failed analyses, never raised to the page | Core functionality never depends on AI; organisations decide for themselves |
| D-068 | First AI task: Bank Reconciliation "Explain this exception". Summaries, commentary and a conversational assistant follow in Phase 6 on the same layer | Proves the layer end to end without building every future agent |
| D-069 | Business Central integration means **import files** (for example general journal lines for bank charges), produced by deterministic code from validated data, with configurable columns. Nothing is posted automatically | Matches how SACCOs load Excel templates into Business Central today, and keeps people in control |
| D-070 | Frontend declares its Node requirement (`engines`, `.nvmrc`) and uses `engine-strict` | An old Node silently skipped the build tool's native binary (reported on Windows with Node 20.13) |
| D-071 | GitHub Actions runs the full backend and frontend suites on a disposable PostgreSQL | Fast full test runs without a local database; Neon is too slow for the whole suite |
| D-072 | Phase 5 has no approval stage (confirmed 2026-12-07): any user marks a reconciliation complete when it balances and nothing awaits review; reopening needs a reason | The user confirmed D-058 when asked |
| D-073 | The calculation is pure (`domain/calculation.py`), Decimal only, built entirely from adjustments; balanced = \|difference\| <= `balance_precision` | Independently testable; every figure traces to an adjustment |
| D-074 | System adjustments are *proposed* from classified exceptions by a fixed mapping; unknown meanings (unidentified, discrepancies, errors) get no automatic adjustment | Never treat every unmatched item as a timing difference; unexplained items keep the reconciliation unbalanced |
| D-075 | Adjustments belong to the reconciliation, not to a run, and are kept in step with the current run; rejections are respected on re-runs | Re-running must not undo review work |
| D-076 | One active adjustment per transaction, enforced by partial unique indexes and re-checked in the calculation | Prevents duplicate adjustment application |
| D-077 | Manual adjustments need a linked transaction or a supporting document before completion | Every adjustment links to its supporting transaction or evidence |
| D-078 | Statement and cashbook balances are taken back to the period end when a source runs past it | Correct period-end balances without asking users to split files |
| D-079 | Supporting documents: allow-listed types checked by content, macro and zip-bomb protection, SHA-256 verified on download, attachment-only downloads, soft removal with reason | Upload security requirements; audit trail |
| D-080 | Completion stores a calculation snapshot (`reconciliation_completions`) and locks the reconciliation until reopened | Historical results are never overwritten |
| D-081 | Supported Python is 3.12–3.14 (tested on 3.12 and 3.13); the backend stops with a clear message otherwise | Python 3.15 lacks wheels for pinned packages (reported on Windows) |
| D-082 | Questions are a kind of AI task (`takes_question`). The platform adds the question and up to 5 earlier turns of the same conversation; a conversation belongs to one subject and is stored as rows of `ai_analyses` with a `thread_id` | One audited path for every AI call; agents keep writing only read-only context builders |
| D-083 | Figures in AI answers: amounts that are not in the context are reported in a warning (not removed, not corrected). The UI shows the engine's figures beside every answer, labelled "not from the AI" | AI is never the source of truth for figures, and a person can see when the text disagrees |
| D-084 | Each answer stores a fingerprint (SHA-256) of the subject's data before any question is added; the newest answer per task is checked against the current data and marked when it has changed | Commentary written before the last adjustment must not be mistaken for the current position |
| D-085 | Per-organisation monthly token limit (`ai.monthly_token_limit`, 0 = none, calendar month in UTC) and a usage report for administrators | Cost control without metering infrastructure; matches how the provider bills |
| D-086 | Reconciliation AI tasks share one context builder; summary and commentary see the 30 largest or oldest open items, questions 60, long-outstanding analysis up to 40 old items with notes; totals by classification always cover every item and the answer is told when items were left out | Bounded cost and minimised data, with no silent omission |
| D-087 | No AI call when there is nothing to analyse (no matching run; no long-outstanding items): the request is refused with a clear message | Saves cost and avoids answers about empty data |
