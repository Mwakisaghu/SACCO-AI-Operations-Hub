# Financial Analyst agent

_Agent code `financial_analyst` · URL `/agents/financial-analyst` · API `/api/v1/agents/financial-analyst` · version 1.0.0-rc.1 (hub 1.2.0-rc.1)_

The Financial Analyst is a Claude-powered FP&A analyst for the SACCO. A user asks in plain language (or picks a quick
action); the application supplies the facts; **Claude performs the analysis, the calculations, the forecasting, the
three-statement modelling and the report writing**; the application checks the result, stores it unchanged and turns
it into Excel and PDF reports. Analyses can be scheduled.

It is independent of the Financial Reporting agent's code (D-113). It reads the data Financial Reporting has
imported, read-only, and never uses Financial Reporting's calculation engine, services or templates. The embedded
Financial Reporting analyst is documented separately below.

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

Migration 0011 creates the embedded analyst's `fa_*` tables. Migration 0012 creates this agent's tables alongside
them and enables the independent agent for existing organisations; migration 0013 adds the append-only content history.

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
# Financial analyst in Financial Reporting (FP&A) — Financial Reporting agent, release 1.1.0-rc.1 (hub 1.2.0-rc.1)

The financial analyst is a layer of the Financial Reporting agent. It is not a separate application and it does
not rebuild the reporting module. It reuses the reporting engine, its immutable runs, the saved account mappings
and template, the platform AI service, the job runner and the deliverables framework. Platform rule: agents never
import each other, so the analyst lives inside the agent (`backend/app/agents/financial_reporting/analyst/`).

**The reporting engine stays the source of truth.** Indicators, budget figures, observations and forecasts are
calculated by deterministic Decimal code. Claude interprets those figures. It reaches data only through read-only
tools, and it cannot change data, save forecasts, run reports or approve anything.

## 1. What it does

| Capability | Where | How |
|---|---|---|
| Financial performance analysis | `domain/analysis.py` | Key figures (income, expenditure, surplus, assets, deposits, loans, cash, institutional capital), comparison with the run's comparative period, rule-based observations with evidence |
| Indicators (KPIs) | `domain/kpis.py` | ROA, ROE, net interest margin, yield on loans, cost of funds, operating expense ratio, cost to income, loan to deposit, liquidity, institutional capital to assets, PAR 30/90 (loan-level), NPL ratio, provision coverage. Formulas are configurable per organisation, documented, annualised and use average balances. Regulatory indicators are marked **unverified** |
| Budget against actual | `domain/analysis.py` | Variance and percentage by line with the contributing accounts; favourable or unfavourable; significant variances; year to date against an imported **annual** budget, with utilisation and a straight-line year-end projection; balance-sheet budget (loans, deposits, PPE) when the budget has those accounts |
| Three-statement model and forecasts | `domain/forecast.py` | Assumption-driven, balanced double-entry postings per projected period, prepared by the **same** reporting engine as the actuals (see §3) |
| Scenarios | `domain/forecast.py` | Base, optimistic, pessimistic (illustrative presets) and management-defined scenarios; adjustments and overrides saved with the forecast |
| Continuous monitoring | `services/monitoring.py` | Daily, weekly or monthly schedules on the job runner; automatic analysis of newly imported data; observation tracking (new, continuing, worsened, improved, resolved); "no new data" checks that change nothing |
| Management intelligence | `ai.py` | Claude analyst conversation with tools; AI commentary on each analysis (editable and labelled); forecast explanations |
| Management reports | `reports/` | Nine PDF reports and two Excel workbooks (see §6) |

## 2. Data flow

```
Imports (validated) → Reporting run (engine, immutable)
        │                        │
        │                        ├─► Analysis snapshot: figures, KPIs, budget, observations (deterministic)
        │                        │        └─► Monitoring analysis (immutable) + observation tracking
        │                        │                 └─► AI commentary (optional, labelled) → editable commentary
        │                        └─► Forecast (immutable, versioned): assumptions → postings → engine per period
        └─ new data → automatic analysis (when switched on and reporting is set up)
Management reports ◄─ analysis + forecast + commentary (deliverables, SHA-256)
Claude analyst ◄─ read-only tools over runs, analyses, forecasts, the projection engine
```

## 3. The three-statement forecast (D-124)

1. **Starting position**: the base run's closing statement of financial position. A forecast refuses to start
   from a position that does not balance.
2. **Assumptions** are derived from the actual period, and each one records the calculation it came from. For
   example, "Interest income 3,712,500.00 for the period, annualised, divided by average gross loans
   75,790,000.00". When the run has a budget, income and expenses can be based on the budget instead
   (`basis = budget`). If the data cannot support an assumption, the forecast says so. For example, a trial
   balance with net movements has no gross loan repayments; the forecast states this and the repayment rate
   defaults to 0.
3. **Postings.** For every projected period each driver becomes balanced postings at report-line level:

   | Driver | Debit | Credit |
   |---|---|---|
   | Interest income: yield × gross loans at the start × months/12 | Cash | Interest income |
   | Interest expense: cost of funds × deposits, savings and borrowings | Interest expense | Cash |
   | Fees, other income, personnel, administrative, other expenses (monthly amounts, with growth) | Cash / expense | income / Cash |
   | Impairment: rate × gross loans | Impairment | Loan loss allowance |
   | Depreciation: rate × property and equipment | Depreciation | Property and equipment |
   | Tax: rate × surplus before tax (nil on a deficit) | Tax | Cash |
   | Disbursements / repayments (repayment rate × change %) | Loans / Cash | Cash / Loans |
   | Deposit, savings, share capital growth; one-off savings withdrawal | Cash | Liability or equity |
   | Capital expenditure, borrowings repaid, dividends | PPE / Borrowings / Retained earnings | Cash |

4. **Engine.** Each period's line-level trial balance goes through `domain/engine.build()`, the same function
   that prepares the actual statements. The engine produces the projected statement of comprehensive income,
   statement of financial position, indirect cash flow and changes in equity. It also checks that the trial
   balance and the statement of financial position balance, and that the cash flow reconciles to cash.
5. **Closing.** At each period end the income statement closes into retained earnings, so the surplus flows
   into equity and the next period starts from the projected closing position.

Cash is never a plug: it is the result of the postings. Projected cash can therefore fall below zero, which is
reported as a shortfall. Rates are annual and applied pro rata to balances at the start of each period. Every
posting is rounded to the cent and every posting is stored (traceability). Lines without a driver are held at
their closing balance and listed as limitations.

## 4. Monitoring (D-126)

One analysis runs these steps:
1. **Find the data.** It takes the latest accepted actual dataset. It reuses the reporting run whose inputs are
   identical (same input fingerprint), or creates a run with the inputs a person would choose: the comparative,
   plus the budget, register and portfolio for the same period.
2. **Fingerprint.** It fingerprints the run's inputs, the indicator definitions, the thresholds and the watched
   forecast. If the fingerprint is unchanged since the last completed analysis, the check is recorded as
   **`no_new_data`**: nothing is re-analysed and no observation changes.
3. **Analyse.** It runs the deterministic analysis and tracks the observations against the open ones. The
   analysis is stored and is immutable (database trigger).
4. **Commentary (optional).** It drafts AI commentary into empty sections when AI is available and the
   organisation setting is on.
5. **Alerts (optional).** It emails administrators about new high-severity risks when the setting is on and
   SMTP is configured. The alert is audited either way.

Automatic analysis of new data starts only once reporting is set up (at least one run exists). It creates a run
only when every account with figures is mapped; otherwise the analysis is `not_possible` and names the unmapped
accounts.

Triggers: **Analyse now** (web or API), schedules, accepting new data (`auto_analyse_on_import`), and the command
line.

## 5. Claude (D-111, D-127)

Platform extension: an `AITask` may declare read-only `tools` (`AITool`). The platform AI service runs the
conversation as follows:
- The model receives the task's context, the data tools and an *answer tool* whose input schema is the
  structured answer.
- Every tool call is validated and executed in a separate **READ ONLY** transaction. A write fails, and a failing
  tool returns an error to the model.
- The model may make up to `AI_MAX_TOOL_CALLS` tool calls (default 8, and at most each task's own limit). After
  that the answer tool is forced.
- Cited references are checked against the context **and** every tool result; references found in neither are
  removed. Amounts found in neither raise a warning.
- Everything sent and returned is stored in `ai_analyses.context` (`tool_calls`). Input and output tokens are
  summed, and the call is audited with the tool names.

| Task | Subject | Tools |
|---|---|---|
| `analyst_chat` | the organisation (`financial_reporting.analyst`, subject id = organisation id) | `get_statements`, `get_indicators`, `compare_runs`, `budget_variance`, `get_cash_flow`, `get_schedule`, `get_trend`, `get_observations`, `get_forecast`, `run_scenario` (projection engine, not saved) |
| `analysis_commentary` | a monitoring analysis | none (the analysis is the context) |
| `forecast_commentary` | a forecast | none |

Answers keep facts, interpretation and recommendations apart. Items without citations are removed. Suggested
actions are buttons for a person to take: generate a report, save a scenario as a forecast, or open a page.

Sent to Anthropic: figures, line and account names, indicator values and definitions, observations and
forecast assumptions. Never sent: people's names, member numbers, individual loans or assets, or uploaded files.

## 6. Reports (D-128)

Generated from a completed analysis (and a forecast where needed) through the deliverables framework. Each file
is stored with SHA-256 and its download is audited. When commentary changes, earlier files are marked out of date.

| Kind | Content |
|---|---|
| `performance_pdf` | Monthly/quarterly/annual financial performance report (title by period length): executive summary, key figures, income and expenditure, key movements, indicators, budget, cash flow, risks and opportunities, recommendations |
| `budget_pdf` | Budget against actual, contributing accounts, year to date against annual budget, balance-sheet budget |
| `cash_flow_pdf`, `liquidity_pdf` | Cash flow statement and analysis, liquidity position and trend, forecast cash (if a forecast exists) |
| `forecast_pdf` | Scenario summary, assumptions with their basis, integrated three-statement model |
| `scenario_pdf` | Scenario comparison by period, scenario inputs (illustrative) |
| `executive_summary_pdf` | Key figures, indicators, top risks, recommendations |
| `board_pack_pdf` | Everything above, including the statement of financial position and the forecast |
| `risk_pdf` | Observations with evidence, observation history, validation exceptions |
| `analysis_workbook` | 12 sheets: summary, key figures, indicators, budget, full-year budget, cash flow, observations, trend, forecast, commentary, limitations, sources |
| `model_workbook` | Assumptions by scenario; for each scenario the projected income statement, financial position and cash flow by period beside the actual period; postings (base); integrity checks |

Every report includes the organisation, period, currency, analysis, run, forecast, preparation date and
validation status. It also includes **data limitations and assumptions** and **sources and traceability**
(fingerprints, datasets).

## 7. API (all under `/api/v1/agents/financial-reporting/analyst`)

| Method | Path | Permission |
|---|---|---|
| GET | `/overview` | analyst.view |
| POST | `/analyses` (run now; 202 with the operation run) | analyst.run |
| GET | `/analyses`, `/analyses/{id}` | analyst.view |
| GET | `/observations?status=open\|resolved` | analyst.view |
| GET | `/runs/{run_id}/analysis` (computed on request) | analyst.view |
| GET | `/trend`, `/compare?run_a=&run_b=` | analyst.view |
| GET / PUT / POST | `/analyses/{id}/commentary`, `/analyses/{id}/commentary/{section}`, `/analyses/{id}/commentary/from-ai` | view / run / run |
| GET / PUT | `/monitoring`, `/monitoring/schedule` | view / analyst.manage |
| GET / PUT / POST | `/kpi-definitions`, `/kpi-definitions/reset` | view / manage / manage |
| GET / POST | `/forecasts`, `/forecasts/preview` | view / run |
| GET / POST | `/forecasts/{id}`, `/forecasts/{id}/revise` | view / run |
| PUT | `/forecast-watch` | analyst.manage |
| GET | `/report-kinds`, `/reports`, `/analyses/{id}/reports` | analyst.view |
| POST | `/analyses/{id}/reports` | analyst.run |
| GET | `/api/v1/agents/financial-reporting/reports/{id}/download` (existing) | report.view |
| POST | `/api/v1/ai/tasks/financial_reporting/{analyst_chat\|analysis_commentary\|forecast_commentary}` (existing platform route) | ai.use |

Both roles hold every analyst permission (D-057). There is no approval or maker-checker step.

## 8. Configuration

Environment (server), in `.env`:

| Variable | Default | Purpose |
|---|---|---|
| `AI_ENABLED` | `false` | Turn on AI assistance (the analyst works without it) |
| `ANTHROPIC_API_KEY` | (empty) | Anthropic key; only in `.env`, never in code or logs |
| `AI_MODEL` | `claude-sonnet-5-5` | Model for every AI task |
| `AI_MAX_OUTPUT_TOKENS` | `2000` | Default answer size (analyst tasks set their own: 3,500–5,000) |
| `AI_MAX_TOOL_CALLS` | `8` | Most tool calls per analyst answer (1–20) |
| `AI_TIMEOUT_SECONDS` | `60` | Per request |
| `JOB_MODE` | `background` | `worker` with `run-worker` for several API instances |

Organisation settings (Settings in the app, namespace `financial_reporting.analyst.*`):
- `auto_analyse_on_import` (true), `ai_commentary` (true), `email_alerts` (false).
- Thresholds: `movement_threshold_percent` 10, `budget_variance_threshold_percent` 10,
  `cash_decline_threshold_percent` 20, `liquidity_minimum_percent` 15\*, `capital_minimum_percent` 8\*,
  `loan_to_deposit_maximum_percent` 100, `par30_maximum_percent` 10\*, `npl_maximum_percent` 5\*,
  `cost_to_income_maximum_percent` 80.

\* Illustrative: check against the current SASRA requirements.

Platform settings: `ai.enabled` and `ai.monthly_token_limit` (existing).

## 9. Scheduled analysis

- `python -m app.cli run-scheduler` ticks every minute and queues due schedules and new-data analyses. With
  `JOB_MODE=worker` the runs wait for the worker; otherwise the scheduler executes them itself. Add `--once` to
  run one tick (for example from cron or Windows Task Scheduler).
- `python -m app.cli run-worker` also ticks the scheduler, unless `--no-scheduler` is given.
- Docker Compose: the `scheduler` service runs `run-scheduler`.
- `python -m app.cli run-financial-analysis --organisation CODE [--email USER]` runs one analysis now.

## 10. Limitations

- Indicator definitions, loan classification and thresholds are configurable and unverified. No regulatory
  compliance is claimed.
- Forecast defaults come from one actual period. Growth rates default to 0 unless they can be derived from the
  data. Gross loan flows need G/L entries or a trial balance with both debit and credit columns.
- The year-to-date analysis assumes the accounting system closes income and expense accounts at the financial
  year end.
- Email alerts need SMTP. In-app observations always appear.
- Live Claude behaviour is not tested here: the tests use a scripted stand-in provider (release checklist
  R2.1-4).
