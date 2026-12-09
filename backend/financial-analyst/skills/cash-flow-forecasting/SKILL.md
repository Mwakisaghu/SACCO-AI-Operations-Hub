---
name: cash-flow-forecasting
title: Cash Flow Analysis and Forecasting
description: Historical cash flows and a 3, 6 or 12-month forecast with liquidity, scenarios and shortfall warnings.
quick_action: cash_flow
keywords: [cash, cashflow, liquidity, forecast, forecasting, projection, withdrawals, disbursements, repayments, shortfall, runway, inflows, outflows, months]
required_data: [trial_balance]
optional_data: [comparative_trial_balance, history, gl_entries, loan_portfolio, budget]
outputs: [cash_forecast, assumptions, key_metrics, recommendations]
order: 30
---
# Cash Flow Analysis and Forecasting

## Purpose
Explain how cash moved and project the cash and liquidity position for the requested horizon (3, 6 or 12 months;
default 12 monthly periods), with scenarios and clear warnings of potential shortfalls.

## Data
- Required: the current trial balance with opening and closing balances.
- Useful: earlier periods (trends), G/L entries (gross loan disbursements and repayments, deposit receipts and
  withdrawals), the loan portfolio (arrears), the budget.

## Steps
1. **Historical cash flow (indirect method)** for the latest period: net surplus; add back depreciation and
   impairment; changes in loans to members, receivables, payables; changes in members' deposits and savings
   (operating for SACCOs); investing: property and equipment, investments; financing: borrowings, share capital,
   dividends. Reconcile to the change in cash and cash equivalents (identify which accounts are cash).
2. **Gross flows** when G/L entries exist: loan disbursements (debits to loan accounts) and repayments (credits),
   deposit receipts and withdrawals. Otherwise state that only net movements are available.
3. **Assumptions** for the forecast, each with value, unit and basis: loan disbursements per month; repayment rate
   (% of opening loans per year); deposit and savings growth or inflows and withdrawals; interest income yield;
   interest expense rate and when interest/dividends are paid (often annually after the AGM); operating expenses
   per month and growth; capital expenditure; borrowing drawdowns and repayments; one-off items.
4. **Forecast by period**: opening cash; inflows (repayments, interest received, fees, deposit receipts, borrowing
   drawdowns, other); outflows (disbursements, withdrawals, interest paid, operating costs, capital expenditure,
   loan repayments, tax, dividends); closing cash = opening + inflows − outflows. The first opening cash is the
   latest actual closing cash.
5. **Liquidity**: liquid assets (cash and short-term investments) against withdrawable savings and short-term
   liabilities per period; compare with the indicative 15% minimum.
6. **Scenarios**: base, optimistic, pessimistic (and any the user asked for), for example repayments 10% lower or
   withdrawals higher; give closing cash and lowest cash for each.
7. **Shortfalls**: list every period where projected cash (or liquidity) falls below zero or below the minimum,
   the amount, and the drivers.

## Checks before submitting
- For each forecast period: closing = opening + total inflows − total outflows.
- Opening cash of each period = closing cash of the previous period; the first opening cash equals the actual
  closing cash (with `source_accounts` in the cash key metric).
- Every assumption used appears in `assumptions`.

## Expected output
`cash_forecast` (periods with opening, inflows, outflows, closing; kind actual/projected; shortfalls);
`assumptions`; a "historical cash flow" section with the indirect cash flow table; a "forecast" section with a
chart of projected closing cash by scenario; `key_metrics` (current cash, lowest projected cash and when,
closing projected cash); `recommendations`; `limitations`.
