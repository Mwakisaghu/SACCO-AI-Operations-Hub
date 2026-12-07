# Reconciliation engine (Phases 4 and 5)

The matching engine and the exception classifier are pure Python in
`backend/app/agents/bank_reconciliation/domain/`. They import no database, HTTP, settings or AI
code, use `Decimal` only (float amounts are refused), and give the same result for the same
inputs regardless of input order. They are tested on their own in `tests/test_matching_engine.py`.

## 1. Sign convention

Both sides use **signed amount, + = money into the bank**:

| Side | Signed amount | KES 50,000 deposit |
|---|---|---|
| Bank statement | credit − debit | +50,000.00 (bank credit) |
| Cashbook (bank GL) | debit − credit | +50,000.00 (GL debit) |

The engine never compares the displayed Debit columns with each other. A bank debit (−) cannot
match a cashbook debit (+); there is a test for that.

## 2. What a run considers

A run takes, for the reconciliation's bank account:

- bank transactions **dated inside the period** from accepted statements;
- cashbook transactions **posted inside the period** from accepted cashbook extracts;
- **open exceptions of the previous reconciliation's current run** (both sides), flagged as prior period.

Overlapping imports are already refused at import time, so dates alone define the scope.
The transaction ids, statement and extract ids, and carried items are frozen into the run's
`scope`. The effective settings are frozen into its `config`. A run fails, with a clear message,
when no accepted statement or cashbook covers the period.

**Matching reference on the cashbook side:** External Document No. only. The internal Document
No. (PV-1203, RCPT-0921) is shown and searchable but is not used for matching. Otherwise it
would look like a conflicting reference and block amount-and-date matching for every entry
without an external reference.

## 3. Matching rules

Each rule sees only transactions that no earlier rule (or a locked reviewer decision) has taken.
Within a rule, candidates are assigned greedily by (score desc, date gap, bank key, book key).

| Rule | Condition | Result |
|---|---|---|
| Locked | Matches a reviewer confirmed in the previous run of this reconciliation, if all their transactions are still in scope | kept as confirmed |
| R1 Exact reference and amount | References equal (case and punctuation ignored) or the same cheque core number (`CHQ004512` = `004512`), amounts equal, dates within the reference window (31 days) | **Exact** |
| R1b Reference, amount within tolerance | References equal, amounts differ by no more than `amount_tolerance` (default 0.00, so off by default) | Suggested |
| R2 Exact amount and compatible date | Amounts equal, dates within `date_tolerance_days` (3), references not conflicting | **Exact** only when on the same date and the pair is the only candidate for both transactions; otherwise suggested |
| R3 Exact amount and similar description | Amounts equal, description similarity ≥ threshold (0.80), dates within the reference window | Suggested (never exact) |
| R4 Similar reference and amount | Reference similarity ≥ 0.85 (not equal), amounts equal, within the reference window | Suggested |
| R6 Split | One bank transaction = sum of 2..`max_group_size` cashbook entries, same direction, within `group_date_window_days` (5) | Group (needs review) |
| R7 Consolidated | 2..N bank transactions = one cashbook entry | Group (needs review) |

Group search is bounded (`max_group_candidates`, 25). When more than one combination adds up,
the match records that alternatives exist and scores lower.

Exact matches are treated as confirmed by rule (`review_status = auto`) when
`auto_confirm_exact` is on (default). Everything else is `pending` until a reviewer confirms or
rejects it. **A similar description alone never confirms a match.**

Every match stores: rule, type, score, amount difference, date difference, bank and cashbook
totals, reference comparison, description comparison and the engine's evidence
(`match_evidence`). Reviewer actions add evidence rows.

### One allocation per transaction

The engine never uses a transaction twice. In the database, `match_items` has partial unique
indexes on `(run_id, bank_transaction_id)` and `(run_id, cashbook_transaction_id)` for active
items. A manual match that would reuse an allocated transaction is refused (409).

## 4. Review actions (current run only)

| Action | From | Permission | Reason | Effect |
|---|---|---|---|---|
| Confirm | pending | `match.review` | optional | `confirmed`; carried into later runs |
| Reject | pending | `match.review` | required | items released; the pair is never proposed again for this reconciliation |
| Reverse | auto, confirmed | `match.reverse` (every user since v0.5) | required | items released; the pair is excluded from later runs |
| Manual match | any unallocated transactions | `match.review` | required | `manual`, confirmed. Bank and cashbook totals must agree within the amount tolerance, otherwise refused: leave them as exceptions |

After each action the run's exceptions are refreshed incrementally. Newly unmatched items are
classified; items now matched become `cleared`, and their history is kept.

## 5. Exception classification

Rules apply in order; the first that matches wins. Each exception records the rule code and a
plain-language reason.

| Code | Applies to | Condition | Classification |
|---|---|---|---|
| C1 | either side | Identical to another transaction on the same side (date, amount, reference, description) | Duplicate Bank / Duplicate Cashbook |
| C2 | either | An unmatched counterpart has the same reference but a different amount | Amount Discrepancy (states the difference) |
| C3 | either | An unmatched counterpart has the same amount and a similar reference or description, but is further apart than the reference window | Date Discrepancy |
| C4 | either | Carried from the previous reconciliation and still unmatched | Prior Period Outstanding Item (keeps the original classification in the reason; long outstanding after 90 days) |
| C5 | bank, money out | Narrative contains a charge word (fee, charge, excise, commission, ledger fee…) | Bank Charge |
| C6 | bank, money out | Narrative contains a direct-debit word (standing order, direct debit…) | Direct Debit |
| C7 | bank, money in | Narrative contains a credit word (interest, RTGS, EFT, dividend, transfer…) | Direct Bank Credit |
| C8 | cashbook payment | Not presented at the bank | Unpresented Payment (long outstanding after 90 days) |
| C8 | cashbook receipt | Recorded within `deposit_in_transit_days` (7) of the period end | Deposit in Transit |
| C9 | anything else | Including cashbook receipts older than the deposit-in-transit window | Unidentified Transaction |

The word lists are generic banking vocabulary, not bank-specific layouts.

**Not every unmatched item is a timing difference.** An old unbanked receipt is Unidentified,
not a deposit in transit. **Bank Errors and Cashbook Errors are never assigned automatically.**
A reviewer sets them, with a reason, after investigation.

### Exception actions

Reclassify (with reason; the system classification is kept), resolve (reason), reopen (reason)
and investigation notes. These need `exception.manage`, which every user holds since v0.5. Notes attach to the transaction within the reconciliation, so they survive re-runs.
On a re-run, manual classifications and resolutions are carried to the new run's exception for the
same transaction. Supporting-document attachments arrive with Phase 5.

## 6. History and immutability

- Every execution is a new `reconciliation_run` (run 1, 2, …) linked to a platform `operation_run`.
- A database trigger blocks any change to a completed or failed `operation_run` and any delete.
- A new run becomes current only when it completes. Earlier runs stay readable as history, and
  review actions on them are refused (409).

## 7. Settings (per organisation, Settings page; administrators change them)

| Key (`bank_reconciliation.`…) | Default |
|---|---|
| `matching.date_tolerance_days` | 3 |
| `matching.reference_date_window_days` | 31 |
| `matching.group_date_window_days` | 5 |
| `matching.amount_tolerance` | 0.00 |
| `matching.description_similarity_threshold` | 0.80 |
| `matching.reference_similarity_threshold` | 0.85 |
| `matching.max_group_size` | 5 |
| `matching.auto_confirm_exact` | true |
| `classification.deposit_in_transit_days` | 7 |
| `classification.long_outstanding_days` | 90 |

## 8. Jobs

Runs execute through the platform job runner (`app/platform/jobs.py`):

| `JOB_MODE` | Behaviour |
|---|---|
| `background` (default) | Runs in the API process after the response is sent; the UI polls progress |
| `worker` | Left queued; `python -m app.cli run-worker` claims runs with `FOR UPDATE SKIP LOCKED` (safe with several replicas) |
| `inline` | Runs during the request (tests and scripts) |

A run whose worker stops sending heartbeats for `JOB_STALE_MINUTES` (30) is marked failed and can
be run again.

## 9. Known limitations

- Group matching is bounded by `max_group_size` and `max_group_candidates`. Very large batch
  deposits split across many receipts need a manual match.
- Description similarity is character and word based (difflib plus Dice). It is not semantic.
- Classification word lists are English and generic. They will be tuned once real SACCO
  statements are available.

## 10. The reconciliation calculation (Phase 5)

The calculation is pure Python in `domain/calculation.py`: `Decimal` only (floats are refused),
with no database and no AI. It has its own tests in `tests/test_calculation_engine.py`.

```
Adjusted bank balance     = statement closing balance at period end
                            + deposits in transit
                            - unpresented payments
                            ± bank errors
Adjusted cashbook balance = cashbook closing balance at period end
                            + bank credits not yet in the cashbook
                            - bank debits not yet in the cashbook
                            ± cashbook corrections
Difference                = adjusted bank - adjusted cashbook
Balanced                  = |difference| <= bank_reconciliation.reconciliation.balance_precision (0.01)
```

Every component is the sum of its **adjustments**. Each adjustment is signed in the usual
convention (+ = money into the bank), so unpresented payments and unrecorded bank debits are
negative. The screen shows them as deductions in brackets.

### Balances at the period end

- **Statement:** the closing balance of the latest statement covering the period. If that
  statement runs past the period end, the transactions dated after it are removed from the closing
  balance, and a note says so.
- **Cashbook:** the closing balance of the latest cashbook import. If it was not supplied, it is
  calculated as the opening balance plus the imported entries, with a note. Entries after the
  period end are removed in the same way.
- If either balance is unknown, the reconciliation cannot balance.

### Adjustments

**Proposed by the system.** Each open exception gets a proposal according to its classification.
For prior-period items, the classification they had when first raised is used.

| Classification | Side | Proposal |
|---|---|---|
| Deposit in transit (positive) | cashbook | + deposits in transit |
| Unpresented payment (negative) | cashbook | − unpresented payments |
| Bank charge / direct debit (negative) | bank | − unrecorded bank debits |
| Direct bank credit (positive) | bank | + unrecorded bank credits |
| Duplicate bank transaction | bank | bank error reversing the duplicate |
| Duplicate cashbook transaction | cashbook | cashbook correction reversing the duplicate |
| Unidentified, amount or date discrepancy, bank error, cashbook error | either | **none.** A person must record an adjustment with evidence |

Proposals stay in step with the exceptions after every run, review action and reclassification:
- If an item is matched later, its proposal becomes `void`.
- If its classification changes, the proposal changes, and an accepted one goes back to `proposed`.
- A rejected proposal is never proposed again for the same amount.

**Recorded by people.** Manual adjustments are typically bank errors and cashbook corrections.
They need either a linked transaction from the current run, or at least one attached supporting
document, before the reconciliation can be completed. The amount must have the right sign for its
type.

**No double counting.** A transaction can back at most one active (proposed or accepted)
adjustment. This is enforced by partial unique indexes in the database and checked again in the
calculation.

**No journals.** Adjustments explain the reconciliation; they never change a source transaction or
post anything. Phase 7 turns accepted bank-side items into Business Central import files.

### Supporting documents

- **Accepted file types:** PDF, PNG, JPEG, XLSX, DOCX, CSV and TXT.
- **Upload checks:**
  - the content must match the extension
  - Office files containing macros, and archives that expand to unsafe sizes, are refused
  - file names are cleaned
  - the size limit is `MAX_UPLOAD_MB`
- **Storage:** files go through the platform storage, with a SHA-256 hash that is checked again on
  download. They download as attachments, with `nosniff`.
- **What a document attaches to:** an exception's transaction (so it survives re-runs), an
  adjustment, or the reconciliation.
- **Removing:** needs a reason. The stored file is kept for the audit trail.

### Completion (no approval stage, D-058)

**Mark complete** is available to any user when all of these hold:
- the latest run has completed;
- no suggested matches are waiting for a decision;
- no proposed adjustments are waiting for a decision;
- every manual adjustment has evidence;
- there are no calculation problems;
- the adjusted balances agree within the precision.

When it is marked complete, the calculation is stored in `reconciliation_completions` and the
reconciliation is locked. Locked means no runs, reviews, exception changes, adjustments or document
uploads.

**Reopen** needs a reason and stores the calculation as it stood. Both actions are audited.

The next period's carry-forward always uses the previous reconciliation's current run, whether it
is completed or not.

