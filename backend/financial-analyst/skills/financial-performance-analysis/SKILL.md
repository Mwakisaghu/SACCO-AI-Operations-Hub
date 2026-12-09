---
name: financial-performance-analysis
title: Financial Performance Analysis
description: Income, expenditure, surplus and position for the period, compared with the previous period and the trend.
quick_action: performance
keywords: [performance, analyse, analyze, analysis, income, expenditure, expenses, surplus, deficit, month, quarter, year, november, results, profitability, revenue, compare, comparison]
required_data: [chart_of_accounts, trial_balance]
optional_data: [comparative_trial_balance, history]
outputs: [key_metrics, ratios, recommendations]
order: 10
---
# Financial Performance Analysis

## Purpose
Explain how the SACCO performed in the reporting period and why: income, expenditure, surplus, and the
movement in the financial position, against the comparative period and the trend.

## Data
- Required: chart of accounts and the current trial balance (opening, movements, closing).
- Useful: the comparative trial balance (previous period of the same length) and earlier periods (`history`).

## Steps
1. **Check the data**: trial balance balances; opening balances agree with the previous closing; period dates.
2. **Build the condensed income statement** from income and expense account movements, grouping accounts by
   their category/name: interest income on loans, other interest income, fees and commissions, other income;
   interest expense on deposits and savings, other finance costs; personnel, administrative, depreciation,
   impairment, other expenses; tax. Show the accounts behind each line (`source_accounts`).
3. **Derived figures**: net interest income = interest income − interest expense; total operating income; total
   operating expenses; operating surplus; net surplus.
4. **Condensed statement of financial position** at the period end and the start: cash and equivalents,
   investments, gross loans, loan loss allowance, net loans, property and equipment, other assets; members'
   deposits, members' savings, borrowings, other liabilities; share capital, institutional capital (statutory
   reserve, retained earnings, other reserves).
5. **Compare** with the comparative period: change and % change for each line. Identify the five largest
   movements by amount and explain them using the account detail.
6. **Ratios** (show formula, inputs, annualisation):
   - Net interest margin = net interest income (annualised) ÷ average loans and investments
   - Cost to income = operating expenses ÷ total operating income
   - Operating expense ratio = operating expenses (annualised) ÷ average total assets
   - Return on assets = net surplus (annualised) ÷ average total assets
   - Return on equity = net surplus (annualised) ÷ average total equity
   - Yield on loans = interest income on loans (annualised) ÷ average gross loans
   - Cost of funds = interest expense (annualised) ÷ average deposits, savings and borrowings
7. **Trend**: where `history` exists, describe direction and consistency of income, expenses, surplus, deposits
   and loans over the periods; compare like-for-like period lengths only.
8. **Findings and recommendations**: positive developments, concerns, and practical actions.

## Checks before submitting
- Income statement lines add up to net surplus; net surplus equals the movement in income and expense accounts.
- Total assets = total liabilities + equity at both dates.
- Every "actual" key metric carries `source_accounts` and the measure used (closing / opening / movement).
- Ratios: value = numerator ÷ denominator (× 100 for %).

## Expected output
`key_metrics` (total income, total expenditure, net surplus, total assets, deposits and savings, gross loans,
cash, institutional capital, with comparatives in the narrative); `sections`: "performance" (income statement
table actual vs comparative), "position" (financial position table), "movements" (largest movements), "trend"
(chart when history exists); `ratios`; `recommendations`; `limitations`.
