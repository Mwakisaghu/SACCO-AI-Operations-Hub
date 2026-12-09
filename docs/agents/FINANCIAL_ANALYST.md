# Financial Analyst agent

_Agent code `financial_analyst` · URL `/agents/financial-analyst` · API `/api/v1/agents/financial-analyst` · version 1.0.0-rc.1 (hub 1.2.0-rc.1)_

The Financial Analyst is a Claude-powered FP&A analyst for the SACCO. A user asks in plain language (or picks a quick
action); the application supplies the facts; **Claude performs the analysis, the calculations, the forecasting, the
three-statement modelling and the report writing**; the application checks the result, stores it unchanged and turns
it into Excel and PDF reports. Analyses can be scheduled.

It is independent of the Financial Reporting agent's code (D-113). It reads the data Financial Reporting has
imported, read-only, and never uses Financial Reporting's calculation engine, services or templates. Financial
Reporting and Bank Reconciliation are unchanged.

## What it can do

| Quick action | Skill | Typical result |
|---|---|---|
| Performance analysis | Financial Performance Analysis | Income statement and position against the comparative period, largest movements, ratios, trend |
| Budget vs actual | Budget vs Actual Analysis | Variances by line and account, year-to-date utilisation, year-end outlook |
| Cash flow forecast | Cash Flow Analysis and Forecasting | Indirect historical cash flow, 3/6/12-month forecast, scenarios, shortfall warnings |
| Three-statement model | Three-Statement Financial Modelling | Linked income statement, financial position and cash flow with schedules, scenarios and checks |
| SACCO financial health | SACCO Financial Health Analysis | Capital, asset quality, earnings, liquidity and efficiency indicators with definitions |
| Financial risks | Financial Risk Analysis | Risk register with evidence and severity, opportunities, mitigations |
| Management report | Management Reporting and Board Pack Preparation (+ performance, budget and risk) | Board-ready report: summary, performance, variances, liquidity, ratios, risks, recommendations |

Free-text requests ("Forecast cash for six months with a pessimistic scenario where repayments fall 10%") select
skills by keywords; a request can load more than one skill.

## How a request runs

```
Workspace ──POST /runs──► analyst_runs (queued) ──job runner──► execute_run
                                                                  │
  1 Preparing the request                                         │
  2 Retrieving financial data ─── Financial Data Provider (READ ONLY transaction, fixed queries, org-scoped)
  3 Loading instructions and skills ── FINANCIAL_ANALYST.md + selected SKILL.md files (SHA-256 recorded)
  4 Claude is analysing ─── Messages API with tools:
  │       list_available_data, get_dataset_balances, get_account_history,
  │       get_gl_entries, get_loan_portfolio, get_upload_rows   (read-only, ≤ 10 calls)
  │       submit_analysis   (the structured result)
  5 Checking the results ─── checks.py (arithmetic, links, traceability, completeness)
  6 Revising after the checks ─── errors returned to Claude once; it resubmits the whole result
  7 Saving the results ─── result, checks, usage → analyst_runs (immutable from now on)
```

Each stage is written to the run as it happens; the run page polls and shows them live (with the tool Claude is
using). The operation run mirrors the progress for the platform's job views.

### Instructions and skills

```
backend/financial-analyst/
  README.md                         format of the files
  instructions/FINANCIAL_ANALYST.md global instructions (identity, SACCO context, data rules, calculation and
                                    modelling standards, output standards). Sent with every request.
  skills/<name>/SKILL.md            seven skills: front matter (name, title, quick action, keywords, includes,
                                    required data, required outputs, order) and a procedure
```

- Files are read on every run, so an edited skill is used by the next run without a restart. Each run records the
  SHA-256 of the instructions and of every skill it used, and whether the built-in or the organisation's version.
- Selection: explicit skills in the request parameters, else the quick action, plus keyword matches in text the
  user typed (one exact keyword is enough; phrases count more; the best match and one close second are added). A
  quick action used with its own wording loads exactly its skills. `includes` are added (the management report
  includes performance, budget and risk). Default: performance analysis.
- A skill's `required_data` is compared with what exists; missing items are passed to Claude as `data_missing`
  and must appear in the result's limitations. Its `outputs` are the result parts the completeness check requires.
- `FINANCIAL_ANALYST_CONTENT_DIR` moves the folder of built-in files.

### Editing the instructions and skills in the app (D-120)

**Financial Analyst › Instructions** lists the global instructions and every skill. Everyone can read them;
administrators (`financial_analyst.instructions.manage`) can change them.

- **Edit**: a text editor for the whole file. **Check** validates without saving; **Save** checks again, then asks
  for a change note. A save names the version it was edited from: if someone saved in between, the save is refused
  (reload and re-apply), so edits never overwrite each other silently.
- **What the checks refuse**: empty instructions; a skill without the `---` header, with a `name` different from its
  folder, without a title or procedure, with an unknown `quick_action`, `outputs` or data name, an `order` that is not
  a number, or an `includes` that names a missing skill (or itself); files over the size limit; and any change after
  which the full set of instructions and skills would not load. **Notes** (saved anyway) point out unused header
  fields, a skill nothing selects, a quick action shared with another skill, a missing description, and instructions
  that drop the result-submission or missing-data rules.
- **Compare with built-in**: line differences between the shipped file and the version in use (or your draft).
- **History**: every version with its note, author and time; view any version; **Restore** creates a new version
  with that content. **Reset to built-in** goes back to the shipped file (the history keeps your versions).
- **Try selection**: shows which skills a request (and optional quick action) would load, the data they need, the
  results they must produce and the prompt size, optionally with your unsaved draft. No call to Claude.
- **New skill**: starts from a template under a new name (lower-case letters, digits, hyphens); remove it later if
  it is no longer needed (refused while another skill includes it). Built-in skills cannot be removed, only reset.

Storage: `analyst_content_versions` (migration 0013), one immutable row per save (a trigger refuses update and
delete), per organisation. The shipped files are never written. Each organisation sees only its own edits.
Safety net: if a stored edit becomes unusable later (for example after an upgrade changes the rules), the built-in
version is used for that file and a warning appears on the Instructions page and the Workspace, so analyses keep
running. Every save, restore, reset, creation and removal is in the audit trail with the note and SHA-256.

### Facts supplied to Claude

The provider resolves the period (rule: latest, previous month, previous quarter, previous financial year, year to
date, or a chosen dataset) and sends, as exact decimal strings, debit-positive:

- organisation name, currency, time zone, financial year start;
- the current trial balance (opening, debit, credit, closing per account) with totals and a balance check;
- the comparative period (the previous period of the same length, else the same period last year) and opening
  balance continuity;
- the budget for the same period and the annual budget for the financial year, when imported;
- the chart of accounts for the accounts used (nature, statement, category);
- up to 12 earlier periods summarised by account nature (account detail through a tool);
- the loan portfolio **aggregated** by classification, arrears band, product and branch (loan and member numbers are
  never sent);
- the fixed asset register by asset class;
- selected uploads (first 200 rows; more through a tool);
- `data_available`, `data_missing` and data checks (unbalanced trial balance, opening ≠ previous closing).

The agent never writes SQL and has no general database access: tools call fixed, parameterised queries filtered by
organisation inside a `SET TRANSACTION READ ONLY` session (a write raises an error, tested).

### The result

Claude answers through `submit_analysis` with a structured result (schema in `schema.py`): title, period,
executive summary, key metrics (with basis, measure and source accounts), sections (narrative, tables, charts),
ratios (numerator and denominator), budget variances, cash forecast (scenarios, periods, shortfalls), the
three-statement model (periods, income statement, financial position, cash flow, schedules, links, scenarios),
assumptions, risks, recommendations (observation, evidence, implication, action, uncertainty), hypotheses,
limitations and data used.

### Integrity checks (D-116)

Light checks, not a second engine:

| Check | Rule (tolerance 1.00; ratios 0.05 points) |
|---|---|
| Traceability | An actual key metric, and an actual model line in the current period, equals the sum of the accounts it cites (opening, closing or movement; magnitude compared) |
| Ratios | value = numerator ÷ denominator (× 100 for %) |
| Budget variances | variance = actual − budget; % = variance ÷ \|budget\| × 100 |
| Cash forecast | closing = opening + inflows − outflows; each period opens at the previous closing; inflow and outflow lines add up |
| Model totals | every total equals the lines above it; block totals equal their lines |
| Statement links | assets = liabilities + equity; operating + investing + financing = net change; opening + net change = closing cash; opening cash = previous closing; closing cash = balance sheet cash; retained earnings roll forward (warning) |
| No balancing figures | lines named plug, balancing figure, suspense and similar are refused |
| Completeness | executive summary; every part the loaded skills require (unless its data is missing); limitations when data is missing |

Errors are sent back to Claude once; it corrects and resubmits. Errors that remain mark the run **Completed with
check issues**; they are listed on the run, in the Excel workbook and in the PDF (marked REVIEW).

## Screens

- **Workspace**: request box, seven quick actions, options (period rule or dataset, forecast horizon, model
  frequency, scenarios, uploads), Claude connection status, data available, last analysis, skills, recent analyses.
- **Run**: live stages while running; then *Results* (summary, key metrics, sections with charts and tables, ratios,
  budget variances, cash forecast with scenario chart and shortfall alerts, risks, recommendations, limitations,
  hypotheses), *Three-statement model* (Assumptions — editable, re-run creates a new analysis —, Income Statement,
  Financial Position, Cash Flow, Supporting Schedules, Scenarios, Model Checks) and *Checks and audit* (checks,
  request, model, tokens, data used with fingerprint, skills with SHA-256, Claude's data look-ups). Export to Excel or
  PDF; run again; compare.
- **History**: every analysis with filters; select two to compare (key metrics, ratios and risks side by side; says
  whether both used the same data).
- **Schedules**: create, edit, enable/disable, run now, delete; next and last run, last status and message,
  consecutive failures, retry time.
- **Data**: imported datasets, portfolios and registers (from Financial Reporting); upload, preview and remove files.
- **Settings**: connection status, on/off, model, organisation API key (administrators), test connection, usage.

## Schedules (D-117)

| Setting | Values |
|---|---|
| Frequency | once (date), daily, weekly (weekday), monthly (day 1–28 or last day) |
| Time | HH:MM in the organisation's time zone |
| Period rule | latest, previous month, previous quarter, previous financial year, year to date |
| When the data has not changed | skip (no cost) or a short monitoring update that restates the position against the previous result |

Behaviour:

- The platform scheduler (`python -m app.cli run-scheduler`, the `scheduler` Compose service, or `run-worker`) ticks
  every minute and calls the agent's hook.
- Due schedules are claimed with `SELECT … FOR UPDATE SKIP LOCKED`; a unique index on (schedule, occurrence,
  attempt) makes a second run of the same occurrence impossible, even with several scheduler processes.
- If the previous run of a schedule is still queued or running, the occurrence is recorded as skipped.
- Missed occurrences (scheduler stopped) produce one catch-up run, which records how many were missed; the next
  run time is then computed from now.
- The data fingerprint (dataset ids and import times, uploads' SHA-256) is compared with the last successful run.
- A provider failure (network, rate limit, provider error) is retried after 15 and 60 minutes; then the occurrence is
  recorded as failed and the schedule continues. Consecutive failures are counted and shown; a success resets them.
- No data for the period rule: the run is recorded as skipped with the reason.
- A schedule runs as the member who last saved it; if that member is deactivated or loses the run permission, the
  occurrence is recorded as failed with a message to save the schedule again.
- A one-off schedule disables itself after its run (and after its retries).

## Connection and API key (D-115)

- Administrators (`financial_analyst.configure`) can store an organisation API key. It is encrypted with Fernet
  (key derived from `SECRET_KEY`) in `analyst_settings`, decrypted only when a request is made, never returned by
  any endpoint, never logged or audited (the audit records only the last four characters).
- Without an organisation key, the server's `ANTHROPIC_API_KEY` is used when `AI_ENABLED=true`.
- If `SECRET_KEY` changes, the stored key cannot be decrypted; the status says so and an administrator re-enters it.
- Availability also requires the organisation's AI switch (`ai.enabled`) and respects the monthly token limit
  (`ai.monthly_token_limit`); analyst usage is recorded in `ai_analyses`, so it counts towards the limit and appears
  in the AI usage report.
- Model choices come from `FINANCIAL_ANALYST_MODELS`; the administrator picks one in Settings.
- Without Claude, the agent shows why and does not queue anything; the rest of the hub is unaffected.

## Permissions

| Permission | Member | Administrator |
|---|---|---|
| `financial_analyst.view` — open the agent, see analyses, models, schedules, history | ✓ | ✓ |
| `financial_analyst.run` — request analyses and re-runs | ✓ | ✓ |
| `financial_analyst.upload` — upload and remove supporting files | ✓ | ✓ |
| `financial_analyst.schedule` — manage schedules | ✓ | ✓ |
| `financial_analyst.report` — generate and download Excel and PDF | ✓ | ✓ |
| `financial_analyst.configure` — API key, model, on/off, connection test | | ✓ |
| `financial_analyst.instructions.manage` — edit, restore, reset instructions and skills; create and remove skills | | ✓ |

## Data model (migrations 0012 and 0013)

| Table | Purpose |
|---|---|
| `analyst_settings` | One row per organisation: enabled, model, encrypted key, key hint, last test |
| `analyst_uploads` | Uploaded files: storage key, SHA-256, extracted rows (≤ 5,000 × 40), soft delete |
| `analyst_schedules` | Schedules with next/last run, retry state, last fingerprint, failure count, run-as member |
| `analyst_content_versions` | Organisation edits of the instructions and skills: key, version, content (NULL = built-in or removed), SHA-256, action, note, author. **Append-only** (migration 0013) |
| `analyst_runs` | Request, parameters, trigger, schedule occurrence and attempt, stages, instructions/skills SHA-256, data used and fingerprint, facts sent, Claude's tool calls, result, checks, model, tokens, duration, errors. **Immutable once finished** (trigger refuses update and delete) |

Migration 0011 is a placeholder: an earlier unreleased analyst (inside Financial Reporting, `fa_*` tables) used that
number. Migration 0012 drops those tables and their settings and permissions if present, creates the `analyst_*`
tables and enables the agent for existing organisations.

## Reports

- **Excel** (`SACCO_Financial_Analysis_<org>_<n>_<title>_<date>.xlsx`): Summary (header, AI note, executive
  summary, key metrics), Ratios, Budget, Cash forecast, Income statement, Financial position, Cash flow, Schedules,
  Scenarios, Assumptions, Tables (every section table), Risks, Recommendations, Checks and limitations. Numbers are
  numbers; text cannot run as a formula.
- **PDF**: header table, summary, key metrics, sections with tables, ratios, budget, cash forecast and shortfalls,
  the model in six-column blocks, risks, recommendations, assumptions, limitations, hypotheses, checks. Footer on
  every page: "Prepared by the Financial Analyst (AI, Claude)… Review before relying on it." Marked REVIEW unless
  every check passed.
- Stored through the deliverables framework with SHA-256; downloads are audited and verified.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `FINANCIAL_ANALYST_MODELS` | `claude-opus-5-5,claude-sonnet-5-5,claude-haiku-5-5` | Models offered in Settings |
| `FINANCIAL_ANALYST_TIMEOUT_SECONDS` | 300 | Per Claude request (30–900) |
| `FINANCIAL_ANALYST_MAX_OUTPUT_TOKENS` | 16000 | Per Claude response (2,000–20,000) |
| `FINANCIAL_ANALYST_MAX_TOOL_CALLS` | 10 | Data look-ups per analysis (0–30); then Claude must submit |
| `FINANCIAL_ANALYST_CONTENT_DIR` | `backend/financial-analyst` | Instructions and skills folder |
| Setting `financial_analyst.fiscal_year_start_month` | 1 | Financial year start (period rules, annual budget) |

## Testing

- `tests/test_analyst_content_checks.py`: loading, front matter, edits take effect, missing and duplicate files,
  skill selection (quick actions, keywords, includes, default, explicit), system prompt, every check.
- `tests/test_analyst_api.py`: end-to-end runs with a scripted provider (facts content, no member data, tools,
  stages, usage), revision round, remaining issues, untraceable metric, provider failure, tool limit, immutability,
  re-run with assumptions and compare, Excel and PDF, uploads, API key encryption and secrecy, member cannot
  configure, switch-off, isolation, read-only provider, free-text skill selection, agent disabled.
- `tests/test_analyst_schedules.py`: next-run times (daily, weekly, monthly, last day, once), validation and CRUD,
  run once and never twice (unique occurrence), unchanged data skipped, monitoring update, new data analysed,
  missed occurrences, retries then give up and reset, previous run still running, disabled and inactive owner,
  one-off disables itself, run now, period rule without data.
- `tests/test_analyst_instructions.py`: members read but cannot edit; edit is versioned and used by the next run
  (system prompt and recorded source/version); built-in file unchanged; append-only; seven kinds of invalid edit
  refused (nothing changes); warnings and parsed header; concurrent edit detected (409); history, view, restore,
  reset, restore of a reset; new skill created, selected by its keyword, included, protected while included, removed;
  preview with an unsaved draft; unusable stored edit falls back to built-in; per-organisation isolation.
- `src/test/financial-analyst.test.tsx`: formatting, quick action run, unavailable state, live stages, results and
  the seven model tabs with editable assumptions and re-run, settings (password field, member restriction), schedule
  creation, routing; Instructions page: line diff, check then save with note and base version, save blocked by
  errors, read-only for members with comparison and history, selection preview with the draft.

No test calls Anthropic. A live check with a real key is part of the release checklist.

## Known limitations

- Claude's figures are checked mechanically but not recalculated independently; a result that passes the checks can
  still contain a judgement error. People review results before relying on them.
- Traceability is checked for figures that cite accounts; derived figures are checked through their arithmetic.
- SASRA ratio thresholds in the instructions are indicative (2010 regulations) and must be checked against current
  requirements; the analyst never states compliance.
- Long models (many periods) are limited by the output token budget; quarterly or annual frequency suits long
  horizons.
- Not yet tested with a live Anthropic key in this repository's test suite (by design) — see the release checklist.
