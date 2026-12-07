# Reports and Business Central outputs (Phase 7)

Every output is built by deterministic code from the same data the screens show
(`agents/bank_reconciliation/reports/data.py`): figures from the Phase 5 calculation engine, lists from
the matching and exception services. Nothing in a report comes from AI, except the optional management
commentary, which is clearly labelled as AI-written and included only while it is up to date.

## 1. Outputs

| Output | Format | When | File name |
|---|---|---|---|
| Reconciliation workbook | Excel, 13 sheets | Any matched reconciliation | `SACCO_Bank_Reconciliation_<Bank>_<Account>_<Period>.xlsx` |
| Reconciliation statement | PDF, A4 portrait | Any matched reconciliation | `SACCO_Bank_Reconciliation_Statement_<Bank>_<Account>_<Period>.pdf` |
| Exception report | PDF, A4 landscape | Any matched reconciliation | `SACCO_Exception_Report_<Bank>_<Account>_<Period>.pdf` |
| Business Central general journal | Excel (with a Read me sheet) or CSV | **Completed** reconciliations only | `SACCO_BC_General_Journal_<Bank>_<Account>_<Period>.xlsx` / `.csv` |

`<Period>` is `2026-10` for a calendar month, otherwise `20261001-20261015`. Files for a reconciliation
that is not complete end in `_DRAFT` and are marked DRAFT inside (a heading line in every sheet; a
watermark on every PDF page). Names use letters, digits and hyphens only.

Every report shows: organisation, bank, bank account, currency, reconciliation period, preparation date
(organisation time zone), prepared by, run ID, preparation status, and review and approval status
("Marked complete by … on …. No separate approval step is used.", D-058).

## 2. Workbook sheets

| Sheet | Content |
|---|---|
| 01_Summary | Engine figures (closing balances, adjusted balances, difference, precision, balanced), counts, what still blocks completion, notes, optional AI commentary |
| 02_Matched | Exact, confirmed, group and manual matches with rule, score, both sides, differences, reviewer |
| 03_Bank_Unmatched / 04_Cashbook_Unmatched | Open and resolved items of the current run, with classification, reason, age, flags, adjustment, notes |
| 05_Deposits_Transit … 09_Duplicates | Open items by classification (07 holds bank charges and direct debits; 09 both duplicate kinds). Items carried from an earlier period appear under the classification they had when first raised |
| 10_Potential_Matches | Suggestions awaiting review and suggestions a person rejected |
| 11_Adjustments | Every adjustment with status, source, evidence and decision |
| 12_Reconciliation | The statement: bank side, cashbook side, itemised components, difference |
| 13_Audit_Log | Audit entries for the reconciliation, its runs, matches, exceptions, adjustments and documents (first 5,000) |

Amounts are numbers with a number format, dates are dates. Text that could run as a formula
(starting with `=`, `+`, `-`, `@`, tab or carriage return) is written with a leading apostrophe
(`platform/exports.py`, D-089).

## 3. Business Central general journal

**Nothing is posted.** The file is for a person to review and bring into Business Central.

Which adjustments become lines: **accepted** adjustments that need a cashbook entry:

| Adjustment | Category (balancing account) |
|---|---|
| Bank credit not yet in the cashbook | Direct credits |
| Bank debit not yet in the cashbook, classified as a bank charge | Bank charges |
| Other bank debit not yet in the cashbook | Direct debits |
| Cashbook correction (for example reversing a duplicate) | Cashbook corrections |

Deposits in transit and unpresented payments (timing differences that clear by themselves) and bank
errors (for the bank to correct) are never journalled; the Read me sheet lists them as excluded.

Line shape, from Microsoft Learn (*Work with general journals*: "A positive amount in the Amount field
is debited to the main account and credited to the balancing account"):

| Field | Value |
|---|---|
| Posting Date | The transaction date (or the period end, if chosen; dates outside the period become the period end) |
| Document Type | blank |
| Document No. | `<prefix>-<YYMM>-<nnn>`, for example `BREC-2610-001` |
| External Document No. | The bank reference (up to 35 characters) |
| Account Type / Account No. | `Bank Account` / the Business Central bank account card No. you enter |
| Description | The adjustment description (up to 100 characters) |
| Amount | The adjustment amount: positive = money into the bank (debit bank), negative = money out |
| Bal. Account Type / Bal. Account No. | `G/L Account` / the balancing account for the category (optional; empty lines are flagged) |
| Optional columns | Journal Template Name, Journal Batch Name, Line No. (10000, 20000, …), Currency Code (blank for the local currency) |

The columns and their order are configurable. The options used last for a bank account are offered
again next time. If any line was exported before, the new file still generates, with a warning to check
Business Central first so nothing is posted twice.

Ways in: **Edit in Excel** on the General Journals page (paste the rows), or a configuration package
for the Gen. Journal Line table (Microsoft Learn: *Import business data from other finance systems*).
The layout has **not** been tried against a customer's Business Central; a customised journal page may
need columns re-ordered or added, which the column option covers.

## 4. Storage, history and integrity

Each generated file is stored in platform storage with its SHA-256 in `generated_reports` (D-088). Rows
are immutable (database trigger); generating again creates a new file. Downloads re-check the checksum
(a mismatch is refused) and are audited (`report.generated`, `report.downloaded`). The history marks a
file **out of date** when anything it shows has changed since. Back up the storage volume together with
the database (DEPLOYMENT.md).
