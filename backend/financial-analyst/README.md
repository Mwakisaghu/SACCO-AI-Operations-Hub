# Financial Analyst: instructions and skills

The backend loads these files into every Claude request; Claude does not read the repository itself.

- `instructions/FINANCIAL_ANALYST.md`: the agent's identity, SACCO context, rules and output standards. Sent with every run.
- `skills/<name>/SKILL.md`: one procedure each. Selected per request (quick action, or keywords in the request) and sent after the instructions.

## Skill file format

```
---
name: budget-vs-actual            # folder name, unique
title: Budget vs Actual Analysis
description: one line shown in the app
quick_action: budget              # optional: the quick-action button that selects it
keywords: [budget, variance, ...] # words in a request that select it
includes: [financial-performance-analysis]   # optional: skills always loaded with it
required_data: [trial_balance, budget]       # what the run should have (missing items are reported)
outputs: [budget_variances, ratios]          # result parts the checks require
order: 20                         # display order
---
Markdown body: methodology, data, steps, formulas, checks, expected output.
```

Data names: `chart_of_accounts`, `trial_balance`, `comparative_trial_balance`, `history`, `budget`, `annual_budget`,
`gl_entries`, `fixed_assets`, `loan_portfolio`, `uploads`.
Output names: `key_metrics`, `ratios`, `budget_variances`, `cash_forecast`, `model`, `recommendations`, `risks`,
`assumptions`.

Edit a file and the next run uses it (no restart needed). Administrators can also edit these files per
organisation in the app (Financial Analyst > Instructions); those edits are stored as versions in the database and
take precedence over the files here, which remain the built-in defaults. Each run stores the SHA-256 of every file it used. The
folder can be moved with `FINANCIAL_ANALYST_CONTENT_DIR`.
