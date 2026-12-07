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
