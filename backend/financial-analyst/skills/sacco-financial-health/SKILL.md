---
name: sacco-financial-health
title: SACCO Financial Health Analysis
description: Capital, asset quality, earnings, liquidity and efficiency indicators with documented definitions.
quick_action: health
keywords: [health, ratios, ratio, capital, adequacy, liquidity, pearls, camel, camels, sasra, prudential, indicators, kpi, kpis, soundness, institutional]
required_data: [chart_of_accounts, trial_balance]
optional_data: [comparative_trial_balance, history, loan_portfolio]
outputs: [ratios, key_metrics, recommendations]
order: 50
---
# SACCO Financial Health Analysis

## Purpose
Assess financial soundness across capital, asset quality, earnings, liquidity and efficiency, with each indicator
defined, calculated and interpreted. Indicators are indicative; never state regulatory compliance.

## Indicators (formula; show numerator, denominator and basis)
Capital
- Core capital to total assets = (share capital + institutional capital) ÷ total assets (indicative minimum 10%)
- Core capital to total deposits = core capital ÷ (members' deposits + savings) (indicative minimum 8%)
- Institutional capital to total assets = (statutory reserve + retained earnings + other reserves + grants) ÷
  total assets (indicative minimum 8%)
Asset quality (needs the loan portfolio)
- PAR 30 = loans > 30 days in arrears ÷ gross loans; PAR 90 similarly
- Non-performing loans ratio = substandard + doubtful + loss ÷ gross loans
- Provision coverage = loan loss allowance ÷ non-performing loans
Earnings
- Return on assets, return on equity, net interest margin, yield on loans, cost of funds (as in performance
  analysis, annualised)
Liquidity
- Liquidity ratio = (cash + short-term investments) ÷ (withdrawable savings + short-term liabilities)
  (indicative minimum 15%)
- Loans to deposits = gross loans ÷ (members' deposits + savings)
Efficiency
- Cost to income; operating expense ratio; personnel costs ÷ total operating income

## Steps
1. Identify the accounts for each component from the chart (state the accounts used; if a component cannot be
   identified, mark the indicator unavailable rather than guessing).
2. Calculate each indicator for the current period and the comparative period where possible.
3. Interpret against the indicative thresholds and the comparative period; explain the drivers.
4. Give an overall assessment by area (strong / adequate / weak / not assessable) with reasons.
5. Recommend actions for weak areas.

## Checks before submitting
- Every ratio: value = numerator ÷ denominator × 100 (or × 1 for multiples); inputs trace to accounts.
- Unavailable indicators listed with the missing data.

## Expected output
`ratios` (all indicators, with `benchmark` text where an indicative threshold applies); a "health" section with
a scorecard table (area, indicator, value, comparative, assessment); `key_metrics`; `recommendations`;
`limitations` (including that thresholds must be checked against current SASRA regulations).
