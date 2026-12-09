# User guide: monthly bank reconciliation

For finance officers and accountants. Each step names the screen to use. Every action is recorded
in the Audit Trail with your name.

## Before you start
- Ask your administrator for an account. To set a password, use **Forgot password** on the sign-in
  page; the link in the email works once and expires after 30 minutes.
- The system never asks for internet banking passwords, PINs or one-time codes. Never type them anywhere.
- There are two roles. **Members** do all reconciliation work. **Administrators** also manage users,
  the organisation and settings. There is no approval step: whoever marks a reconciliation complete
  is recorded, with the date and any note.

## 1. Set up the bank account (once)
**Bank Accounts → Cashbook GL accounts:** add the cashbook G/L account (for example `20100`), with any
other codes Business Central uses for it (for example the bank account card `NCBA-OPS`, which is later
offered for journal files).
**Bank Accounts → New bank account:** bank, branch, account name and number, currency, the linked G/L
account and the opening balance.

## 2. Import the bank statement
**Import Centre → Upload a file**
1. Choose *Bank statement*, the bank account and the period.
2. Choose the file: Excel, CSV, PDF (scanned PDFs are read with OCR on your own server), MT940,
   camt.053, OFX or XML. The bank is detected automatically. The bank profiles are general (not yet
   checked against real statements), so check the mapping the first time.
3. **Map columns** if asked: point each field (date, description, debit, credit, balance…) at a
   column. Save the mapping and the next file in the same layout maps itself.
4. **Validate file.** The report shows errors, warnings and passed checks. A statement is accepted
   only when its opening balance, running balances and closing balance add up. Rows that are not
   transactions (totals, headings) are kept and shown as *skipped*, with the reason.
5. **Accept import.**

## 3. Import the cashbook
Same screen, *Cashbook*. Enter the cashbook opening and closing balance for the period. Exports from
Business Central (bank account ledger entries or G/L entries) are recognised; other systems use the
mapping step. Templates are under **Import Centre → Templates**.

Signs: everywhere in the system, **+ is money into the bank and − is money out**, on both the bank
statement and the cashbook. A KES 50,000 deposit is +50,000 on both sides.

## 4. Run matching
**Reconciliations → New reconciliation** (bank account and period), then **Run matching**.
- **Matches:** exact matches are confirmed by rule. *Suggested* and *group* matches need your
  decision: **Confirm** or **Reject**. A match is never confirmed just because descriptions look alike.
- **Unmatched:** tick items on both sides whose totals agree exactly, then **Match selected**. A reason
  is required.
- **Reverse** any match with a reason. Your decisions are kept when you run matching again.
- **Run history:** every run is kept and can be viewed read-only.

## 5. Work the exceptions
**Exceptions** tab (or **Exception Centre** across all accounts). Each unmatched item has a
classification (deposit in transit, unpresented payment, bank charge, direct credit, duplicate,
unidentified…) and the reason the rules chose it. You can:
- **Reclassify** (with a reason). Bank errors and cashbook errors are only ever set by a person.
- Add **notes**, and attach **evidence** (PDF, image, Excel, Word, CSV or text; files with macros are
  refused).
- **Resolve** an item, or reopen it. Open items carry forward to next month's reconciliation
  automatically.
- **Explain with AI** (if your organisation uses it): an explanation with facts, possible causes
  marked "not verified", and the evidence to look for. It never changes anything.

## 6. Balance and complete
**Reconciliation** tab. It shows the bank side (statement closing + deposits in transit − unpresented
payments ± bank errors) and the cashbook side (cashbook closing + bank credits not yet in the cashbook
− bank debits not yet in the cashbook ± cashbook corrections), and the remaining difference.
1. Review the **proposed adjustments** created from the classifications: **Accept** (one at a time or
   all), or **Reject** with a reason.
2. Use **Record adjustment** for a bank error or cashbook correction. Each needs a linked transaction
   or an attached document.
3. Items the system cannot interpret (unidentified items, discrepancies) get no automatic adjustment:
   they stay listed until explained.
4. When the difference is within 0.01 and nothing is waiting for a decision, **Mark complete** (with an
   optional note). The reconciliation is locked. **Reopen** needs a reason.

## 7. Reports and the Business Central journal
**Reports** tab (or the **Reports** page):
- **Excel reconciliation workbook** (13 sheets), **PDF reconciliation statement** (with a sign-off
  block for paper filing) and **PDF exception report**. Before completion they are marked DRAFT.
- **Business Central journal:** after completion. It holds journal lines for accepted bank charges,
  direct debits, direct credits and cashbook corrections, ready for **Edit in Excel** on Business
  Central's General Journals page. Enter the Business Central bank account No. and, optionally, the
  balancing G/L accounts. **Nothing is posted by this system**: review the lines and post them in
  Business Central yourself. Exporting the same lines twice shows a warning.
- Every file is kept with a checksum. "Out of date" means the reconciliation changed after the file
  was made: generate it again.

## 8. AI assistance (optional)
**AI assistance** tab or **AI Assistant** page: a summary, management commentary (with Copy text), an
analysis of long-outstanding items, and questions in a conversation. The figures shown beside every
answer come from the reconciliation, not from the AI. If an answer mentions an amount that is not in
the data, a warning says so. The AI cannot match, adjust, complete or post anything.

## Retention
Original statement and cashbook files are deleted after your organisation's retention period (default
about 7 years). Their imported rows, the reconciliations, evidence, reports and audit trail are kept.

## Getting help
- An import will not validate: open the validation report and read the first error; most are a
  wrong period, a wrong opening balance, or a column mapped to the wrong field.
- The difference will not clear: look at "Items with no adjustment" on the Reconciliation tab.
- Something looks wrong in a report: the Audit Trail shows who changed what, and when.

# Financial reporting

Open **Financial Reporting** in the sidebar. The dashboard shows a getting-started checklist until the first run.

## 1. Import the chart of accounts (once, and when it changes)
**Data Imports** → *Chart of accounts*. Export the chart of accounts from Business Central (No., Name, Account Type,
Income/Balance, Account Category). Check the column mapping, tick *Save as a reusable layout*, apply, and accept.
Heading and total accounts are recognised from this file and left out of trial balances.

## 2. Import the figures
- **Trial balance** for the reporting period: any two of opening balance, net change and balance at date (Business
  Central's trial balance export works). Choose *Actual*.
- **Comparative period**: the previous period's trial balance, also *Actual*.
- **Budget** (optional): budget amounts per account in the net change column; choose *Budget*.
- **G/L entries** instead of a trial balance: say whether the file includes earlier entries, or choose an opening
  balances dataset ending the day before the period.
- **Fixed asset register** and **loan portfolio** (optional) for the property and equipment and loan schedules and the
  non-performing loan ratio. Do not include member names.
Errors must be fixed before accepting; warnings (for example debits not equal to credits) are carried into the run.

## 3. Map the accounts
**Account Mapping** → *Suggest mappings for unmapped accounts*. Review every suggestion (low confidence first), change
any line from the drop-down, then confirm. If an account moves to another line from a date, use *Change from a date*.

## 4. Generate the statements
**Reporting Runs** → choose a period preset or any period, the dataset, and check the comparative, budget, register and
portfolio that were chosen for you. Add a branch or dimension filter for a segment report. *Generate statements*.

## 5. Review and analyse
In the run: the statements (expand a line to see its accounts; select an account to see the rows of your file),
supporting schedules, variance analysis, indicators and segment results. Fix the causes of high-severity exceptions
(usually mapping) and generate a new run; record review notes on the rest.

## 6. Commentary and AI (optional)
On *AI assistant and commentary*, generate a summary or a draft commentary, then *Use in commentary* and edit it. Each
section shows whether it is AI-generated or written by a person; that label is printed in the reports too.

## 7. Export
On *Reports and exports*, generate the Excel pack or a PDF. A run with high-severity exceptions prints as PRELIMINARY.
Nothing is posted to Business Central.

## Financial Analyst agent (Release 3)

The Financial Analyst answers financial questions with Claude, using your imported accounting data.

## 1. Before you start
- Import a chart of accounts and at least one trial balance in **Financial Reporting › Data Imports** (a budget, an
  earlier period, a loan portfolio and a fixed asset register make the analysis richer).
- An administrator opens **Financial Analyst › Settings**, adds an Anthropic API key (or relies on the server's key),
  chooses the model and clicks **Test connection**.

## 2. Ask
Open **Workspace**. Type a request ("Analyse November against budget and explain the main variances") or pick a quick
action. **Options** lets you choose the period, the forecast horizon, the model frequency, scenarios and uploaded
files. Click **Run analysis**: the stages appear as they happen. You can leave the page; the analysis carries on.

## 3. Review
- **Results**: summary, key metrics (each labelled actual, budget, estimate or projected), sections with charts and
  tables, ratios with formulas, budget variances, cash forecast with shortfall warnings, risks, recommendations,
  limitations and hypotheses.
- **Three-statement model**: assumptions, income statement, financial position, cash flow, supporting schedules,
  scenarios and model checks. Change an assumption and click **Re-run with these assumptions**: a new analysis is
  created; the original stays unchanged.
- **Checks and audit**: the integrity checks, the data used, the skills and Claude's data look-ups. "Check issues"
  means some checks still failed: review those figures before relying on them.

## 4. Export, compare, schedule
- **Excel** or **PDF** on the analysis page. Reports say they were prepared by AI and need review.
- **History**: tick two analyses and click **Compare**.
- **Schedules**: for example the management report monthly on the 5th at 07:00 on the previous month's data; choose
  whether to skip or send a short update when nothing has changed.

## 5. Your own files
**Data** lets you upload spreadsheets or CSV files (plans, management accounts, schedules) and include them in a
request. Do not upload member personal data.
## 6. Change how the analyst works (administrators)
**Instructions** shows the global instructions and each skill. Open a file, edit the text, click **Check**, then
**Save** and write a short note (for example "Liquidity minimum updated per SASRA circular"). The next analysis uses
it. **Compare with built-in** shows what you changed; **History** lets you view or restore any earlier version;
**Reset to built-in** returns to the shipped file. **Try selection** shows which skills a request would load before
you run it. **New skill** adds your own procedure (give it keywords so requests can select it). A change that would
stop analyses from working cannot be saved.
## Financial analyst in Financial Reporting

The financial analyst works on the reporting runs you already generate. Nothing it shows is estimated by AI.

1. **Financial Intelligence** (Financial Reporting menu): choose **Analyse now**. The latest data is analysed; the page shows the key figures, trends, budget performance, indicators, risks, positive developments and the forecast. Monitoring shows the last successful analysis, the period covered and whether new data has arrived.
2. **Monitoring**: every analysis is kept. A check that finds no new data says so and changes nothing. Open observations show how many analyses they have appeared in and whether they worsened or improved; resolved ones say in which analysis they cleared. Under **Schedule**, switch on daily, weekly or monthly analysis (the server must run the scheduler). Under **Indicator definitions**, see or change how each ratio is calculated.
3. **Forecasts & Scenarios**: prepare a forecast from the latest run. Assumptions are derived from your figures and each says how. Change any value (for all scenarios or one) and save: a new version is kept beside the old one. **Three statements** shows the actual period beside each projected period; **Integrity checks** confirms each period balances. **Monitor this forecast** makes monitoring warn about projected cash shortfalls.
4. **Financial Analyst**: ask questions such as "What happens if loan repayments decline by 10%?". Answers separate facts from interpretation, cite the figures used, and offer buttons (for example to generate a report). "Data the analyst used" lists the tools it called.
5. **Analysis pages** (from Monitoring or the dashboard): budget detail, commentary (write your own or draft with AI, then edit; the origin is shown in reports) and **Management reports**: performance, budget, cash flow, liquidity, forecast, scenario, executive summary, board pack, risk, the analysis workbook and the three-statement model.

Thresholds (for example the liquidity minimum) and the switches for automatic analysis, AI commentary and email alerts are in **Settings** (`financial_reporting.analyst.*`). Regulatory thresholds and indicators are illustrative: check them against current SASRA requirements.
