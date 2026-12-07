# Platform update v0.5: simplified access, Neon database, AI foundation

_Proposed and implemented 2026-12-07, on branch `feature/platform-architecture-updates` (from `main` at v0.4.0)._

## 1. Product direction (restated)

The Hub automates repetitive SACCO processes now done in Excel. It produces clean, validated,
structured outputs ready to import into **Microsoft Dynamics 365 Business Central**. It is one
platform with specialised agents that share common services: Bank Reconciliation first, then
Loan Repayment (check-off) Reconciliation. Every change in this update serves that goal, and no
enterprise process is added.

## 2. What the review found

| Area | Current state (v0.4.0) | Conflicts with the new direction? |
|---|---|---|
| Roles | Five roles: Finance Officer, Accountant, Finance Supervisor, Internal Auditor, Administrator | **Yes.** Operational work is split by role: the auditor is read-only, only the supervisor can reverse a match, and the administrator cannot run reconciliations |
| Approvals | No approval workflow built yet. `submit` and `approve` permissions exist but are unused. Phase 5 planned maker-checker | **Yes**, in the plans only |
| Permission checks in code | Every endpoint checks a named permission (`require_agent(AGENT, P.RUN)` …) | **No.** This is the hook for future granular permissions, so it stays |
| Audit trail | Every change records who and when (append-only, DB trigger) | No; kept as is |
| Tenancy | Organisation isolation on every query; 404 across organisations | No; kept as is |
| Database | `DATABASE_URL` only, local PostgreSQL assumed. No SSL handling, no pooled-connection handling. Alembic reads the same URL and breaks on passwords containing `%`. `.env` is read only from the current folder | **Partly.** It works with Neon only if you hand-edit the URL, and pooled URLs can fail |
| Test database | The test harness **drops the whole schema** of `TEST_DATABASE_URL` | **Risk.** One wrong URL would wipe a shared Neon database |
| AI | Settings only (`AI_ENABLED`, `ANTHROPIC_API_KEY`), an `ai.use` permission and the `anthropic` package. No provider layer, no agent hook, no storage | Foundation missing |
| Agent registry | Agents declare permissions, settings, routes, ingestion schemas and jobs | No. AI tasks are added to the same contract |
| Frontend | The role list comes from the server; one default role is hard-coded in the Add-user form. Buttons hide according to permissions | Minor |

Reusable as is: ingestion and validation, Mapping Studio, the job runner and operation runs, the
deterministic matching engine, the Exception Centre, the audit trail and the agent registry.

## 3. Decisions

### 3.1 Access: two roles, no approvals (D-057, D-058)

- **Member**: everything operational. That covers bank accounts, imports and mappings, running
  agents, reviewing, reversing and manually matching (a reason is still required), exceptions,
  reports, AI assistance and the audit trail.
- **Administrator**: everything a Member can do, plus users, organisation profile, agent
  enablement and settings.
- The `submit` and `approve` permissions are removed. Phase 5 has no maker-checker step. A
  reconciliation can be marked **completed** by any member and reopened with a reason; both are
  audited.
- The permission catalogue and the per-endpoint checks stay. Granular access later only needs a
  new role with fewer grants: no code changes and no schema changes.
- Migration `0005` moves existing users: Finance Officer, Accountant, Finance Supervisor and
  Internal Auditor become **Member**, and Administrator stays Administrator. The old role rows
  are then removed.

### 3.2 Database: Neon first, portable (D-059 to D-062)

- `DATABASE_URL` accepts the URL exactly as Neon shows it (`postgresql://…?sslmode=require&channel_binding=require`).
  The app adds the driver name itself, so the same variable works for self-hosted PostgreSQL.
- Pooled Neon hosts (`-pooler`) work: psycopg's automatic prepared statements are turned off for
  them. Connections are pre-pinged and recycled, which survives Neon's scale-to-zero.
- `MIGRATION_DATABASE_URL` (optional): Alembic uses this **direct**, non-pooled URL when it is
  set. Otherwise it uses `DATABASE_URL`. Passwords containing `%` are handled.
- `.env` is read from the repository root and from `backend/`; `backend/.env` wins. `.env` stays
  in `.gitignore`, and `.env.example` holds placeholders only.
- The test harness refuses to run unless the test database name contains `test`, and refuses if
  it is the same database as `DATABASE_URL`. It never touches your working database.
- Docker Compose keeps its local PostgreSQL service for self-hosted deployment. No application
  code depends on where the database runs.

### 3.3 AI: a platform layer, used by agents through controlled interfaces (D-063 to D-068)

```
Agent manifest ──declares──▶ AI tasks (code, prompt, output schema, context builder)
                                   │
Platform AIService ──────────────┤ 1. checks AI is enabled (server and organisation) and the user may use it
                                   │ 2. asks the agent's context builder for a MINIMISED, read-only context
                                   │ 3. calls the provider (Anthropic, or disabled)
                                   │ 4. validates the structured answer; drops ids that were not in the context
                                   │ 5. stores the request and answer in ai_analyses and audits it
                                   ▼
                     Result shown to the user, labelled as AI assistance
```

- **Provider interface** (`app/platform/ai/`): `AnthropicProvider` (the Messages API with a forced
  tool, which yields structured output) and `DisabledProvider`. Business modules never import
  `anthropic`.
- **Agent contract:** `AgentManifest.ai_tasks`. Each task supplies its own context builder.
  Builders read validated data and return plain values; they get no session that could write.
- **Guardrails:**
  - AI output is stored only in `ai_analyses`; nothing writes it to financial tables.
  - Every transaction id Claude cites must be in the supplied context. Unknown ids are removed and
    the answer is flagged.
  - Answers separate *facts* from *hypotheses* and list *missing evidence*.
  - Account numbers are masked to the last 4 digits; user names and emails are never sent.
- **Switches:** `AI_ENABLED` (server), `ANTHROPIC_API_KEY`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`, and
  the organisation setting `ai.enabled` that an administrator can turn off. With AI off or
  unavailable, every screen works and AI buttons explain why they are unavailable.
- **First task, to prove the layer:** Bank Reconciliation → *Explain this exception*, a button in
  the exception dialog. The chat-style assistant, summaries and commentary remain Phase 6. They
  plug into this same layer.

### 3.4 Business Central orientation (D-069)

- Outputs are **files the user imports into Business Central**. Example: general journal lines
  for bank charges and direct credits found during reconciliation.
- Nothing is posted automatically. These import templates are added to Phase 7 (Reports).
  Business Central's column layout is configurable per organisation, because companies customise
  their journal templates.

## 4. Changes

| Kind | Files |
|---|---|
| New | docs: `docs/PLATFORM_UPDATE_v0.5.md`, `docs/AI_INTEGRATION.md`, `docs/NEON.md`; backend: `app/db/url.py`, `app/platform/ai/{__init__,provider,anthropic_provider,tasks,guardrails,service}.py`, `app/platform/api/routes/ai.py`, `app/platform/models/ai.py`, `app/agents/bank_reconciliation/ai.py`, migration `0005_simplified_roles_ai_analyses.py`, `tests/test_ai_layer.py`, `tests/test_database_config.py`, `backend/.env.example`; frontend: `src/components/ai/AiExplanation.tsx`, `frontend/.nvmrc`, `frontend/.npmrc`; CI: `.github/workflows/ci.yml` |
| Changed | backend: `core/permissions.py`, `core/config.py`, `core/errors.py`, `db/session.py`, `alembic/env.py`, `agents/base.py`, `agents/bank_reconciliation/{permissions,manifest}.py`, `platform/settings_catalogue.py`, `main.py`, `cli.py` (sample users, `check-database`); tests: `conftest.py` and the role-based tests; frontend: types, Administration default role, Settings (on/off switches, labels), Dashboard text, exception dialog, `package.json` (`engines`); docs: `.env.example`, README, architecture, roadmap, decisions, deployment, engine, loan repayment plan, status, changelog; version 0.5.0 |

**Migration 0005:**
- creates the role `member`
- moves memberships from the four finance roles to it, then deletes those roles
- deletes the `bank_reconciliation.submit` and `bank_reconciliation.approve` permissions
- creates `ai_analyses`

It can be downgraded: downgrading recreates the old roles and assigns every Member the Accountant
role, because the original roles cannot be known.

**Environment variables:**
- new: `MIGRATION_DATABASE_URL`, `AI_MODEL` (replaces `ANTHROPIC_MODEL`, which is still accepted),
  `AI_TIMEOUT_SECONDS`, `AI_MAX_OUTPUT_TOKENS`
- new organisation setting: `ai.enabled`
- `TEST_DATABASE_URL` can now also be set in `backend/.env`
- unchanged: `DATABASE_URL`, `TEST_DATABASE_URL`, `AI_ENABLED`, `ANTHROPIC_API_KEY`

## 5. Risks and limits

- **Neon not tested from the build environment.** It has no access to Neon, and no account. SSL
  connections, the URL forms and the pooled-connection settings are tested against a local
  PostgreSQL with SSL enabled. The first real check is your own `alembic upgrade head` against Neon.
- **Running the full test suite against Neon is slow:** every query crosses the internet. A
  separate Neon database (`sacco_recon_test`) works and is safe, but a local PostgreSQL or the CI
  runner is faster. Measured statement counts are in `docs/NEON.md`.
- **No live Claude calls from the build environment.** The Anthropic provider is tested against
  a mocked client (request shape, forced tool, error mapping). The first live call is yours.
