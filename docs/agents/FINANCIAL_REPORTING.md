# Financial Reporting agent

The second agent of the SACCO AI Operations Hub (hub release **1.1.0-rc.1**, agent version 1.0.0-rc.1). It prepares
SACCO financial statements, the trial balance, supporting schedules and variance analysis from accounting-system
exports (Microsoft Dynamics 365 Business Central, NAV or others), validates them, and produces Excel and PDF reports.
Claude can explain the results and draft commentary; it never produces a figure.

**It never posts journals or changes anything in Business Central.** Every figure comes from a deterministic Decimal
engine and can be traced to a row of an imported file.

Workflow: **Upload data → Map accounts → Validate → Configure the report → Generate → Review → Analyse → Export.**

## 1. What it reuses

| Platform service | Used for |
|---|---|
| Agent manifest and registry | permissions, settings, routes, AI tasks, the Operations Centre entry |
| Import pipeline (upload → map → validate → accept) | all six import types; every source row kept with status and reasons; saved column layouts (Mapping Studio) |
| Deliverables framework | stored reports with SHA-256 checksums, audited downloads, immutable rows |
| AI service | tasks, guardrails (cited references, amounts), conversations, monthly token limit, usage |
| Audit trail, storage, retention, two roles, organisation isolation | unchanged |

New shared modules created for this agent and also used by Bank Reconciliation: `platform/pdf.py` (PDF styles, page
numbering, marks), `platform/xlsx.py` (safe Excel cells) and `platform/ingestion/templates.py` (downloadable import
templates).

## 2. Data it imports

| Import type | Contents | Becomes |
|---|---|---|
| Chart of accounts | No., Name, Account Type, Income/Balance, Account Category, Subcategory, Blocked | the organisation's chart (each import updates it; audited) |
| Trial balance or budget | per account (and dimension): any two of opening balance, movements (net change or debit/credit), closing balance; debit/credit columns or one signed column | a **dataset** (actual or budget) for a period |
| G/L entries | entry no., posting date, account, document, description, debit/credit or signed amount, dimensions | a dataset; opening balances from earlier entries in the file, or from a dataset ending the day before |
| Fixed asset register | cost and accumulated depreciation at start and end, additions, disposals, charge, proceeds per asset | the property and equipment schedule and the investing cash flows |
| Loan portfolio | loan no., member no. (no names), product, branch, balance, days in arrears, classification, provision | the loan schedule, classification and non-performing loan ratio |
| Account mappings | account no., line code, effective from/to | confirmed mappings (for example copied from another organisation) |

This table covers the data sources the specification lists: income statement and balance sheet data, bank and cash,
receivables and payables, loans, member deposits, equity, opening and comparative balances are all **account balances**
(a trial balance dataset); detailed trial balances and G/L exports are G/L entries.

**Column names.** Header aliases include the names Business Central uses (No., Name, Account Type, Income/Balance,
Account Category, Net Change, Balance at Date, Entry No., Posting Date, G/L Account No., Debit Amount, Credit Amount,
Global Dimension 1 Code). The chart-of-accounts values were checked against Microsoft's documentation (account types
Posting, Heading, Total, Begin-Total, End-Total; categories Assets, Liabilities, Equity, Income, Cost of Goods (Sold),
Expense). **No export from your Business Central has been tested yet**: confirm the mapping on the first upload and
save it as a layout.

**Import checks** (an error blocks acceptance, a warning is kept and shown again in runs): required fields, amounts,
dates, the same account and dimensions twice (error), closing ≠ opening + movements (error), total and heading accounts
(excluded as skipped rows using the chart of accounts), accounts not in the chart (warning), debits ≠ credits (warning;
runs report the difference), currency, a file already accepted (error), a period in the future (refused), G/L entries
outside the period, duplicate entry numbers, asset and loan duplicates, register roll-forward.

## 3. Account mapping and the template

**Mapping.** Each posting account maps to one *line* of the reporting template, with optional effective dates
(periods may not overlap). A run uses the mapping in force at its period end; comparative figures use the mapping at
the comparative period end. **Suggestions** come from rules on the chart of accounts category and the account name
(no AI): high, medium or low confidence, always stored as *suggested* and flagged by every run until a person confirms
them. Mappings can be exported to CSV and imported back.

**Template.** The built-in default (`sacco-standard@1`) is an IFRS-style SACCO structure: 35 lines accounts map to, the
totals that tie them together, 14 schedules, 5 indicators and a loan classification. An organisation can rename lines
on the Reporting Template page or change the whole structure (as JSON). Every save is validated first (each line counted
once in the main totals, no loops, cash flow attributes complete, every equity line in a column) and becomes a new
version; runs keep a snapshot of the version they used.

**Regulatory content is unverified.** Loan classification bands (0/31/91/181/361 days), the non-performing classes
(Substandard, Doubtful, Loss), the absence of provision rates, and the indicators are illustrative defaults. Check
them against the current SASRA requirements. Nothing claims regulatory compliance.

## 4. How the statements are calculated

Balances are signed debit-positive internally. Presentation: in the statement of financial position, assets are
debit-positive and liabilities and equity credit-positive; in the statement of comprehensive income income is positive
and expenses negative (shown in brackets). Totals are plain sums of their lines.

| Statement | Method |
|---|---|
| Financial position | closing balances by line; the **unclosed surplus** line holds the closing balances of all income statement accounts, so the statement balances before the year-end close. Columns: current, start of period, comparative |
| Comprehensive income | movements for the period by line; year to date from the closing balances of income statement accounts; comparative and budget |
| Cash flows (indirect) | surplus before tax, add back non-cash lines (depreciation, impairment), movement in every other balance sheet line by its cash flow category (operating, investing, financing, tax), dividends and other reserve movements as the residual of equity after the surplus. With a fixed asset register: purchases and proceeds from the register and the gain or loss on disposal moved out of operating. The total is reconciled to the movement in cash and cash equivalents; any difference is an exception |
| Changes in equity | by equity column: opening, surplus for the period (retained earnings), credits and debits posted, other movements (residual), closing |
| Trial balance | opening, movements and closing debits and credits per account, totals and differences |

Not prepared, with the missing data named, when the dataset lacks what a statement needs (for example no opening
balances: no cash flow).

**Comparisons.** Change = current − comparative. Change % is the change in *size* (so a 50% rise in an expense shows
+50%); it is left blank as "n/m" when the comparative is zero or the sign changed. Budget variance = actual − budget
(favourable when positive, in the credit-positive presentation). A movement is *significant* when it reaches both the
materiality amount and the percentage in Settings. Filters on branch, department, cost centre or global dimensions
give a segmented run; an unfiltered run with dimensions also shows results by the first dimension that has more than one
value.

## 5. Validation exceptions

Every exception has a category, severity, description, account or line, amount, source rows and suggested steps.
Nothing is ever adjusted to make a statement balance.

| Category | When |
|---|---|
| Trial balance out of balance | debits ≠ credits (opening, movements or closing) |
| Statement of financial position out of balance | at the period end, the start or the comparative date |
| Unmapped account · Invalid mapping · Mapping not reviewed | an account with figures has no line, a line that no longer exists, or an unconfirmed suggestion |
| Inconsistent classification | the chart says income statement but the line is in the balance sheet (or the reverse), or the category differs from the line's nature |
| Unexpected debit/credit balance | an asset with a credit balance, an expense that moved as a credit, etc. (contra accounts such as accumulated depreciation and provisions are excepted) |
| Opening balance differs from prior closing | when the comparative ends the day before; retained earnings and income statement accounts are compared together because of the year-end close |
| Closing balance does not roll forward | opening + movements ≠ closing |
| Cash flow does not reconcile | to cash and cash equivalents |
| Closing entries included | every income statement account closes at zero: the export includes the year-end closing entries |
| Supporting schedule does not agree | loan portfolio or provisions vs the ledger, register net book value vs the ledger |
| Invalid period · Missing data · Missing comparative · Account not in the chart · Balance on a heading/total/blocked account | as named |

A run with high-severity exceptions has the status *completed with exceptions* and its reports are marked PRELIMINARY.
People record review notes on exceptions (audited); a note never changes a figure.

## 6. Runs

A run takes an actual dataset and optionally a comparative dataset, a budget, a fixed asset register, a loan portfolio
and dimension filters. It stores its inputs, the template and mapping snapshots, the complete results and an input
fingerprint. **Runs cannot be changed or deleted** (database trigger): correct the data or mappings and create a new
run. A run with identical inputs to an earlier one says so.

## 7. AI assistance

Five tasks through the platform AI service, inside the run workspace: performance summary, significant movements,
data quality and exceptions, draft management commentary, and questions (with conversations). The context is built
from the run's stored results only (lines with up to five contributing accounts, schedule totals, indicators, segments,
exceptions); it contains no organisation details, people, member numbers, individual loans or file contents.
References an answer cites that were not in the data are removed; amounts not in the data are flagged. Answers are
labelled AI-generated. A draft commentary is copied into the editable commentary only when a person chooses; each
section then shows *AI-generated, not edited*, *AI-generated, edited by a person* or *Written by a person*, including
in exported reports. Everything else works when AI is switched off or unavailable.

## 8. Reports

| Kind | Contents |
|---|---|
| Excel reporting pack | 12 sheets: cover, financial position, comprehensive income, cash flows, changes in equity, trial balance, schedules, variance, indicators and segments, validation, commentary, source references. Account rows grouped under each line |
| PDF financial statements | the four statements, commentary, validation status |
| PDF consolidated pack | statements, schedules, trial balance, variance, validation |
| PDF trial balance · schedules · variance analysis · validation report · management commentary | as named |

Every report shows the organisation, reporting and comparative periods, currency, preparation date, run, template,
filter and validation status, and is rebuilt from the run's stored results. File names:
`SACCO_<Report>_<ORGCODE>_<period>_Run<n>[_PRELIMINARY].<ext>`. A stored report is marked out of date when
commentary or review notes change afterwards.

## 9. Settings

| Key | Default | Meaning |
|---|---|---|
| `financial_reporting.fiscal_year_start_month` | 1 | first month of the financial year (period presets) |
| `financial_reporting.balance_tolerance` | 0.00 | largest difference treated as balanced |
| `financial_reporting.variance.materiality_amount` | 0.00 | smallest movement marked significant |
| `financial_reporting.variance.significant_percent` | 20 | percentage from which a movement is significant |

No new environment variables. The AI variables (`AI_ENABLED`, `ANTHROPIC_API_KEY`, …) apply to every agent.

## 10. API

Mounted at `/api/v1/agents/financial-reporting`. Interactive documentation: `/docs` on the backend (development).

| Method and path | Purpose |
|---|---|
| `POST /imports` (multipart: kind, file, period_start, period_end, dataset_kind, label, includes_history, opening_dataset_id, as_at, profile_id) | upload |
| `GET /imports`, `GET /imports/{id}`, `GET /imports/{id}/rows`, `GET /imports/{id}/file` | list, detail, rows, original file |
| `POST /imports/{id}/mapping`, `POST /imports/{id}/accept`, `POST /imports/{id}/discard` | map and validate, accept, discard (reason) |
| `GET /import-types`, `GET /templates/{kind}.{xlsx\|csv}` | import types, blank templates |
| `GET /datasets`, `GET /datasets/{id}`, `GET /datasets/{id}/accounts/{account_no}` | datasets, dimension values, drill-down to source rows and G/L entries |
| `GET /asset-registers`, `GET /loan-portfolios` | accepted registers and portfolios |
| `GET /mappings?as_at=`, `POST /mappings`, `POST /mappings/suggest`, `POST /mappings/confirm`, `DELETE /mappings/{id}`, `GET /mappings/export.csv` | account mapping |
| `GET /template`, `GET /template/versions`, `PUT /template`, `POST /template/reset` | reporting template |
| `POST /runs`, `GET /runs`, `GET /runs/{id}` | reporting runs |
| `GET /runs/{id}/exceptions`, `POST /runs/{id}/exceptions/{exc}/review` | validation exceptions and review notes |
| `GET /runs/{id}/commentary`, `PUT /runs/{id}/commentary/{section}`, `POST /runs/{id}/commentary/from-ai` | commentary |
| `GET /report-kinds`, `POST /runs/{id}/reports`, `GET /runs/{id}/reports`, `GET /reports`, `GET /reports/{id}/download` | reports |
| `GET /overview`, `GET /periods/presets` | dashboard, period presets |
| `POST /api/v1/ai/tasks/financial_reporting/{task}` | AI tasks (platform route): `summarise_performance`, `explain_movements`, `review_data_quality`, `management_commentary`, `ask_financials` |

## 11. Database (migration 0010)

`fr_accounts`, `fr_datasets`, `fr_balances`, `fr_gl_entries`, `fr_asset_registers`, `fr_fixed_assets`,
`fr_loan_portfolios`, `fr_loans`, `fr_templates`, `fr_account_mappings`, `fr_runs` (immutable), `fr_exceptions`,
`fr_commentary`; reports in the shared `generated_reports`. The migration enables the agent for existing
organisations (an administrator can disable it) and is fully reversible.

Statements, statement lines, schedules and comparative data are stored inside each run's result document rather than
in separate tables (D-104): they are never queried across runs, and one immutable document is the simplest exact record
of what was reported.

## 12. Limitations and what has not been tested

- No real Business Central (or NAV) export has been imported yet; the aliases are suggestions.
- Regulatory content (classification, non-performing classes, indicators) is unverified; no SASRA return is produced.
- Multi-currency: amounts are not converted; a currency other than the organisation's is rejected.
- Consolidation of several companies is not supported (one organisation's ledger per run).
- The cash flow splits operating, investing and financing by template line; it cannot tell, for example, interest
  paid from principal within one liability line.
- Live Claude answers have been exercised only with a stand-in provider here.
