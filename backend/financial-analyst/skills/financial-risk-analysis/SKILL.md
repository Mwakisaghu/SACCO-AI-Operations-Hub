---
name: financial-risk-analysis
title: Financial Risk Analysis
description: Credit, liquidity, earnings, concentration, operational and data risks, with evidence and severity.
quick_action: risk
keywords: [risk, risks, exposure, arrears, delinquency, default, npl, concentration, warning, threat, vulnerable, stress, exceptions]
required_data: [trial_balance]
optional_data: [comparative_trial_balance, history, loan_portfolio, budget]
outputs: [risks, recommendations]
order: 60
---
# Financial Risk Analysis

## Purpose
Identify the significant financial risks and opportunities, each supported by figures, rated by severity, with
mitigating actions.

## Risk areas
- **Credit**: arrears and PAR trend, non-performing loans, provision coverage, loan growth outpacing deposit
  growth, concentration by product or branch (aggregated only).
- **Liquidity**: falling cash, liquidity ratio near the indicative minimum, loans to deposits above about 90%,
  reliance on borrowings, maturity of fixed deposits, upcoming interest/dividend payments.
- **Earnings**: margin compression (yield falling or cost of funds rising), cost growth above income growth,
  rising impairment, dependence on one-off income.
- **Capital**: institutional capital growth below asset growth, thin reserves.
- **Budget and governance**: material unfavourable variances that persist.
- **Data and reporting**: trial balance not balancing, opening balances not agreeing, unmapped or unusual
  balances (for example an asset account with a credit balance).

## Steps
1. For each area, test the data for the conditions above; quantify each finding.
2. Rate severity: high (material to surplus, liquidity or capital, or a threshold breached), medium, low.
3. Separate facts (evidence) from hypotheses (possible causes).
4. Note opportunities (for example strong deposit growth or improving portfolio quality).
5. Recommend mitigations, with an owner role (finance, credit, management, board) where useful.

## Checks before submitting
- Every risk lists at least one piece of numerical evidence from the data.
- No risk is based on data that was not supplied.

## Expected output
`risks` (title, description, severity, evidence, kind risk/opportunity); a "risk register" section table;
`recommendations`; `limitations`.
