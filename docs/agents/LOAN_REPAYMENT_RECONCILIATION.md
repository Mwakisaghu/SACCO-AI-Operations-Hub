# Agent 2 — Loan Repayment Reconciliation (confirmed second agent)

_Decision: confirmed by the product owner on 2026-12-04. Build starts after Bank Reconciliation Release 1 (Phases 4–8). This note records scope and reuse so the Bank Reconciliation work stays compatible._

## Purpose

Reconcile loan repayments received through bank accounts, M-Pesa paybill and payroll check-off against the loan ledger. Identify unallocated, misallocated, short, excess and duplicate repayments, and loans with missed instalments.

## Reuse from the platform (no rebuild)

| Need | Platform service |
|---|---|
| Upload bank, paybill and check-off files plus loan ledger extracts | Ingestion framework, storage, upload safety |
| Varying column layouts per source and employer | Mapping Studio with versioned profiles |
| Validation, rejected rows with reasons | Validation engine and report |
| Accepted bank transactions | Bank Reconciliation's `bank_transactions` (read through a platform contract, not by importing agent code) |
| Run lifecycle, background matching | Operation runs + job runner (built in Phase 4) |
| Review, reports, Business Central import templates, AI explanations | Deliverables framework (Phase 7) and the AI layer (`ai_tasks`, v0.5). No approval stage (D-058) |
| Permissions, tenancy, audit | Platform RBAC (`loan_repayment_reconciliation.*`), tenancy, audit |

## New agent work (outline)

- Target schemas: `loan_ledger_extract`, `paybill_statement`, `checkoff_schedule`.
- Allocation and matching rules (member number, loan number, paybill account reference, amount, date tolerance).
- Exceptions: unidentified payer, no active loan, overpayment, underpayment, duplicate, check-off variance by employer.
- Outputs: repayment reconciliation workbook, suspense schedule, employer variance report.

## Open questions for the business

- Loan system of record (Business Central SACCO extension, or a separate core banking system) and its export format.
- Paybill statement source (M-Pesa portal export or bank-provided) and reference conventions.
- Check-off schedule formats per employer.
