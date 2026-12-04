# Cashbook import from Microsoft Dynamics 365 Business Central

_No customer export was available, so this design is based on Microsoft's documentation (sources below) and standard Business Central behaviour. The mapping is configurable and saved per layout, so a different column selection or a customised page still imports._

## 1. Research findings

| Finding | Source | Design consequence |
|---|---|---|
| Any list page can be exported with **Open in Excel**. The workbook contains **the columns in the user's current view** | Microsoft Learn: *View and edit in Excel from Business Central*; *Export your business data to Excel* | Columns vary between users. The import uses alias-based suggestions plus saved mapping profiles, not a fixed layout |
| **Bank Account Ledger Entries** and **General Ledger Entries** are the standard pages for bank and G/L transactions | Microsoft Learn: *Export your business data to Excel* (recommended export pages) | Both are supported as cashbook sources |
| Whole numbers in exported Excel columns can show a **trailing decimal symbol** (`10.` or `10,`, depending on regional settings) | Microsoft Learn: *View and edit in Excel* (Open in Excel note) | The amount parser accepts `10.` and `10,` |
| In journals, **an amount without a sign is a debit; a minus sign is a credit** | Microsoft Learn: *Transfer bank funds*; *Enter and post cash and bank/giro journals* | For a single **Amount** column, the cashbook default is *positive = debit* (increase in the bank asset) |
| G/L entries carry posting date, document type, document number, G/L account number, balancing account, debit and credit amounts | Microsoft Learn: *Export general ledger entries to an XML file* | Aliases cover these fields |
| Bank reconciliation in Business Central matches bank statement lines with **bank account ledger entries**, and reversed entries are hidden by default | Microsoft Learn: *Reconcile bank accounts* | Reversed entries are kept and flagged, never dropped silently |

## 2. Recommended export

**Preferred: Bank Account Ledger Entries** (one bank account, one period)

1. Search **Bank Accounts** → open the bank account → **Entries** (Bank Account Ledger Entries).
2. Filter **Posting Date** to the reconciliation period.
3. Make sure the view shows at least **Posting Date, Document No., Description, Debit Amount and Credit Amount** (or **Amount**). Recommended extras: **Entry No., Document Type, External Document No., Bank Account No., Reversed**.
4. **Share → Open in Excel** and save the `.xlsx`. Upload it as a *Cashbook* with the period's opening and closing balance from the bank account card (Balance at Date).

**Alternative: General Ledger Entries** filtered on the bank's G/L account (from the Bank Account Posting Group). Columns: Posting Date, Document No., G/L Account No., Description, Amount (or Debit Amount / Credit Amount).

## 3. Field mapping

| Business Central column | Standard field | Notes |
|---|---|---|
| Posting Date | Posting_Date (required) | Day-first default; Excel dates read natively |
| Document No. | Document_No | |
| External Document No. | External_Document_No | Often the cheque or bank reference: a key matching signal later |
| Description | Description (required) | |
| Debit Amount / Credit Amount | Debit / Credit | Preferred when present |
| Amount | Amount | Used only when Debit/Credit are not exported. Positive = debit |
| Amount (LCY) | (Amount alternative) | Use only for a KES bank account. For a foreign-currency bank account map **Amount** (bank currency), not Amount (LCY) |
| G/L Account No. **or** Bank Account No. | Account_No | Rows for other accounts are excluded and kept as *skipped* with the reason |
| Entry No. | Entry_No | Unique ledger entry number. Kept for traceability |
| Document Type | Document_Type | |
| Reversed | Reversed | `Yes` rows are kept and flagged as a warning (they net to zero with their reversal) |
| Source Code | Source_Code | |
| Currency Code | Currency_Code | Must match the bank account currency |
| Global Dimension 1/2 Code | — (not auto-mapped) | Many SACCOs use a dimension for branch. Map it to Branch_Code manually if that applies |

**Important: "Bank Account No." is not the G/L number.** On Bank Account Ledger Entries, *Bank Account No.* holds the bank account card code (e.g. `NCBA-OPS`). Record that code under the cashbook GL account's **Other codes** (Bank Accounts page → Cashbook GL accounts → Edit codes), so those rows are recognised as belonging to the account.

## 4. Assumptions and limitations

- The account's normal balance is a debit (asset). Deposits are debits and payments are credits.
- Exports are taken per bank account and period. Multi-account exports are supported by filtering on Account No. (other accounts are skipped, not lost).
- Custom page extensions may rename columns. Map them once in the Mapping Studio and save the profile.
- The cashbook opening and closing balances are entered at upload (Business Central list exports do not include them). They are proven against the movements.
- No direct API connection to Business Central yet. An OData/API connector is a possible later enhancement.
