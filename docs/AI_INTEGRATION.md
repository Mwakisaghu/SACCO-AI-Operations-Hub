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
3. In the UI, add `<AiExplanation agent=… task=… subjectType=… subjectId=… />` where it belongs.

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
| Outage or cost | `AI_ENABLED` (server), the `ai.enabled` organisation switch, timeouts, 2 retries. A provider error is stored as a failed analysis and never breaks a page |

## 4. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `AI_ENABLED` | `false` | Server-wide switch |
| `ANTHROPIC_API_KEY` | (none) | Required when enabled. Keep it in `.env` only |
| `AI_MODEL` | `claude-sonnet-5-5` | Model name (`ANTHROPIC_MODEL` is still accepted) |
| `AI_TIMEOUT_SECONDS` | `60` | Per-request timeout |
| `AI_MAX_OUTPUT_TOKENS` | `2000` | Answer length limit |
| Setting `ai.enabled` | on | Per organisation. Administrators change it on the Settings page |

Data sent to Anthropic leaves your infrastructure. Check this against your data-protection
obligations (Kenya's Data Protection Act, 2019) before enabling AI on real member data.
Descriptions and investigation notes can contain names, so tell users not to type personal
details into notes.

## 5. Tasks available

| Agent | Task | Subject | Status |
|---|---|---|---|
| Bank Reconciliation | `explain_exception`: why an item is unmatched, possible causes, evidence to look for, next steps | An exception | Available (v0.5) |
| Bank Reconciliation | Reconciliation summary, management commentary, long-outstanding analysis, questions about a reconciliation | A reconciliation | Phase 6 |
| Loan Repayment Reconciliation | Explain a check-off variance | A variance | With that agent |

Future direction (Phase 6 onward): a conversational assistant per agent, built on the same
tasks, plus preparing Business Central import templates from validated results. The template is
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

No test calls the real API. The first live call is a manual check after you add a key.
