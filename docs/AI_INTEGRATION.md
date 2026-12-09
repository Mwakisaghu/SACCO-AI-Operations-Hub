# AI integration (Anthropic Claude)

AI is a **platform service** that agents use through a declared contract. It is not wired into
individual business modules. Matching, classification, validation and every financial calculation
stay deterministic and never depend on AI. If AI is switched off or unreachable, everything except
the AI panels works exactly the same.

## 1. Layers

```
backend/app/platform/ai/
  provider.py            AIProvider interface, AIRequest/AIResponse, AIUnavailable, DisabledProvider
  anthropic_provider.py  Claude via the Messages API; structured answers through one forced tool
  tasks.py               AITask + AIContext: what an agent declares
  guardrails.py          shared rules prompt, schema inlining, scrubbing of cited ids
  service.py             AIService: availability -> read-only context -> provider -> validation -> storage -> audit
backend/app/platform/api/routes/ai.py   /api/v1/ai/status, /tasks/{agent}/{task}, /analyses
backend/app/platform/models/ai.py       ai_analyses (every request and answer)
backend/app/agents/<agent>/ai.py        the agent's tasks: context builders, prompts, answer models
frontend/src/components/ai/AiExplanation.tsx   generic panel for any task
```

Business modules never import `anthropic`. Only `anthropic_provider.py` does. Another provider
(an Azure-hosted Claude, or a local model for self-hosted sites) means one new class behind the same
interface.

## 2. Adding an AI task to an agent

1. In `app/agents/<agent>/ai.py`, write three things:
   - **A context builder** `(db, organisation_id, subject_id) -> AIContext`. It must be
     deterministic, read only validated data and return only what the task needs, in the
     `allowed_ids` set. Mask identifiers (the last 4 digits of account numbers). Never include
     user names, emails or credentials.
   - **An answer model** (Pydantic). Keep the shape `summary`, `facts[]`, `hypotheses[]` (with a
     likelihood), `missing_evidence[]` and `suggested_actions[]`. Any list of cited ids is named
     `transaction_ids`, or is listed in `id_fields`.
   - **A system prompt** for the task. The shared rules in `guardrails.COMMON_RULES` are always
     added in front of it.
2. Register it in the manifest: `ai_tasks={TASK.code: TASK}`.
3. In the UI, add `<AiExplanation agent=… task=… subjectType=… subjectId=… />` where it belongs, or build a
   panel with the shared hooks in `components/ai/useAi.ts` (`useAiStatus`, `useAiHistory`, `useRunAiTask`).

The platform then supplies authorisation (`ai.use`), the switches, the read-only transaction,
validation, id scrubbing, storage, audit and the history endpoint.

## 3. Guardrails (enforced by the platform, not by prompts alone)

| Risk | Control |
|---|---|
| AI changes data | The context builder runs in a PostgreSQL `READ ONLY` transaction; tested with a builder that tries to update. The service has no code path that writes AI output anywhere except `ai_analyses` |
| Invented transactions | Every cited id must be in `allowed_ids`. Others are removed and a warning is shown. Answers that don't match the schema are recorded as failed |
| Invented classifications | Task-level `post_validate` (Bank Reconciliation: the code must be a real classification) |
| Hidden reasoning | Answers separate facts, hypotheses with a likelihood, and missing evidence. The UI labels hypotheses "not verified" and shows a disclaimer |
| Over-sharing | Minimised context per task. Full account numbers, user identities and organisation details are not sent. What was sent is stored in `ai_analyses.context`, with a SHA-256 hash, for audit |
| Silent acceptance | AI suggests, people act. For example, a suggested classification is shown but only a person can change it, with a reason |
| Outage or cost | `AI_ENABLED` (server), the `ai.enabled` organisation switch, the `ai.monthly_token_limit` organisation setting, timeouts, 2 retries. A provider error is stored as a failed analysis and never breaks a page |
| Invented figures | Every amount written in an answer (with thousands separators, two decimals or a currency code) is checked against the numbers in the context. Unknown amounts are reported in a warning, not removed. Earlier AI answers in a conversation are never a source of figures. The page shows the engine's own figures next to every answer (D-083) |
| Prompt injection | Descriptions, notes, questions and earlier answers are data. The rules say to ignore instructions inside them; the question travels inside the context JSON, never as the instruction. Nothing an answer says can trigger an action, because AI has no write path |
| Out-of-date answers | Each answer stores a fingerprint of the subject's data. If the reconciliation changes, the newest answer is marked "changed since this was written" (D-084) |

## 4. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `AI_ENABLED` | `false` | Server-wide switch |
| `ANTHROPIC_API_KEY` | (none) | Required when enabled. Keep it in `.env` only |
| `AI_MODEL` | `claude-sonnet-5-5` | Model name (`ANTHROPIC_MODEL` is still accepted) |
| `AI_TIMEOUT_SECONDS` | `60` | Per-request timeout |
| `AI_MAX_OUTPUT_TOKENS` | `2000` | Answer length limit |
| Setting `ai.enabled` | on | Per organisation. Administrators change it on the Settings page |
| Setting `ai.monthly_token_limit` | `0` (no limit) | Per organisation: input + output tokens per calendar month (UTC). When reached, AI is unavailable until next month or until an administrator raises it |

Data sent to Anthropic leaves your infrastructure. Check this against your data-protection
obligations (Kenya's Data Protection Act, 2019) before enabling AI on real member data.
Descriptions and investigation notes can contain names, so tell users not to type personal
details into notes.

## 5. Tasks available

| Agent | Task | Subject | Status |
|---|---|---|---|
| Bank Reconciliation | `explain_exception`: why an item is unmatched, possible causes, evidence to look for, next steps | An exception | Available (v0.5) |
| Bank Reconciliation | `summarise_reconciliation`: where it stands, open issues by priority, next steps | A reconciliation | Available (v0.7) |
| Bank Reconciliation | `management_commentary`: formal commentary for management or the board, with risks and actions | A reconciliation | Available (v0.7) |
| Bank Reconciliation | `analyse_long_outstanding`: each long-outstanding or prior-period item assessed, with a likely cause (hypothesis) and a recommended action | A reconciliation | Available (v0.7) |
| Bank Reconciliation | `ask_reconciliation`: questions about a reconciliation, in conversations (up to 5 earlier turns sent) | A reconciliation | Available (v0.7) |
| Financial Reporting (analyst) | `analyst_chat`: management questions answered with ten read-only tools (statements, indicators, comparisons, budget, cash flow, schedules, trend, observations, forecasts, scenarios) | The organisation | Available (v1.2) |
| Financial Reporting (analyst) | `analysis_commentary`: section-by-section management commentary on a monitoring analysis | An analysis | Available (v1.2) |
| Financial Reporting (analyst) | `forecast_commentary`: what drives the scenarios, assumptions to validate | A forecast | Available (v1.2) |
| Loan Repayment Reconciliation | Explain a check-off variance | A variance | With that agent |

### Reconciliation context (v0.7)

All four reconciliation tasks share one read-only builder (`agents/bank_reconciliation/ai_reconciliation.py`):
the calculation from the Phase 5 engine, counts and totals of open items by classification, a capped
list of open items (30 for summary and commentary, 60 for questions, 40 long-outstanding items with
their latest 3 notes), and up to three earlier periods from their completion snapshots. Not sent:
full account numbers, people's names or emails, organisation details, matched transactions, file
contents. A reconciliation with no matching run is refused before any AI call; so is a
long-outstanding analysis when there is nothing old enough.

### Questions and conversations

A task with `takes_question=True` receives the user's question (up to 1,000 characters) and a
`thread_id`. The platform, not the agent, adds the question and up to five earlier turns of the same
conversation to the context. A conversation belongs to one subject. `GET /api/v1/ai/threads` lists
them.

### Usage

`GET /api/v1/ai/usage?months=6` (administrators): requests, failures and tokens by month, task and
person. Shown under Administration → AI usage.

Future direction: the same pattern serves the Loan Repayment agent, plus preparing Business Central
import templates from validated results. The template is
always produced by deterministic code from validated data; AI may explain or check it but does
not compute it.

## 6. Testing

`tests/test_ai_layer.py` covers:
- AI off by default, with the app still working
- id scrubbing and invalid-classification removal
- minimisation (no account number, user emails or organisation name sent)
- financial tables unchanged after a call
- the read-only enforcement
- provider failures and malformed answers recorded, not raised
- the organisation switch (administrator only)
- tenant isolation
- the Anthropic provider's request shape and error mapping, against a mocked client

`tests/test_ai_assistance.py` (v0.7) covers: figures taken from the engine, minimisation, invented ids
and amounts, staleness, conversations (and that earlier answers are not a source of figures),
question validation, long-outstanding selection and the setting, earlier periods, the monthly token
limit, usage reporting (administrators only), isolation, AI unavailable, and that no task changes
transactions, matches, exceptions, adjustments or the calculation.

No test calls the real API. The first live call is a manual check after you add a key.

## 7. Financial Analyst (Release 3)

The Financial Analyst is the first agent in which Claude performs the analysis itself (D-113). It does not use the
platform AI task runner; it uses the same provider layer through tool conversations (D-111):

- system prompt = global instructions + selected skills + output contract (files under `backend/financial-analyst`);
- first message = request, options, user-edited assumptions and the facts (exact decimals, debit-positive);
- tools = six read-only data tools executed by the Financial Data Provider (≤ `FINANCIAL_ANALYST_MAX_TOOL_CALLS`)
  and `submit_analysis`, whose input schema is the result;
- result checked (D-116); errors returned once for revision.

Guardrails that still apply: Claude never writes data (read-only transaction), receives no member or loan numbers,
cannot post, approve or change records, and its result is labelled AI in the app and in reports. Facts sent, tool
calls, skills (SHA-256), model and tokens are stored on each run. Each run also writes an `ai_analyses` row
(`agent_code = financial_analyst`), so the organisation's monthly token limit and usage report include it.

Key handling differs from other agents (D-115): an administrator may store an organisation key (encrypted with a
key derived from `SECRET_KEY`); otherwise `ANTHROPIC_API_KEY` is used when `AI_ENABLED=true`.

## 8. Tool calling (v1.2, D-111)

An `AITask` may declare `tools=(AITool(name, description, input_model, run), ...)` and `max_tool_calls`. The service:
1. sends the context, the tools and an answer tool (the task's output model) to the provider's `converse()`;
2. validates each tool call's input, runs `run(session, organisation_id, subject_id, args)` in a READ ONLY transaction and returns the result (or an error) to the model;
3. forces the answer tool once `min(max_tool_calls, AI_MAX_TOOL_CALLS)` calls have been made;
4. scrubs references and checks amounts against the context **and** every tool result; stores the full exchange in `ai_analyses.context["tool_calls"]`; sums tokens; audits the tool names.

A tool returns `ToolResult(data, ids)`: `ids` are the references the answer may cite because the result contained them. Providers without `converse()` fail tool tasks cleanly; tasks without tools are unchanged.
