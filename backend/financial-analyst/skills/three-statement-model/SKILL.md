---
name: three-statement-model
title: Three-Statement Financial Modelling
description: An integrated income statement, financial position and cash flow model with schedules and scenarios.
quick_action: three_statement
keywords: [three-statement, three statement, 3-statement, model, modelling, modeling, integrated, projection, projections, balance sheet forecast, financial model]
includes: []
required_data: [chart_of_accounts, trial_balance]
optional_data: [comparative_trial_balance, history, budget, fixed_assets, loan_portfolio, gl_entries]
outputs: [model, assumptions, key_metrics]
order: 40
---
# Three-Statement Financial Modelling

Standard method of an integrated three-statement model (as in the CFI 3-statement model approach): historical
analysis → assumptions → income statement → supporting schedules → balance sheet → cash flow statement, with the
cash flow reconciling cash and the balance sheet balancing in every period.

## Purpose
Build a linked model of the Statement of Comprehensive Income, Statement of Financial Position and Statement of
Cash Flows for the requested frequency (monthly, quarterly or annual) and horizon (3, 6 or 12 months by default
12 monthly periods), with base, optimistic, pessimistic and any custom scenarios.

## Data
- Required: chart of accounts and the latest trial balance (the opening position).
- Useful: earlier periods (historical trends), budget, fixed asset register, loan portfolio, G/L entries.

## Steps
1. **Historical review**: condensed income statement and financial position for the actual periods available;
   growth rates, margins, yields, cost ratios and working-capital patterns. Include the latest actual period as
   the first column(s) with `kind: actual`.
2. **Opening balances**: the latest actual closing balances, condensed into model lines; they must reconcile to
   the trial balance (state `source_accounts` for each actual line).
3. **Assumptions** (visible and editable; value, unit, basis): loan growth or disbursements and repayment rate;
   loan yield; deposit and savings growth; cost of funds; fee and other income; personnel, administrative and
   other costs and their growth; impairment rate; depreciation rate; capital expenditure; borrowings drawdowns and
   repayments; tax rate; dividends/interest on shares and when paid; statutory reserve transfer.
4. **Supporting schedules** (per period): loan portfolio (opening, disbursements, repayments, write-offs,
   closing), loan loss allowance (opening, charge, write-offs, closing), members' deposits and savings (opening,
   net change, closing), property and equipment (opening, additions, depreciation, disposals, closing),
   borrowings (opening, drawdowns, repayments, closing), equity/retained earnings (opening, net surplus,
   dividends, transfers, closing).
5. **Income statement** per period from the assumptions and the schedules' opening balances (interest income on
   opening or average loans, interest expense on deposits and borrowings, costs, impairment, depreciation, tax).
6. **Statement of financial position** per period from the schedules; cash comes from the cash flow statement.
7. **Cash flow statement (indirect)** per period: net surplus + depreciation + impairment ± changes in loans,
   deposits, savings and other working capital = operating cash flow; capital expenditure and investments =
   investing; borrowings, share capital and dividends = financing; net change in cash; opening cash; closing cash.
8. **Link and check**: closing cash = balance sheet cash; total assets = total liabilities + equity; retained
   earnings closing = opening + net surplus − dividends ± transfers; next period's opening = this period's closing.
   Never add a balancing figure; if it does not balance, find and fix the cause or report the difference.
9. **Scenarios**: base plus optimistic, pessimistic and custom; list the assumption changes and results (total net
   surplus, closing cash, lowest cash and when, total assets at the end).

## Model format (the `model` part of the result)
- `periods`: one entry per column with `label`, `end` and `kind` (`actual` or `projected`), actual first.
- Every line has one value per period. Lines of kind `total` are sums of the `line` items above them in the same
  block.
- `links` holds, per period: `net_surplus`, `cash_balance_sheet` (cash in the financial position),
  `retained_earnings`, `dividends`.
- Balance sheet blocks: `assets`, `liabilities`, `equity` with `total_assets`, `total_liabilities`,
  `total_equity` arrays. Cash flow: `operating`, `investing`, `financing` lines and the arrays `net_operating`,
  `net_investing`, `net_financing`, `net_change`, `opening_cash`, `closing_cash`.

## Checks before submitting (the application repeats them)
- total_assets = total_liabilities + total_equity in every period (tolerance 1.00).
- net_change = net_operating + net_investing + net_financing; closing_cash = opening_cash + net_change.
- opening_cash of each period = closing_cash of the previous period; closing_cash = links.cash_balance_sheet.
- retained_earnings(t) = retained_earnings(t−1) + net_surplus(t) − dividends(t) (state transfers in the schedule).
- Totals equal the sum of their lines. No balancing items.

## Expected output
`model` (all three statements, schedules, links, scenarios); `assumptions`; `key_metrics` (projected net surplus,
closing cash, lowest cash, total assets at the end, with `basis: projected`); sections "historical analysis" and
"model commentary"; `limitations`.
