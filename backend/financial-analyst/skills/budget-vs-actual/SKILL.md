---
name: budget-vs-actual
title: Budget vs Actual Analysis
description: Variances by line and account, year to date against the annual budget, and the likely year-end outcome.
quick_action: budget
keywords: [budget, budgeted, variance, variances, target, targets, overspend, overrun, underperform, utilisation, plan]
required_data: [trial_balance, budget]
optional_data: [annual_budget, comparative_trial_balance]
outputs: [budget_variances, key_metrics, recommendations]
order: 20
---
# Budget vs Actual Analysis

## Purpose
Show where results differ from budget, why, and what it means for the year.

## Data
- Required: the current trial balance and the budget for the same period (account level).
- Useful: the annual budget (12 months) for year-to-date utilisation and the year-end view.

## Steps
1. Match budget accounts to actual accounts. List budget accounts without actuals and material actual accounts
   without budget.
2. Build actual and budget for each income statement line (same grouping as performance analysis) and for
   income, expenses, operating surplus and net surplus.
3. Variance = actual − budget (presentation signs: income positive, expenses negative, so a positive variance is
   favourable for both). Variance % = variance ÷ |budget| × 100. Mark favourable/unfavourable.
4. Materiality: highlight variances of at least 10% and above a sensible amount for the SACCO's size (state the
   threshold you used).
5. For each material variance, name the largest contributing accounts with their own actual, budget and variance,
   and give the likely explanation (from account names and descriptions), labelled as a hypothesis where it is.
6. Balance sheet budget (when the budget includes balance sheet accounts): compare budgeted and actual movements
   in loans, deposits and savings, and capital expenditure.
7. Year to date and full year (with an annual budget): months elapsed; year-to-date actual; utilisation =
   YTD actual ÷ annual budget; straight-line projected year end = YTD ÷ months elapsed × 12; whether the annual
   surplus target is likely to be met. Label projections as projections.
8. Recommend corrective actions for unfavourable variances that will continue.

## Checks before submitting
- For every row of `budget_variances`: variance = actual − budget; variance_pct = variance ÷ |budget| × 100.
- Actual and budget figures trace to accounts (`source_accounts` in the related key metrics or tables).
- Totals of lines equal the reported totals.

## Expected output
`budget_variances` (one row per line, plus totals); a "budget" section with the variance table and a chart of
actual vs budget by line; "accounts" table of the largest account variances; `key_metrics` (actual vs budget
surplus, income, expenses); `recommendations`; `limitations` (missing budget lines, mapping gaps).
