# Financial Analyst (FP&A) — Financial Reporting agent, release 1.1.0-rc.1 (hub 1.2.0-rc.1)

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

## 3. The three-statement forecast (D-115)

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

## 4. Monitoring (D-117)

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

## 5. Claude (D-111, D-118)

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

## 6. Reports (D-119)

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
